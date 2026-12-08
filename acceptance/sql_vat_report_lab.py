"""Mixed VAT report contract, shared between Demo rehearsal and isolated real SQL.
No production data or rate assumptions. The expected boxes are fixed Decimal values.
"""
import argparse
from contextlib import closing
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
import secrets
import sys
import tempfile
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from acceptance.lab_settings import lab_config, verify_engine


def exercise(app, password):
    from fastapi.testclient import TestClient
    from app.db import DemoDataStore
    demo = isinstance(app.state.store, DemoDataStore)
    today = date.today().isoformat()
    with TestClient(app) as c:
        def call(method, path, **kwargs):
            r = c.request(method, path, **kwargs)
            if r.status_code != 200:
                raise AssertionError(f'{method} {path}: {r.status_code} {r.text[:400]}')
            return r.json()
        def post(path, **body):
            return call('POST', path, json=body)
        def amount(actual, expected):
            assert Decimal(str(actual)) == Decimal(str(expected)), (actual, expected)
        post('/api/auth/login', username='admin', password=password)
        years = call('GET','/api/accounting/fiscal-years')['items']
        if not any(y['start_date'] <= today <= y['end_date'] for y in years):
            y = today[:4]
            post('/api/accounting/fiscal-years',year_code=y,year_name='VAT lab',start_date=y+'-01-01',end_date=y+'-12-31')
        rev=call('GET','/api/policies/effective')['revision']
        call('PUT','/api/policies',json={'expected_revision':rev,'values':{'mod_vat':True,'vat_mode':'EXCLUSIVE','default_vat_rate':'15.0000','mod_returns':True}})
        master=app.state.master_svc
        sid=master.create_store('VAT report lab',None,1)['store_id']
        cat=master.create_category('VAT report lab',None,1)['category_id']
        unit=master.create_unit('VAT report lab',1)['unit_id']
        items=[master.create_item('VAT item '+str(i),cat,unit,1)['item_id'] for i in range(3)]
        br=post('/api/accounting/branches',branch_name='VAT report lab',branch_code='VATLAB',store_ids=[sid])['item']['branch_id']
        cc=post('/api/accounting/cost-centers',center_name='VAT reporting lab',center_code='VATCC',branch_id=br)['item']['cost_center_id']
        base=next(x['currency_id'] for x in call('GET','/api/accounting/currencies')['items'] if x['is_base'])
        sup=post('/api/purchasing/suppliers',supplier_name='VAT report supplier')['item']['supplier_id']
        cus=post('/api/sales/customers',customer_name='VAT report customer')['item']['customer_id']
        shared=dict(invoice_date=today,due_date=today,branch_id=br,store_id=sid,currency_id=base,exchange_rate=1,payment_type='CREDIT')
        lines=[dict(item_id=i,unit_id=unit,quantity=2,unit_price_foreign=p,vat_treatment=t) for i,p,t in zip(items,(100,50,25),('STANDARD','ZERO_RATED','EXEMPT'))]
        purchase=post('/api/purchasing/invoices',request_id=str(uuid4()),supplier_id=sup,lines=lines,**shared)['invoice']
        sale=post('/api/sales/invoices',request_id=str(uuid4()),customer_id=cus,cost_center_id=cc,lines=[dict(l,unit_price_foreign=l['unit_price_foreign']*2) for l in lines],**shared)['invoice']
        amount(purchase['net_total_base'],380); amount(sale['net_total_base'],760)
        # Change the policy after posting: returns must use original snapshots, not 20%.
        rev=call('GET','/api/policies/effective')['revision']
        call('PUT','/api/policies',json={'expected_revision':rev,'values':{'default_vat_rate':'20.0000'}})
        def report(expected_sales,expected_purchases,expected_vats):
            r=call('GET','/api/vat/return',params=dict(date_from=today,date_to=today,branch_id=br))
            for key,es,ep in zip(('standard_taxable_base','zero_rated_base','exempt_base'),expected_sales,expected_purchases):
                amount(r['sales_summary'][key],es);amount(r['purchases_summary'][key],ep)
            amount(r['net_position']['output_vat_base'],expected_vats[0]);amount(r['net_position']['input_vat_base'],expected_vats[1])
            assert r['gl_reconciliation']['is_reconciled'],r['gl_reconciliation']
            assert r['data_quality']['complete'],r['data_quality']
            return r
        report((400,200,100),(200,100,50),(60,30))
        def return_half(kind,inv):
            return post('/api/returns/'+('purchases' if kind=='purchase' else kind),original_invoice_id=inv['invoice_id'],return_date=today,
                        refund_type='CREDIT_NOTE' if kind=='sales' else 'DEBIT_NOTE',
                        reason='VAT classification regression',lines=[dict(original_line_id=l['line_id'],quantity=1) for l in inv['lines']])['item']
        # Restore stock from sales first, then return half of original purchases.
        amount(return_half('sales',sale)['net_total_base'],380)
        amount(return_half('purchase',purchase)['net_total_base'],190)
        report((200,100,50),(100,50,25),(30,15))
        # Independently assert credit/debit note deduction in treasury, not only VAT.
        box=post('/api/treasury/cash-boxes',box_name='VAT settlement lab',branch_id=br,currency_id=base)['item']
        for kind,invoice,expected in [('RECEIPT',sale,380),('PAYMENT',purchase,190)]:
            open_rows=call('GET','/api/treasury/open-invoices',params={'voucher_type':kind,'currency_id':base})['items']
            row=next(x for x in open_rows if x['invoice_id']==invoice['invoice_id'])
            amount(row['remaining_foreign'],expected)
            amount(row['remaining_base_at_invoice'],expected)
            # A request above the remaining balance must not post a journal.
            before=app.state.treasury_svc.list_vouchers(page=1,page_size=1)['total_count']
            response=c.post('/api/treasury/vouchers',json=dict(request_id=str(uuid4()),voucher_type=kind,
                payment_method='CASH',voucher_date=today,branch_id=br,cash_box_id=box['cash_box_id'],
                counter_account_id=row['account_id'],party_id=row['party_id'],currency_id=base,
                amount_foreign=expected+1,description='excess allocation must fail',
                allocations=[dict(invoice_id=invoice['invoice_id'],allocated_foreign=expected+1)]))
            assert response.status_code==400,response.text
            assert 'المتبقي' in response.json()['detail'],response.text
            assert app.state.treasury_svc.list_vouchers(page=1,page_size=1)['total_count']==before
        print('PASS treasury open receivables/payables net of posted credit/debit notes',flush=True)
        # SQL-only evidence: row snapshots and the amounts in stored return lines.
        if not demo:
            with app.state.store._connect() as conn:
                cur=conn.cursor()
                for tbl,inv,values in [('Sales',sale,(400,200,100)),('Purchase',purchase,(200,100,50))]:
                    rows=cur.execute(f'SELECT VatTreatment,LineTaxableBase,VatSnapshotRecorded FROM dbo.{tbl}InvoiceLines WHERE InvoiceId=? ORDER BY [LineNo]',inv['invoice_id']).fetchall()
                    assert [(r[0],Decimal(str(r[1])),bool(r[2])) for r in rows]==[(t,Decimal(v),True) for t,v in zip(('STANDARD','ZERO_RATED','EXEMPT'),values)]
        # Three separate partial returns; rounding cumulative prior quantity
        # is NOT equivalent to summing actual posted tax snapshots.
        fraction_line = dict(item_id=items[0],unit_id=unit,quantity=3,unit_price_foreign='1.1111',vat_treatment='STANDARD')
        p3=post('/api/purchasing/invoices',request_id=str(uuid4()),supplier_id=sup,lines=[fraction_line],**shared)['invoice']
        s3=post('/api/sales/invoices',request_id=str(uuid4()),customer_id=cus,cost_center_id=cc,lines=[dict(fraction_line,unit_price_foreign='2.1111')],**shared)['invoice']
        for kind,invoice in [('sales',s3),('purchases',p3)]:
            returns=[]
            for i in range(3):
                body=dict(request_id=str(uuid4()),original_invoice_id=invoice['invoice_id'],return_date=today,
                          refund_type='CREDIT_NOTE' if kind=='sales' else 'DEBIT_NOTE',
                          reason='three part exact VAT remainder',lines=[dict(original_line_id=invoice['lines'][0]['line_id'],quantity=1)])
                result=post('/api/returns/'+kind,**body)['item']
                if i==0:
                    replay=post('/api/returns/'+kind,**body)['item']
                    assert replay['return_id']==result['return_id']
                    receipt=call('GET','/api/returns/'+kind+'/request-status/'+body['request_id'])
                    assert receipt['state']=='COMMITTED' and receipt['item']['return_id']==result['return_id']
                    assert call('GET','/api/returns/'+kind+'/request-status/'+str(uuid4()))['state']=='UNKNOWN'
                    changed=dict(body,reason='changed replay')
                    assert c.post('/api/returns/'+kind,json=changed).status_code==409
                returns.append(result)
            for field in ('taxable_base','vat_amount_base','net_total_base'):
                amount(sum(Decimal(str(r[field])) for r in returns),invoice[field])
        report((200,100,50),(100,50,25),(30,15))
        for kind,invoice in [('RECEIPT',s3),('PAYMENT',p3)]:
            rows=call('GET','/api/treasury/open-invoices',params={'voucher_type':kind,'currency_id':base})['items']
            assert not any(x['invoice_id']==invoice['invoice_id'] for x in rows)
        print('PASS exact three-part tax and net remainder, idempotent return replay and unchanged VAT/GL totals',flush=True)
        # Isolated fractional-cost fixture: 3 x 1.1111 + .0001 landed = 3.3334.
        # Full sale depletes the item; return 1+1+1, reverse one then re-return.
        cost_item=master.create_item('Exact return cost item',cat,unit,1)['item_id']
        cost_line=dict(item_id=cost_item,unit_id=unit,quantity=3,unit_price_foreign='1.1111',vat_treatment='ZERO_RATED')
        cost_p=post('/api/purchasing/invoices',request_id=str(uuid4()),supplier_id=sup,lines=[cost_line],
                    landed_costs=[dict(cost_type='FREIGHT',amount_base='0.0001',credit_account_id=box['account_id'])],**shared)['invoice']
        cost_s=post('/api/sales/invoices',request_id=str(uuid4()),customer_id=cus,cost_center_id=cc,
                    lines=[dict(cost_line,unit_price_foreign='2.00')],**shared)['invoice']
        amount(cost_s['lines'][0]['line_cogs_base'],'3.3334')
        def cost_now(q,v):
            cost=app.state.purchasing_svc.get_item_cost(cost_item)
            amount(cost['total_qty_on_hand'],q);amount(cost['carrying_value_base'],v)
        def cost_ret(kind,invoice):
            return post('/api/returns/'+kind,request_id=str(uuid4()),original_invoice_id=invoice['invoice_id'],return_date=today,
                        refund_type='CREDIT_NOTE' if kind=='sales' else 'DEBIT_NOTE',reason='exact cost',
                        lines=[dict(original_line_id=invoice['lines'][0]['line_id'],quantity=1)])['item']
        cost_now(0,0)
        sales_returns=[cost_ret('sales',cost_s) for _ in range(3)]
        amount(sum(Decimal(str(r['total_cogs_reversed_base'])) for r in sales_returns),'3.3334')
        cost_now(3,'3.3334')
        first=cost_ret('purchases',cost_p)
        cost_now(2,Decimal('3.3334')-Decimal(str(first['inventory_cost_reversed_base'])))
        post('/api/returns/purchases/'+str(first['return_id'])+'/reverse',reversal_date=today,reason='exact cost reversal')
        cost_now(3,'3.3334')
        purchases=[cost_ret('purchases',cost_p) for _ in range(3)]
        amount(sum(Decimal(str(r['inventory_cost_reversed_base'])) for r in purchases),'3.3334')
        amount(sum(Decimal(str(r['landed_cost_reversed_base'])) for r in purchases),'0.0001')
        cost_now(0,0)
        if not demo:
            with app.state.store._connect() as conn:
                cur=conn.cursor()
                amount(cur.execute("""SELECT SUM(L.LineInventoryCostBase) FROM dbo.PurchaseReturnLines L
                    JOIN dbo.PurchaseReturns H ON H.ReturnId=L.ReturnId
                    WHERE H.OriginalInvoiceId=? AND H.Status=N'POSTED'""",cost_p['invoice_id']).fetchone()[0],'3.3334')
                amount(cur.execute("SELECT SUM(Quantity) FROM dbo.StockBalances WHERE ItemId=?",cost_item).fetchone()[0],0)
                assert not cur.execute("SELECT JournalId FROM dbo.JournalLines GROUP BY JournalId HAVING SUM(DebitBase)<>SUM(CreditBase)").fetchall()
        print('PASS exact sale COGS and purchase landed cost across split returns and reversal',flush=True)
        # Simulate a historical missing marker without altering original amounts.
        if demo:
            for l in app.state.store.purchase_invoice_lines:
                if l['invoice_id']==purchase['invoice_id']:l['vat_snapshot_recorded']=False
        else:
            with app.state.store._connect() as conn:
                conn.cursor().execute('UPDATE dbo.PurchaseInvoiceLines SET VatSnapshotRecorded=0 WHERE InvoiceId=?',purchase['invoice_id']);conn.commit()
        r=call('GET','/api/vat/return',params=dict(date_from=today,date_to=today,branch_id=br))
        assert not r['data_quality']['complete'] and not r['gl_reconciliation']['is_reconciled']
        assert any(x['document_id']==purchase['invoice_id'] and x['reason']=='LEGACY_SNAPSHOT_MISSING' for x in r['data_quality']['issues'])
        print('PASS mixed VAT original rates, standard/zero/exempt returns, GL reconciliation and historical uncertainty; mode='+('demo' if demo else 'sqlserver'),flush=True)


def main():
    p=argparse.ArgumentParser();p.add_argument('--server');p.add_argument('--demo-rehearsal',action='store_true');a=p.parse_args()
    if bool(a.server)==a.demo_rehearsal:p.error('Choose an explicit isolated server or Demo rehearsal')
    from app.config import AppSettings,SecurityStateStore
    from app.db import DemoDataStore
    from app.main import create_app
    with tempfile.TemporaryDirectory() as td:
        state=SecurityStateStore(Path(td)/'state.json')
        if a.demo_rehearsal:
            exercise(create_app(AppSettings(mode='demo'),DemoDataStore(),state),'Admin@2026');return
        import pyodbc
        from app.db_bootstrap import ensure_database_initialized
        from app.provision_admin import provision
        cfg=lab_config(a.server,'ERP_P23_LAB_'+uuid4().hex[:12])
        with closing(pyodbc.connect(replace(cfg.sql,database='master').build_connection_string(),autocommit=True)) as db:verify_engine(db)
        ensure_database_initialized(cfg,install=True);password=secrets.token_urlsafe(24);provision(cfg,password)
        app=create_app(settings=cfg,security_state=state);assert app.state.schema_ready
        with app.state.store._connect() as db:verify_engine(db,database=True)
        exercise(app,password)


if __name__=='__main__':main()
