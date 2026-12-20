"""Deterministic integrated business simulation. Expected ledger is independent of ERP code.
Synthetic data only; SQL mode requires the existing isolated laboratory guard.
Demo rehearsal is not SQL certification. Evidence is written even on failure.
"""
import argparse
import base64
import json
import secrets
import sys
import tempfile
from collections import defaultdict
from contextlib import closing
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from acceptance.lab_settings import lab_config, verify_engine

D = Decimal
ZERO = D('0.0000')


def dec(value):
    return D(str(value))


class Evidence:
    def __init__(self, path, mode):
        self.path = Path(path)
        self.data = {'mode': mode, 'status': 'FAIL', 'checks': [], 'steps': [], 'date': date.today().isoformat()}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2, default=str), encoding='utf-8')

    def equal(self, name, actual, expected):
        ok = actual == expected
        self.data['checks'].append(dict(name=name, actual=actual, expected=expected, status='PASS' if ok else 'FAIL'))
        self.save()
        if not ok:
            raise AssertionError(f'{name}: expected {expected!r}, got {actual!r}')

    def amount(self, name, actual, expected):
        # No epsilon and no rounding of actual values to make a mismatch disappear.
        self.equal(name, dec(actual), dec(expected))


class BusinessCycle:
    def __init__(self, app, client, ev):
        self.app, self.client, self.ev = app, client, ev
        self.store = app.state.store
        self.sql = app.state.settings.mode == 'sqlserver'
        self.today = date.today().isoformat()
        self.year = date.today().year
        self.start, self.end = f'{self.year}-01-01', f'{self.year}-12-31'
        self.expected = defaultdict(lambda: ZERO)
        self.roots = {}

    def business_digest(self):
        import hashlib
        # Synthetic small cycle only. Compare multisets, including binary columns,
        # while permitting normal gaps in SQL identity values after rollback.
        result = {}
        with self.store._connect() as conn:
            cur = conn.cursor()
            tables = [r[0] for r in cur.execute(
                "SELECT QUOTENAME(name) FROM sys.tables WHERE schema_id=SCHEMA_ID('dbo') AND is_ms_shipped=0 ORDER BY name"
            ).fetchall()]
            cur.execute(";".join("SELECT * FROM dbo."+t for t in tables))
            for i, name in enumerate(tables):
                if i and not cur.nextset():
                    raise AssertionError("incomplete precommit snapshot")
                rows = sorted(repr(tuple(bytes(x) if isinstance(x,bytearray) else x for x in row))
                              for row in cur.fetchall())
                result[name] = hashlib.sha256(repr(rows).encode()).hexdigest()
            cur.close()
        return result

    def precommit_probe(self, method, url, kwargs, client=None):
        """Isolated SQL only. Reject any residual write at each client DML boundary."""
        import hashlib, re
        from unittest.mock import patch
        from app.db import _AutoCloseConn
        from app.posting_transaction import active, BorrowedConnection
        before = self.business_digest()
        commit = _AutoCloseConn.commit
        cursor = BorrowedConnection.cursor
        def seal(data):
            return hashlib.sha256(repr(sorted(data.items())).encode()).hexdigest()
        pattern = re.compile(r"\b(INSERT(?:\s+INTO)?|UPDATE|MERGE|DELETE(?:\s+FROM)?|EXEC(?:UTE)?)\s+([.\w\[\]]+)",re.I)
        class Trace:
            def __init__(self, real, owner):
                self.real, self.owner = real, owner
            def __getattr__(self, key):
                return getattr(self.real, key)
            def __iter__(self):
                return iter(self.real)
            def __enter__(self):
                self.real.__enter__()
                return self
            def __exit__(self, *args):
                return self.real.__exit__(*args)
            def execute(self, sql, *args):
                self.real.execute(sql, *args)
                self.trace(sql)
                return self
            def executemany(self, sql, *args):
                result = self.real.executemany(sql, *args)
                self.trace(sql)
                return result
            def trace(self, sql):
                match = pattern.search(sql)
                if match:
                    writes.append(match.group(0))
                    if len(writes) == point:
                        injected.append(True)
                        self.owner.failed = True
                        self.real.close()
                        raise RuntimeError("isolated SQL lab: interrupted write")

        def stop(conn):
            unit = active(self.store)
            if getattr(unit, "connection", None) is conn:
                aborted.append(True)
                raise RuntimeError("lab failure before outer commit")
            return commit(conn)
        point = 0
        while True:
            writes, injected, aborted = [], [], []
            with patch.object(_AutoCloseConn, "commit", stop), patch.object(
                    BorrowedConnection,"cursor",lambda unit:Trace(cursor(unit),unit)):
                try:
                    response = (client or self.client).request(method,url,**kwargs)
                except Exception:
                    if not aborted and not injected:
                        raise
                    response = None
            if point == 0 and not aborted:
                return response
            after = self.business_digest()
            changed = sorted(k for k in before.keys()|after.keys() if before.get(k)!=after.get(k))
            http = response.status_code if response is not None else "exception"
            row = dict(method=method,url=url,http=http,tables=len(before),
                       before=seal(before),after=seal(after),changed=changed)
            if point:
                if not injected or writes != baseline[:point]:
                    raise AssertionError(f"unreached SQL boundary {url} {point} {writes} {baseline}")
                self.ev.data.setdefault("sql_interrupted_writes",[]).append(
                    dict(row, ordinal=point,statement=writes[-1]))
            else:
                self.ev.data.setdefault("sql_precommit",[]).append(dict(row,writes=writes))
                baseline = writes
            if changed or (response is not None and response.is_success):
                raise AssertionError(f"SQL partial commit {method} {url} {changed} {http}")
            # Identical path and statement sequence are exercised once. All
            # distinct variants retain their own traces and precommit check.
            if not point:
                key = (method,re.sub(r"/[0-9]+(?=/|$)", "/{id}",url),tuple(baseline))
                seen = self.__dict__.setdefault("_exercised_sequences", set())
                if key in seen:
                    break
                seen.add(key)
            point += 1
            if point > len(baseline):
                break
        return None

    def call(self, method, url, status=200, client=None, **kwargs):
        import threading
        r = None
        if (self.sql and self.ev.path.name.endswith("-2.json") and method in ("POST","PUT")
                and status == 200 and client is None and threading.current_thread() is threading.main_thread()
                and url.startswith(("/api/purchasing/","/api/sales/","/api/returns/","/api/gl/",
                                    "/api/treasury/","/api/assets","/api/closing/","/api/ops/annual-inventory"))):
            r = self.precommit_probe(method, url, kwargs)
        if r is None:
            r = (client or self.client).request(method, url, **kwargs)
        if r.status_code != status: print(method,url,r.status_code,r.text[:1000],flush=True)
        self.ev.equal(f'{method} {url} HTTP', r.status_code, status)
        if r.status_code != 200:
            return None
        return r.json()

    def get(self, url, **params):
        return self.call('GET', url, params=params)

    def post(self, url, **body):
        return self.call('POST', url, json=body)

    def item(self, url, **body):
        return self.post(url, **body)['item']

    def query(self, sql, *args):
        with self.store._connect() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql, args)
                return [tuple(r) for r in cur.fetchall()]
            finally:
                cur.close()

    def accounts(self):
        a = self.get('/api/accounting/accounts')['items']
        self.roots = {r['account_id']:r['root_type'] for r in a if r['is_posting']}
        return {r['account_code']:r['account_id'] for r in a}

    def refresh(self):
        self.codes = self.accounts()

    def ledger(self):
        if self.sql:
            rows = self.query("SELECT L.AccountId,SUM(L.DebitBase-L.CreditBase) FROM dbo.JournalLines L JOIN dbo.JournalHeaders H ON H.JournalId=L.JournalId WHERE H.Status IN (N'POSTED',N'REVERSED') GROUP BY L.AccountId")
            bad = self.query("SELECT H.JournalId FROM dbo.JournalHeaders H LEFT JOIN dbo.JournalLines L ON L.JournalId=H.JournalId WHERE H.Status IN (N'POSTED',N'REVERSED') GROUP BY H.JournalId,H.TotalDebitBase,H.TotalCreditBase HAVING COUNT(L.LineId)=0 OR SUM(L.DebitBase)<>SUM(L.CreditBase) OR SUM(L.DebitBase)<>H.TotalDebitBase OR SUM(L.CreditBase)<>H.TotalCreditBase")
            self.ev.equal('independent SQL unbalanced/empty/header mismatch journals', len(bad), 0)
            return {int(a):dec(v) for a,v in rows if v != 0}
        rows = self.get('/api/fin-reports/trial-balance',date_from=self.start,date_to=self.end,hide_zero=False)['rows']
        return {r['account_id']: dec(r['closing_debit'])-dec(r['closing_credit']) for r in rows if dec(r['closing_debit'])!=dec(r['closing_credit'])}

    def check(self, step, entries=()):
        entries = [(int(a),dec(v)) for a,v in entries]
        self.ev.amount(step+' expected entry balanced',sum(v for _,v in entries),ZERO)
        for a,v in entries:
            self.expected[a] += v
        expected = {a:v for a,v in self.expected.items() if v}
        actual = self.ledger()
        self.ev.data['steps'].append({'name':step,'expected':expected,'actual':actual})
        self.ev.equal(step+' all account balances',actual,expected)
        self.ev.amount(step+' ledger total',sum(actual.values()),ZERO)
        tb = self.get('/api/fin-reports/trial-balance',date_from=self.start,date_to=self.end)
        api = {r['account_id']:dec(r['closing_debit'])-dec(r['closing_credit']) for r in tb['rows'] if dec(r['closing_debit'])!=dec(r['closing_credit'])}
        self.ev.equal(step+' trial balance report',api,expected)
        self.ev.equal(step+' trial balance flag',tb['is_balanced'],True)
        self.ev.amount(step+' trial balance debit-credit',dec(tb['totals']['closing_debit'])-dec(tb['totals']['closing_credit']),ZERO)
        self.ev.save()
        print('PASS business step:',step,flush=True)

    def stock(self, item, stores, value, average):
        total = sum(dec(v) for v in stores.values())
        for sid,q in stores.items():
            self.ev.amount('stock API', self.get('/api/ops/stock-balance',store_id=sid,item_id=item)['balance'],q)
            if self.sql:
                r=self.query('SELECT Quantity FROM dbo.StockBalances WHERE StoreId=? AND ItemId=?',sid,item)
                self.ev.amount('stock SQL', r[0][0] if r else ZERO,q)
        c=self.app.state.purchasing_svc.get_item_cost(item)
        for k,v in [('total_qty_on_hand',total),('carrying_value_base',value),('avg_cost_base',average)]:
            self.ev.amount('cost API '+k,c[k],v)
        if self.sql:
            rows=self.query('SELECT TotalQtyOnHand,CarryingValueBase,AvgCostBase FROM dbo.ItemCosts WHERE ItemId=?',item)
            self.ev.equal('cost SQL rows',len(rows),1)
            for k,a,b in zip(('quantity','value','average'),rows[0],(total,value,average)):
                self.ev.amount('cost SQL '+k,a,b)

    def policies(self, **values):
        rev=self.get('/api/policies/effective')['revision']
        self.call('PUT','/api/policies',json={'expected_revision':rev,'values':values})

    def journal_body(self, name, pairs):
        return dict(request_id=str(uuid4()), journal_date=self.today, description=name,branch_id=self.branch,lines=[dict(account_id=a,currency_id=self.base,exchange_rate=1,debit_foreign=str(max(dec(v),ZERO)),credit_foreign=str(max(-dec(v),ZERO))) for a,v in pairs])

    def journal(self,name,pairs):
        out=self.post('/api/gl/journals',**self.journal_body(name,pairs))
        self.check(name,pairs)
        return out

    def invoice_body(self,kind,item,qty,price,pay,**extra):
        b=dict(request_id=str(uuid4()),invoice_date=self.today,due_date=self.today,branch_id=self.branch,store_id=self.s1,currency_id=self.base,exchange_rate=1,payment_type=pay,lines=[dict(item_id=item,unit_id=self.unit,quantity=qty,unit_price_foreign=price)])
        b.update({('supplier_id' if kind=='purchasing' else 'customer_id'): self.sup['supplier_id'] if kind=='purchasing' else self.cus['customer_id']})
        if pay=='CASH': b['cash_box_id']=self.box['cash_box_id']
        if kind=='sales': b['cost_center_id']=self.cc
        b.update(extra)
        return b

    def invoice(self,kind,body,name,entries,total,cogs=None,*,posted=None):
        out=posted if posted is not None else self.post('/api/'+kind+'/invoices',**body)['invoice']
        self.ev.amount(name+' invoice amount',out['net_total_base'],total)
        if cogs is not None:self.ev.amount(name+' invoice cost',out['total_cogs_base'],cogs)
        self.check(name,entries)
        if self.sql:
            table='PurchaseInvoices' if kind=='purchasing' else 'SalesInvoices'
            rows=self.query(f'SELECT I.NetTotalBase, I.JournalId, I.StockTransId, J.JournalId, T.TransId, J.SourceRefId, J.SourceModule FROM dbo.{table} I LEFT JOIN dbo.JournalHeaders J ON J.JournalId=I.JournalId LEFT JOIN dbo.Transactions T ON T.TransId=I.StockTransId WHERE I.InvoiceId=?',out['invoice_id'])
            self.ev.equal(name+' persistent links',len(rows),1)
            self.ev.amount(name+' SQL total',rows[0][0],total)
            self.ev.equal(name+' journal and movement present',bool(rows[0][1] and rows[0][2] and rows[0][1]==rows[0][3] and rows[0][2]==rows[0][4]
                          and rows[0][5]==out['invoice_id']
                          and rows[0][6]==('PURCHASE_INV' if kind=='purchasing' else 'SALES_INV')),True)
            vat_account=self.codes['1107' if kind=='purchasing' else '210401']
            expected_vat=abs(sum(dec(v) for a,v in entries if a==vat_account))
            vat_expr='CASE WHEN IsVatRecoverable=1 THEN LineVatBase ELSE 0 END' if kind=='purchasing' else 'LineVatBase'
            snapshots=self.query(f'SELECT COUNT(*), COALESCE(SUM({vat_expr}),0), MIN(CAST(VatSnapshotRecorded AS int)) FROM dbo.{table[:-1]}Lines WHERE InvoiceId=?',out['invoice_id'])[0]
            self.ev.equal(name+' all SQL tax snapshots recorded',snapshots[2],1)
            self.ev.equal(name+' SQL line count',snapshots[0],len(out['lines']))
            self.ev.amount(name+' SQL snapshot VAT',snapshots[1],expected_vat)
            self.ev.amount(name+' header VAT',out['vat_amount_base'],expected_vat)

        return out

    def voucher(self,name,kind,account,amount,entries,invoice=None,method='CASH',**extra):
        b=dict(request_id=str(uuid4()),voucher_type=kind,payment_method=method,voucher_date=self.today,branch_id=self.branch,counter_account_id=account,currency_id=self.base,exchange_rate=1,amount_foreign=amount,description=name)
        if method=='CASH':b['cash_box_id']=self.box['cash_box_id']
        if method=='BANK':b['bank_account_id']=self.bank['bank_account_id']
        if invoice:b['party_id']=self.cus['customer_id'] if kind=='RECEIPT' else self.sup['supplier_id']
        if invoice:b['allocations']=[dict(invoice_type='SALES' if kind=='RECEIPT' else 'PURCHASE',invoice_id=invoice['invoice_id'],allocated_foreign=amount)]
        b.update(extra)
        v=self.post('/api/treasury/vouchers',**b)['voucher']
        self.check(name,entries)
        return v

    def reports(self,name):
        inc=self.get('/api/fin-reports/income-statement',date_from=self.start,date_to=self.end)
        rev=-sum(v for a,v in self.expected.items() if self.roots[a]=='REVENUE')
        exp=sum(v for a,v in self.expected.items() if self.roots[a]=='EXPENSE')
        pnl=rev-exp
        assets=sum(v for a,v in self.expected.items() if self.roots[a]=='ASSET')
        liabilities=-sum(v for a,v in self.expected.items() if self.roots[a]=='LIABILITY')
        equity=-sum(v for a,v in self.expected.items() if self.roots[a]=='EQUITY')
        self.ev.amount(name+' independent P&L',inc['net_income'],pnl)
        self.ev.amount(name+' independent revenue',inc['total_revenue'],rev)
        bs=self.get('/api/fin-reports/balance-sheet',as_of_date=self.end)
        self.ev.amount(name+' assets',bs['total_assets'],assets)
        self.ev.amount(name+' liabilities',bs['total_liabilities'],liabilities)
        self.ev.amount(name+' liabilities + equity',bs['total_liabilities_and_equity'],liabilities+equity+pnl)
        self.ev.amount(name+' independent balance sheet difference',assets-liabilities-equity-pnl,ZERO)
        self.ev.equal(name+' BS flag',bs['is_balanced'],True)
        return pnl

    def verify_executive_core(self, customer, item):
        """Independent golden values from the core synthetic business steps.
        Actual HTTP + workbook, not a second call to the same KPI service.
        Current position remains ALL even when activity is branch-filtered.
        """
        import io
        from openpyxl import load_workbook
        for scope in (None, self.branch):
            params={"year":self.year}
            if scope is not None: params["branch_id"]=scope
            dash=self.get("/api/kpi/executive",**params)
            tag=f"executive core branch {scope}"
            self.ev.equal(tag+" scope",dash["scope"]["branch_id"],scope)
            self.ev.equal(tag+" position scope",dash["scope"]["position_branch_scope"],"ALL")
            self.ev.equal(tag+" period", (dash["scope"]["date_from"],dash["scope"]["date_to"]), (self.start,self.end))
            self.ev.equal(tag+" as-of",dash["scope"]["position_as_of"],self.today)
            k=dash["kpis"]
            expected={"total_revenue":4500,"total_cogs":3300,"gross_profit":1200,
                      "net_income":1200,"total_cash_base":18000,"total_bank_base":5000,
                      "total_liquidity_base":23000,"inventory_valuation_base":18700,
                      "total_ar_base":2500,"total_ap_base":8000,"sales_invoices_count":1,
                      "gross_margin_pct":D("26.67"),"net_margin_pct":D("26.67")}
            for key,value in expected.items():self.ev.amount(tag+" "+key,k[key],value)
            self.ev.equal(tag+" trial balance",dash["risk_radar"]["trial_balance_balanced"],True)
            self.ev.equal(tag+" margin defined",k["margin_defined"],True)
            for key in ("due_soon_cheques","pending_incoming_cheques","pending_outgoing_cheques"):
                self.ev.amount(tag+" "+key,dash["risk_radar"][key],0)
            month=int(self.today[5:7])-1
            for i,row in enumerate(dash["monthly_trend"]):
                for key,value in (("sales_base",6000),("cogs_base",4400),("gross_profit_base",1600),("purchases_base",22000)):
                    self.ev.amount(tag+f" month {i+1} {key}",row[key],value if i==month else 0)
            self.ev.equal(tag+" top customer",dash["top_customers"][0]["customer_id"],customer)
            self.ev.amount(tag+" customer sales",dash["top_customers"][0]["sales_base"],6000)
            self.ev.equal(tag+" top item",dash["top_products"][0]["item_id"],item)
            self.ev.amount(tag+" product qty",dash["top_products"][0]["qty_sold"],40)
            self.ev.amount(tag+" product cost",dash["top_products"][0]["cogs_base"],4400)
            self.ev.amount(tag+" product profit",dash["top_products"][0]["gross_profit_base"],1600)
            branch=next(r for r in dash["branch_profitability"] if r["branch_id"]==self.branch)
            self.ev.amount(tag+" branch net",branch["net_income_base"],1200)
            # Workbook values must match the already independently checked API.
            res=self.client.get("/api/kpi/export-excel",params=params)
            self.ev.equal(tag+" workbook HTTP",res.status_code,200)
            wb=load_workbook(io.BytesIO(res.content),read_only=True,data_only=True)
            try:
                self.ev.equal(tag+" workbook sheets",len(wb.sheetnames),7)
                for idx,key in enumerate(("total_revenue","total_cogs","gross_profit","gross_margin_pct","net_income","net_margin_pct","total_liquidity_base","inventory_valuation_base","total_ar_base","total_ap_base"),4):
                    self.ev.amount(tag+" workbook "+key,wb.worksheets[0].cell(idx,2).value,k[key])
                for col,key in enumerate(("sales_base","cogs_base","gross_profit_base","purchases_base"),2):
                    self.ev.amount(tag+" workbook activity "+key,wb.worksheets[1].cell(month+2,col).value,dash["monthly_trend"][month][key])
                self.ev.amount(tag+" workbook customer sales",wb.worksheets[3]["D2"].value,6000)
                self.ev.amount(tag+" workbook product quantity",wb.worksheets[4]["C2"].value,40)
            finally:wb.close()
        svc=self.app.state.purchasing_svc
        for search in ("","UAT item A","UAT item VAT","NONEXISTENT_SCOPE_FIXTURE"):
            batch=svc.list_item_costs(search)
            catalogue=self.app.state.master_svc.list_items(search=search)
            self.ev.equal("batch cost catalogue exact "+search,[r["item_id"] for r in batch],[r["item_id"] for r in catalogue])
            for row in batch:
                old=svc.get_item_cost(row["item_id"])
                for key,source in (("avg_cost_base","avg_cost_base"),("last_purchase_cost_base","last_purchase_cost_base"),("total_qty_on_hand","total_qty_on_hand"),("total_value_base","carrying_value_base")):
                    self.ev.amount("batch cost exact "+key,row[key],old[source])
        print("PASS executive independent core KPI and workbook parity",flush=True)

    def verify_populated_valuation_restore(self,password,body,invoice,vbody,latest,inv):
        """Restore populated SQL040 evidence after a real financial mutation.
        The database is the generated, explicitly isolated laboratory only.
        """
        import hashlib
        import os
        from time import perf_counter
        from app.backup_store import BackupRestoreService,backup_digest,verify_backup_manifest
        from app.db_bootstrap import ensure_database_initialized
        from app.posting_transaction import finish_sql_cursor
        cfg=self.app.state.settings
        lab_config(cfg.sql.server,cfg.sql.database)
        vp='/api/kpi/inventory-insight/valuation'
        history_args=dict(store_id=self.s1,date_from=self.today,date_to=self.today)
        tables=("InventoryValuationSnapshots","InventoryValuationItems","InventoryValuationStores",
                "InventoryReorderRules","InventoryLotCounts","InventoryLotCountLines",
                "InventoryLotScopes","InventoryLiveLots","InventoryLotBalances",
                "InventoryLotMovements","InventoryLotCancellations","InventoryLotReclassifications",
                "AnnualInventorySessions","AnnualInventoryLines","AnnualInventoryAudit",
                "StockBalances","Transactions","TransactionLines","SalesInvoices","SalesInvoiceLines",
                "PurchaseInvoices","PurchaseInvoiceLines","SalesReturns","SalesReturnLines",
                "PurchaseReturns","PurchaseReturnLines","JournalHeaders","JournalLines","ItemCosts",
                "PostingRequests","SchemaMigrations")
        def snapshot():
            result={}
            for table in tables:
                rows=[repr(tuple(bytes(v) if isinstance(v,bytearray) else v for v in row))
                      for row in self.query("SELECT * FROM dbo."+table)]
                result[table]={"rows":len(rows),"sha256":hashlib.sha256(
                    "\n".join(sorted(rows)).encode("utf-8")).hexdigest()}
            return result

        def verify_allocations():
            totals=self.query("""SELECT H.SnapshotId,H.TotalValue,H.LedgerValue,
                (SELECT SUM(I.CompanyValue) FROM dbo.InventoryValuationItems I WHERE I.SnapshotId=H.SnapshotId),
                (SELECT SUM(S.AllocatedValue) FROM dbo.InventoryValuationStores S WHERE S.SnapshotId=H.SnapshotId)
                FROM dbo.InventoryValuationSnapshots H ORDER BY H.SnapshotId""")
            self.ev.equal('valuation restore multiple snapshots',len(totals)>=2,True)
            for sid,total,ledger,items,stores in totals:
                self.ev.equal('valuation header and allocation parity '+str(sid),
                              (ledger,items,stores),(total,total,total))
            self.ev.equal('valuation per-item quantity/value allocation parity',self.query("""
                SELECT I.SnapshotId,I.ItemId FROM dbo.InventoryValuationItems I
                OUTER APPLY (SELECT SUM(S.Quantity) Q,SUM(S.AllocatedValue) V
                    FROM dbo.InventoryValuationStores S WHERE S.SnapshotId=I.SnapshotId AND S.ItemId=I.ItemId) X
                WHERE X.Q IS NULL OR X.V IS NULL OR X.Q<>I.CompanyQuantity OR X.V<>I.CompanyValue
                """),[])

        before=snapshot()
        for table in tables[:3]:
            self.ev.equal('valuation restore populated '+table,before[table]['rows']>0,True)
        verify_allocations()
        history=self.get(vp+'/history',**history_args)
        self.ev.equal('valuation restore latest snapshot ID',history['items'][0]['snapshot_id'],latest['snapshot_id'])
        self.ev.amount('valuation restore current GL before backup',latest['company_value'],self.expected[inv])
        svc=BackupRestoreService(cfg,self.store)
        start=perf_counter()
        backup=svc.create_backup(1)
        backup_seconds=perf_counter()-start
        target=svc.backup_dir/backup['file_name']
        verify_backup_manifest(target,cfg.sql.database)
        self.ev.equal('valuation backup verified digest',backup_digest(target),backup['sha256'])
        # This cancellation and subsequent capture really change stock, GL, and
        # all SQL040 tables. Do not update the independent expected ledger:
        # the successful restore must return to the exact pre-cancellation state.
        cancel_path=f"/api/purchasing/invoices/{invoice['invoice_id']}/cancel"
        self.post(cancel_path,cancel_date=self.today,reason='UAT post-backup mutation')
        self.ev.amount('valuation real post-backup ledger mutation',
                       self.ledger().get(inv,ZERO),self.expected[inv]-D(100))
        with patch.dict(os.environ,{'MOIT_STORE_VALUATION_PILOT':'1'}):
            after=self.post(vp+'/capture',request_id=str(uuid4()),evidence_ref='UAT post-backup valuation')
        self.ev.amount('valuation changed post-backup value',after['company_value'],self.expected[inv]-D(100))
        changed=snapshot()
        self.ev.equal('valuation post-backup snapshot row count',
                      changed['InventoryValuationSnapshots']['rows'],before['InventoryValuationSnapshots']['rows']+1)
        for table in ('InventoryValuationItems','InventoryValuationStores','StockBalances','JournalLines'):
            self.ev.equal('valuation post-backup mutation '+table,changed[table]!=before[table],True)
        start=perf_counter()
        self.ev.equal('valuation physical restore',svc.restore_backup(str(target),'RESTORE',1)['ok'],True)
        restore_seconds=perf_counter()-start
        self.ev.equal('valuation restore exact table digests',snapshot(),before)
        with self.store._connect() as db:
            verify_engine(db,database=True)
            cur=db.cursor()
            try:
                cur.execute("DBCC CHECKDB WITH NO_INFOMSGS, ALL_ERRORMSGS, TABLERESULTS;")
                errors=[]
                while True:
                    if cur.description:errors.extend(cur.fetchall())
                    if not cur.nextset():break
                self.ev.equal('valuation restore CHECKDB',len(errors),0)
                self.ev.equal('valuation restore MULTI_USER',cur.execute(
                    "SELECT user_access_desc FROM sys.databases WHERE name=DB_NAME()").fetchone()[0],"MULTI_USER")
            finally:finish_sql_cursor(cur)
        ensure_database_initialized(cfg)
        self.post('/api/auth/login',username='admin',password=password)
        verify_allocations()
        self.ev.equal('valuation restore history/timestamps exact',self.get(vp+'/history',**history_args),history)
        with patch.dict(os.environ,{'MOIT_STORE_VALUATION_PILOT':'1'}):
            self.ev.equal('valuation restore original RequestId replay',self.post(vp+'/capture',**vbody),latest)
        replay=self.post('/api/purchasing/invoices',**body)['invoice']
        self.ev.equal('valuation restore original purchase receipt',replay['invoice_id'],invoice['invoice_id'])
        self.ev.equal('valuation bootstrap and replay table digests',snapshot(),before)
        self.check('valuation restore exact independent ledger')
        self.ev.data['populated_valuation_restore']={'status':'PASS','backup_seconds':round(backup_seconds,3),
            'restore_seconds':round(restore_seconds,3),'backup_bytes':target.stat().st_size,
            'backup_sha256':backup['sha256'],'table_digests':before,'checkdb_errors':0,
            'scope':'isolated synthetic SQL lab only; prospective company WAC allocation'}
        self.ev.save()
        print('PASS populated valuation restore',json.dumps(self.ev.data['populated_valuation_restore']),flush=True)

    def verify_populated_lot_restore(self,password,code,item_id,lotpath,expected_balances):
        import hashlib
        from time import perf_counter
        from app.backup_store import BackupRestoreService,backup_digest,verify_backup_manifest
        from app.db_bootstrap import ensure_database_initialized
        cfg=self.app.state.settings
        lab_config(cfg.sql.server,cfg.sql.database)
        tables=("InventoryReorderRules","InventoryLotCounts","InventoryLotCountLines",
                "InventoryLotScopes","InventoryLiveLots","InventoryLotBalances",
                "InventoryLotMovements","InventoryLotCancellations","InventoryLotReclassifications","AnnualInventorySessions",
                "AnnualInventoryLines","AnnualInventoryAudit","StockBalances","Transactions",
                "TransactionLines","SalesInvoices","SalesInvoiceLines","PurchaseInvoices",
                "PurchaseInvoiceLines","SalesReturns","SalesReturnLines","PurchaseReturns",
                "PurchaseReturnLines","JournalHeaders","JournalLines","ItemCosts",
                "PostingRequests","SchemaMigrations")
        def snapshot():
            result={}
            for table in tables:
                rows=[repr(tuple(bytes(v) if isinstance(v,bytearray) else v for v in row))
                      for row in self.query("SELECT * FROM dbo."+table)]
                result[table]={"rows":len(rows),"sha256":hashlib.sha256(
                    "\\n".join(sorted(rows)).encode("utf-8")).hexdigest()}
            return result
        before=snapshot()
        for table in tables[:9]:
            self.ev.equal("lot restore populated "+table,before[table]["rows"]>0,True)
        svc=BackupRestoreService(cfg,self.store)
        start=perf_counter()
        backup=svc.create_backup(1)
        backup_seconds=perf_counter()-start
        target=svc.backup_dir/backup["file_name"]
        verify_backup_manifest(target,cfg.sql.database)
        self.ev.equal("lot backup verified digest",backup_digest(target),backup["sha256"])
        path="/api/kpi/inventory-insight/rule"
        self.call("PUT",path,json=dict(item_code=code,store_id=self.s1,minimum="8",target="10",enabled=True,revision=0))
        changed=snapshot()
        self.ev.equal("lot restore actual post backup mutation",changed["InventoryReorderRules"]["rows"],before["InventoryReorderRules"]["rows"]+1)
        self.ev.equal("lot restore configuration mutation no financial effect",
                      {k:v for k,v in changed.items() if k!="InventoryReorderRules"},
                      {k:v for k,v in before.items() if k!="InventoryReorderRules"})
        start=perf_counter()
        self.ev.equal("lot physical restore",svc.restore_backup(str(target),"RESTORE",1)["ok"],True)
        restore_seconds=perf_counter()-start
        self.ev.equal("lot restore exact table digests",snapshot(),before)
        with self.store._connect() as db:
            verify_engine(db,database=True)
            cur=db.cursor()
            cur.execute("DBCC CHECKDB WITH NO_INFOMSGS, ALL_ERRORMSGS, TABLERESULTS;")
            errors=[]
            while True:
                if cur.description:errors.extend(cur.fetchall())
                if not cur.nextset():break
            self.ev.equal("lot restore CHECKDB",len(errors),0)
            self.ev.equal("lot restore MULTI_USER",cur.execute(
                "SELECT user_access_desc FROM sys.databases WHERE name=DB_NAME()").fetchone()[0],"MULTI_USER")
        ensure_database_initialized(cfg)
        self.post("/api/auth/login",username="admin",password=password)
        actual={r["batch_code"]:dec(r["quantity"]) for r in self.get(lotpath+"/live",item_code=code,store_id=self.s1)["items"]}
        self.ev.equal("lot restore live balance parity",actual,expected_balances)
        self.ev.equal("lot restore bootstrap table digests",snapshot(),before)
        self.check("lot restore exact independent ledger")
        self.ev.data["populated_lot_restore"]={"status":"PASS","backup_seconds":round(backup_seconds,3),
            "restore_seconds":round(restore_seconds,3),"backup_bytes":target.stat().st_size,
            "backup_sha256":backup["sha256"],"table_digests":before,"checkdb_errors":0,
            "scope":"isolated synthetic SQL lab only"}
        self.ev.save()
        print("PASS populated lot restore",json.dumps(self.ev.data["populated_lot_restore"]),flush=True)

    def verify_populated_pos_restore(self,password,scope,body,did,cid,posted,mixed,mi,report):
        import hashlib
        from time import perf_counter
        from app.backup_store import BackupRestoreService, backup_digest, verify_backup_manifest
        from app.db_bootstrap import ensure_database_initialized
        cfg=self.app.state.settings
        # Revalidate the existing lab guard and actual database identity before
        # any restore. No production name, server or caller-supplied path.
        lab_config(cfg.sql.server,cfg.sql.database)
        with self.store._connect() as db:
            verify_engine(db,database=True)
            self.ev.equal('POS restore isolated database identity',
                          db.cursor().execute('SELECT DB_NAME()').fetchone()[0],cfg.sql.database)
        tables=('SalesInvoices','SalesInvoiceLines','PosDrafts','PosShifts',
                'PosInvoicePayments','PosShiftInvoices','PostingRequests',
                'JournalHeaders','JournalLines','Transactions','TransactionLines',
                'StockBalances','ItemCosts','SalesReturns','SchemaMigrations')
        def snapshot():
            result={}
            for table in tables:
                rows=[repr(tuple(bytes(v) if isinstance(v,bytearray) else v for v in row))
                      for row in self.query('SELECT * FROM dbo.'+table)]
                result[table]={'rows':len(rows),'sha256':hashlib.sha256(
                    '\\n'.join(sorted(rows)).encode('utf-8')).hexdigest()}
            return result
        before=snapshot()
        for table in ('SalesInvoices','SalesInvoiceLines','PosDrafts','PosShifts',
                      'PosInvoicePayments','PosShiftInvoices','PostingRequests','JournalLines','StockBalances'):
            self.ev.equal('POS restore populated '+table,before[table]['rows']>0,True)
        svc=BackupRestoreService(cfg,self.store)
        start=perf_counter()
        backup=svc.create_backup(1)
        backup_seconds=perf_counter()-start
        target=svc.backup_dir/backup['file_name']
        verify_backup_manifest(target,cfg.sql.database)
        self.ev.equal('POS backup digest',backup_digest(target),backup['sha256'])
        self.ev.equal('POS backup not yet restore-tested',backup['restore_tested'],False)
        spath='/api/sales/pos/shifts/'+scope['shift_id']
        # A real post-backup suspended draft is a harmless, observable change.
        # It must disappear after restore; it must never post to GL/stock.
        mutation_id=str(uuid4())
        mutation=dict(body,request_id=mutation_id)
        self.ev.equal('POS post-backup mutation suspended',
                      self.post(spath+'/drafts',**mutation)['draft']['status'],'SUSPENDED')
        mutated=snapshot()
        self.ev.equal('POS post-backup draft count',mutated['PosDrafts']['rows'],before['PosDrafts']['rows']+1)
        self.ev.equal('POS mutation no financial changes',
                      {k:v for k,v in mutated.items() if k!='PosDrafts'},
                      {k:v for k,v in before.items() if k!='PosDrafts'})
        start=perf_counter()
        self.ev.equal('POS physical restore',svc.restore_backup(str(target),'RESTORE',1)['ok'],True)
        restore_seconds=perf_counter()-start
        self.ev.equal('POS restored exact table digests',snapshot(),before)
        with self.store._connect() as db:
            verify_engine(db,database=True)
            cur=db.cursor()
            cur.execute('DBCC CHECKDB WITH NO_INFOMSGS, ALL_ERRORMSGS, TABLERESULTS;')
            errors=[]
            while True:
                if cur.description: errors.extend(cur.fetchall())
                if not cur.nextset(): break
            self.ev.equal('POS restored CHECKDB error count',len(errors),0)
            self.ev.equal('POS restored MULTI_USER',cur.execute(
                'SELECT user_access_desc FROM sys.databases WHERE name=DB_NAME()').fetchone()[0],'MULTI_USER')
        ensure_database_initialized(cfg)
        self.post('/api/auth/login',username='admin',password=password)
        self.ev.equal('POS restore shift report exact parity',self.get(spath+'/report'),report)
        terminal=self.post(spath+'/drafts/'+did+'/status',claim_id=cid)['draft']
        self.ev.equal('POS restore posted draft status',terminal['status'],'POSTED')
        self.ev.equal('POS restore posted draft invoice',terminal['invoice_id'],posted['invoice_id'])
        receipt=self.get('/api/sales/invoices/request-status/'+mixed['request_id'])
        self.ev.equal('POS restore mixed receipt committed',receipt['state'],'COMMITTED')
        self.ev.equal('POS restore mixed invoice identity',receipt['invoice']['invoice_id'],mi['invoice_id'])
        self.ev.equal('POS restore original mixed allocations',receipt['invoice']['payments'],mi['payments'])
        self.ev.equal('POS restore original tender receipt',receipt['invoice']['pos_receipt'],mi['pos_receipt'])
        self.ev.equal('POS restore replay returns original invoice',
                      self.post(spath+'/sales',**mixed)['invoice']['invoice_id'],mi['invoice_id'])
        self.ev.equal('POS restore replay no financial or draft mutation',snapshot(),before)
        self.check('POS restore exact independent ledger')
        self.ev.data['populated_pos_restore']={'status':'PASS','backup_seconds':round(backup_seconds,3),
            'restore_seconds':round(restore_seconds,3),'backup_sha256':backup['sha256'],
            'backup_bytes':target.stat().st_size,'table_digests':before,'checkdb_errors':0,
            'scope':'isolated synthetic SQL business cycle, not production RPO/RTO or physical device certification'}
        self.ev.save()
        print('PASS populated POS restore',json.dumps(self.ev.data['populated_pos_restore']),flush=True)

    def run(self,password):
        self.call('POST','/api/auth/login',json=dict(username='admin',password=password))
        from app.permissions import SCREEN_CATALOG
        if self.sql:
            missing=[x.screen_name for x in SCREEN_CATALOG if x.screen_name not in self.store.get_user_permissions(1)]
            self.ev.equal('initial SQL admin catalog missing entries',missing,[])
        health=self.get('/api/health')['database'];self.ev.equal('configured database mode',health['mode'],'sqlserver' if self.sql else 'demo');self.ev.equal('database healthy',health['ok'],True)
        years=self.get('/api/accounting/fiscal-years')['items']
        fy=next((y for y in years if y['start_date']<=self.today<=y['end_date']),None)
        if fy is None:fy=self.item('/api/accounting/fiscal-years',year_code=str(self.year),year_name='Synthetic fiscal year',start_date=self.start,end_date=self.end)
        self.fy=fy['fiscal_year_id']
        self.base=next(x['currency_id'] for x in self.get('/api/accounting/currencies')['items'] if x['is_base'])
        master=self.app.state.master_svc
        self.s1=master.create_store('UAT Store A',None,1)['store_id'];self.s2=master.create_store('UAT Store B',None,1)['store_id']
        self.branch=self.item('/api/accounting/branches',branch_name='UAT Branch',branch_code='UAT',store_ids=[self.s1,self.s2])['branch_id']
        self.cc=self.item('/api/accounting/cost-centers',center_name='UAT Trading',center_code='UATCC',branch_id=self.branch)['cost_center_id']
        cat=master.create_category('UAT goods',None,1)['category_id'];self.unit=master.create_unit('UAT unit',1)['unit_id']
        self.i1=master.create_item('UAT item A',cat,self.unit,1)['item_id'];self.i2=master.create_item('UAT item VAT',cat,self.unit,1)['item_id']
        self.sup=self.item('/api/purchasing/suppliers',supplier_name='UAT supplier');self.cus=self.item('/api/sales/customers',customer_name='UAT customer')
        self.box=self.item('/api/treasury/cash-boxes',box_name='UAT Cash',branch_id=self.branch,currency_id=self.base)
        self.bank=self.item('/api/treasury/bank-accounts',bank_name='UAT Bank',branch_id=self.branch,currency_id=self.base)
        self.refresh();a=self.codes;cash=self.box['account_id'];bank=self.bank['account_id'];ap=self.sup['account_id'];ar=self.cus['account_id'];inv=a['1105'];cap=a['3101'];rev=a['4101'];ret=a['4102'];cogs=a['5101']
        self.policies(mod_vat=False,mod_returns=True,mod_cheques=True,mod_fixed_assets=True,mod_maker_checker=False)
        self.check('empty opening ledger')
        # Unit aliases must resolve the specific unit, not the default or
        # numerically similar code; catalogue operations must not touch GL.
        pack=master.create_unit('UAT pack',1)['unit_id']
        pack_link=master.add_item_unit(self.i1,pack,6,False,1)['item_unit_id']
        alias_path=f'/api/master/items/units/{pack_link}/barcodes'
        self.item(alias_path,barcode='000123')
        self.item(alias_path,barcode='123')
        self.ev.equal('unit barcode leading zero preserves identity',self.get('/api/sales/pos-item/000123')['item']['barcode'],'000123')
        self.ev.equal('unit barcode returns exact pack',self.get('/api/sales/pos-item/000123')['item']['barcode_unit_id'],pack)
        self.ev.equal('unit barcode distinct numeric code',self.get('/api/sales/pos-item/123')['item']['barcode'],'123')
        self.call('POST',alias_path,status=400,json={'barcode':'000123'})
        self.call('POST',alias_path,status=400,json={'barcode':'bad/code'})
        self.ev.equal('unit barcode list count',len(self.get(alias_path)['items']),2)
        self.call('DELETE',alias_path+'/123',status=200)
        self.call('GET','/api/sales/pos-item/123',status=404)
        self.check('unit aliases do not create ledger movements')
        from app.pos_drafts import suspend,claim,release,post_claimed
        from app.posting_transaction import PostingConflict
        draft=str(uuid4()); claim_a=str(uuid4()); claim_b=str(uuid4())
        payload=self.invoice_body('sales',self.i1,1,150,'CASH',is_pos=True)
        snapshot={'price':'150.0000','vat':'0.0000','stock':'0.000'}
        provider=lambda p:dict(snapshot)
        held=suspend(self.store,draft,1,self.branch,payload,provider)
        self.ev.equal('draft suspended without posting',held['status'],'SUSPENDED')
        self.ev.equal('draft retry idempotent',suspend(self.store,draft,1,self.branch,payload,provider),held)
        snapshot['price']='151.0000'
        changed=claim(self.store,draft,1,self.branch,claim_a,1,provider)
        self.ev.equal('draft changed quote requires explicit review',changed['status'],'CHANGED')
        resumed=claim(self.store,draft,1,self.branch,claim_a,1,provider,changed['current_digest'])
        self.ev.equal('draft exclusive claim',resumed['status'],'CLAIMED')
        try:
            claim(self.store,draft,1,self.branch,claim_b,1,provider,changed['current_digest'])
        except PostingConflict:
            self.ev.equal('draft second claim rejected',True,True)
        else:
            raise AssertionError('second claim accepted')
        try:
            claim(self.store,draft,2,self.branch,claim_a,1,provider)
        except KeyError:
            self.ev.equal('draft different owner denied',True,True)
        else:
            raise AssertionError('foreign owner obtained draft')
        def injected_post(p,actor):
            raise RuntimeError('synthetic checkout fault')
        try:
            post_claimed(self.store,draft,1,self.branch,claim_a,provider,injected_post)
        except RuntimeError as exc:
            if str(exc)!='synthetic checkout fault':raise
        else:
            raise AssertionError('injected fault not propagated')
        self.ev.equal('failed draft checkout stays claimed',
                      claim(self.store,draft,1,self.branch,claim_a,2,provider)['status'],'CLAIMED')
        self.ev.equal('release draft back to suspended',release(self.store,draft,1,self.branch,claim_a)['status'],'SUSPENDED')
        self.check('draft state transitions leave GL unchanged')


        self.journal('opening capital',[(cash,30000),(bank,5000),(cap,-35000)])
        self.invoice('purchasing',self.invoice_body('purchasing',self.i1,100,100,'CASH'),'cash purchase',[(inv,10000),(cash,-10000)],10000)
        self.stock(self.i1,{self.s1:100,self.s2:0},10000,100)
        pbody=self.invoice_body('purchasing',self.i1,100,120,'CREDIT')
        p=self.invoice('purchasing',pbody,'credit purchase',[(inv,12000),(ap,-12000)],12000)
        scope_purchase_id=p['invoice_id']
        self.ev.equal('same purchase replay ID',self.post('/api/purchasing/invoices',**pbody)['invoice']['invoice_id'],p['invoice_id']);self.check('purchase replay unchanged')
        self.stock(self.i1,{self.s1:200,self.s2:0},22000,110)
        if self.sql:
            linked=self.query('SELECT StockTransId FROM dbo.PurchaseInvoices WHERE InvoiceId=?',p['invoice_id'])[0][0]
        else:
            linked=p['stock_trans_id']
        doc=b'UAT synthetic receiving document 12000.0000'
        attachment=self.post(f'/api/ops/transactions/{linked}/attachments',file_name='receiving.txt',content_base64=base64.b64encode(doc).decode())['attachment']
        fetched=self.client.get(f"/api/ops/attachments/{attachment['attachment_id']}")
        self.ev.equal('receipt attachment HTTP',fetched.status_code,200)
        self.ev.equal('receipt attachment bytes',fetched.content.hex(),doc.hex())
        if self.sql:
            linked_rows=self.query('SELECT TransId,FileData FROM dbo.TransactionAttachments WHERE AttachmentId=?',attachment['attachment_id'])
            self.ev.equal('receipt attachment SQL link',linked_rows[0][0],linked)
            self.ev.equal('receipt attachment SQL bytes',bytes(linked_rows[0][1]).hex(),doc.hex())
        self.check('financial document attachment unchanged GL')
        s=self.invoice('sales',self.invoice_body('sales',self.i1,40,150,'CREDIT'),'credit sale',[(ar,6000),(rev,-6000),(cogs,4400),(inv,-4400)],6000,4400)
        scope_sale_id=s['invoice_id']
        self.stock(self.i1,{self.s1:160,self.s2:0},17600,110)
        rbody=dict(original_invoice_id=s['invoice_id'],return_date=self.today,refund_type='CREDIT_NOTE',reason='UAT return',lines=[dict(original_line_id=s['lines'][0]['line_id'],quantity=10)])
        r=self.item('/api/returns/sales',**rbody);self.ev.amount('sales return amount',r['net_total_base'],1500)
        self.check('sales return',[(ret,1500),(ar,-1500),(inv,1100),(cogs,-1100)])
        self.stock(self.i1,{self.s1:170,self.s2:0},18700,110)
        self.call('POST','/api/returns/sales',status=400,json=dict(rbody,lines=[dict(original_line_id=s['lines'][0]['line_id'],quantity=31)]));self.check('over return rejected')
        self.voucher('supplier payment','PAYMENT',ap,4000,[(ap,4000),(cash,-4000)],p)
        self.voucher('customer receipt','RECEIPT',ar,2000,[(cash,2000),(ar,-2000)],s)
        for party,party_id,expected in [('CUSTOMERS',self.cus['customer_id'],2500),('SUPPLIERS',self.sup['supplier_id'],8000)]:
            age=self.get('/api/fin-reports/aging',party_type=party,as_of_date=self.today)
            self.ev.amount(party+' aging',next(r['total'] for r in age['rows'] if r['party_id']==party_id),expected)
        for endpoint,party,party_id,balance,expected in (
            ('/api/sales/customers','customer',self.cus['customer_id'],'receivable_balance_base',2500),
            ('/api/purchasing/suppliers','supplier',self.sup['supplier_id'],'payable_balance_base',8000),
        ):
            record=next(r for r in self.get(endpoint)['items'] if r[party+'_id']==party_id)
            self.ev.amount(party+' list net balance agrees with aging',record[balance],expected)
        self.reports('core')
        if self.sql:
            self.verify_executive_core(self.cus['customer_id'],self.i1)
        if self.sql:
            code=self.query("SELECT ItemCode FROM dbo.Items WHERE ItemId=?",self.i1)[0][0]
            args=dict(item_code=code,store_id=self.s1,date_from=self.today,date_to=self.today)
            ipath='/api/kpi/inventory-insight'
            info=self.get(ipath,**args,minimum='180',target='220')
            for key,value in [('stock_quantity',170),('suggested_order_quantity',50),
                              ('net_sold_quantity',30),('net_sales_excluding_tax',4500),
                              ('net_cogs',3300),('gross_profit',1200)]:
                self.ev.amount('G3 exact item insight '+key,info[key],value)
            self.ev.equal('G3 explicit threshold alert',info['stock_status'],'BELOW_MINIMUM')
            self.ev.equal('G3 no lot history invented',info['expiry_status'],'NOT_TRACKED')
            self.ev.equal('G3 no historical coverage claim',info['historical_coverage_verified'],False)
            self.ev.equal('G3 no automatic purchase',info['posting'],False)
            portfolio_path=ipath+'/portfolio'
            scope=dict(store_id=self.s1,date_from=self.today,date_to=self.today)
            ranking=self.get(portfolio_path,**scope,mode='profit')
            ranked=next(x for x in ranking['items'] if x['item_id']==self.i1)
            self.ev.amount('G3 portfolio profit exact',ranked['gross_profit'],1200)
            self.ev.equal('G3 portfolio no historical certification',ranking['historical_coverage_verified'],False)
            fast=self.get(portfolio_path,**scope,mode='fast')
            self.ev.equal('G3 portfolio active item',fast['items'][0]['item_id'],self.i1)
            self.ev.equal('G3 portfolio no missing stock idle',self.get(portfolio_path,**scope,mode='idle')['items'],[])
            self.call('GET',portfolio_path,status=400,params=dict(scope,mode='invalid'))
            unset=self.get(ipath,**args)
            self.ev.equal('G3 missing threshold no suggestion',unset['suggested_order_quantity'],None)
            self.ev.equal('G3 zero threshold preserved',self.get(ipath,**args,minimum='0',target='0')['minimum'],'0')
            self.call('GET',ipath,status=400,params=dict(args,minimum='1.0001'))
            self.call('GET',ipath,status=400,params=dict(args,minimum='180',target='100'))
            self.call('GET',ipath,status=404,params=dict(args,item_code='UAT-NOT-FOUND'))
            other=self.get(ipath,**dict(args,store_id=self.s2))
            self.ev.equal('G3 other store no observed sale',other['movement_status'],'NO_SALE_OBSERVED_IN_SELECTED_PERIOD')
            self.ev.equal('G3 other store no fabricated suggestion',other['suggested_order_quantity'],None)
            self.ev.amount('G3 observed daily gross sale',info['observed_daily_sales'],40)
            self.ev.amount('G3 stock cover days',info['indicative_stock_cover_days'],'4.25')
            rule_path=ipath+'/rule'
            alerts_path=ipath+'/alerts'
            rule=dict(item_code=code,store_id=self.s1,minimum='180',target='220',enabled=True,revision=0)
            self.ev.equal('G3 saved rule revision',self.call('PUT',rule_path,json=rule)['rule']['revision'],1)
            self.call('PUT',rule_path,status=409,json=rule)
            saved=self.get(ipath,**args)
            self.ev.equal('G3 saved threshold source',saved['threshold_source'],'SAVED')
            self.ev.amount('G3 saved suggestion',saved['suggested_order_quantity'],50)
            self.ev.equal('G3 store rule isolated',self.get(ipath,**dict(args,store_id=self.s2))['saved_rule'],None)
            other_code=self.query("SELECT ItemCode FROM dbo.Items WHERE ItemId=?",self.i2)[0][0]
            self.call('PUT',rule_path,json=dict(rule,item_code=other_code))
            first=self.get(alerts_path,store_id=self.s1,limit=1)
            self.ev.equal('G3 alert page bounded',len(first['items']),1)
            self.ev.equal('G3 configured low stock',first['items'][0]['stock_status'],'BELOW_MINIMUM')
            second=self.get(alerts_path,store_id=self.s1,limit=1,after_item_id=first['next_after_item_id'])
            self.ev.equal('G3 missing stock not zero',second['items'][0]['stock_status'],'NOT_RECORDED')
            self.ev.equal('G3 missing stock no order',second['items'][0]['suggested_order_quantity'],None)
            self.ev.equal('G3 keyset end',second['next_after_item_id'],None)
            self.call('PUT',rule_path,json=dict(rule,revision=1,enabled=False))
            self.ev.equal('G3 disabled rule not applied',self.get(ipath,**args)['threshold_source'],'NOT_CONFIGURED')
            self.ev.equal('G3 disabled rule removed from alert',len(self.get(alerts_path,store_id=self.s1)['items']),1)
            self.call('PUT',rule_path,status=400,json=dict(rule,revision=2,minimum='1.0001'))
            self.call('PUT',rule_path,json=dict(rule,revision=2))
            self.ev.equal('G3 reenabled rule revision',self.get(ipath,**args)['saved_rule']['revision'],3)
            from datetime import timedelta
            lotpath=ipath+'/lots'
            lotargs=dict(item_code=code,store_id=self.s1)
            self.ev.equal('G3 no synthetic lots',self.get(lotpath,**lotargs)['status'],'NOT_COUNTED')
            today=date.fromisoformat(self.today)
            lotbody=dict(**lotargs,request_id=str(uuid4()),evidence_ref='UAT documented count',
                lines=[dict(batch_code='B-LATE',expiry_date=(today+timedelta(days=60)).isoformat(),quantity='80'),
                       dict(batch_code='B-EARLY',expiry_date=(today+timedelta(days=5)).isoformat(),quantity='40'),
                       dict(batch_code='B-EXPIRED',expiry_date=(today-timedelta(days=1)).isoformat(),quantity='10'),
                       dict(batch_code='B-TODAY',expiry_date=self.today,quantity='10'),
                       dict(batch_code=None,expiry_date=None,quantity='30')])
            self.call('POST',lotpath+'/count',status=400,json=dict(lotbody,lines=lotbody['lines'][:-1]))
            self.call('POST',lotpath+'/count',status=400,json=dict(lotbody,lines=lotbody['lines']+[lotbody['lines'][0]]))
            saved_lot=self.post(lotpath+'/count',**lotbody)
            self.ev.equal('G3 lot count idempotency',self.post(lotpath+'/count',**lotbody),saved_lot)
            self.call('POST',lotpath+'/count',status=409,json=dict(lotbody,evidence_ref='different count'))
            lot=self.get(lotpath,**lotargs,requested='60')
            self.ev.equal('G3 lot count observation only',lot['status'],'OBSERVATION_MATCHES')
            self.ev.equal('G3 lot no live tracking',lot['live_tracking'],False)
            self.ev.amount('G3 eligible FEFO quantity',lot['eligible_quantity'],120)
            self.ev.equal('G3 FEFO order',[r['batch_code'] for r in lot['fefo_plan']],['B-EARLY','B-LATE'])
            self.ev.amount('G3 FEFO first quantity',lot['fefo_plan'][0]['quantity'],40)
            self.ev.amount('G3 FEFO second quantity',lot['fefo_plan'][1]['quantity'],20)
            self.ev.equal('G3 FEFO insufficient no plan',self.get(lotpath,**lotargs,requested='121')['fefo_plan'],[])
            self.ev.equal('G3 lot other store isolated',self.get(lotpath,**dict(lotargs,store_id=self.s2))['status'],'NOT_COUNTED')
            self.check('G3 analysis and rule changes leave independent ledger unchanged')
        # Existing cash POS accounting checks are preserved, now also exercising
        # the opt-in shift/draft HTTP path on the same independently valued sale.
        import os
        from unittest.mock import patch
        self.policies(mod_pos=True)
        with patch.dict(os.environ,{"MOIT_POS_WORKSPACE_PILOT":"1","MOIT_POS_MIXED_PILOT":"1"}):
            sid=str(uuid4()); did=str(uuid4()); cid=str(uuid4())
            opening=str(self.expected[cash])
            scope=dict(shift_id=sid,branch_id=self.branch,store_id=self.s1,
                       cash_box_id=self.box['cash_box_id'],opening_count=opening,device_label='UAT POS')
            path='/api/sales/pos/shifts'; spath=path+'/'+sid
            opened=self.post(path,**scope)['shift']
            self.ev.equal('shift opened',opened['status'],'OPEN')
            self.ev.equal('shift open replay',self.post(path,**scope)['shift'],opened)
            self.call('POST',path,status=409,json=dict(scope,shift_id=str(uuid4())))
            body=self.invoice_body('sales',self.i1,5,150,'CASH',is_pos=True,request_id=did)
            held=self.post(spath+'/drafts',**body)['draft']
            self.ev.equal('shift draft suspended',held['status'],'SUSPENDED')
            self.check('shift and held draft do not post')
            self.call('POST','/api/sales/invoices',status=409,json=dict(body,is_pos=False))
            close_request=dict(request_id=str(uuid4()),counted=opening,reason='')
            self.call('POST',spath+'/close',status=409,json=close_request)
            dpath=spath+'/drafts/'+did
            claimed=self.post(dpath+'/claim',claim_id=cid,revision=held['revision'])['draft']
            self.ev.equal('shift draft claimed',claimed['status'],'CLAIMED')
            self.call('POST',dpath+'/claim',status=409,json={'claim_id':str(uuid4()),'revision':held['revision']})
            # Two independently authenticated HTTP sessions compete to edit
            # the same claimed revision. The losing claim must never post.
            from fastapi.testclient import TestClient
            from concurrent.futures import ThreadPoolExecutor
            from threading import Barrier
            line=dict(item_id=self.i1,unit_id=self.unit,quantity='4.000',unit_price_foreign='150.0000')
            edit_payloads=[dict(claim_id=cid,next_claim_id=str(uuid4()),revision=claimed['revision'],lines=[line]) for _ in range(2)]
            gate=Barrier(2,timeout=15)
            with TestClient(self.app) as peer:
                self.call('POST','/api/auth/login',client=peer,json={'username':'admin','password':password})
                def attempt(args):
                    client,payload=args
                    gate.wait()
                    result=client.post(dpath+'/edit',json=payload)
                    return result.status_code,result.json()
                with ThreadPoolExecutor(max_workers=2) as pool:
                    replies=list(pool.map(attempt,[(self.client,edit_payloads[0]),(peer,edit_payloads[1])]))
            self.ev.equal('concurrent edit one success one conflict',sorted(x[0] for x in replies),[200,409])
            winner=next(i for i,r in enumerate(replies) if r[0]==200)
            edited=replies[winner][1]['draft']
            self.ev.equal('edit increments revision',edited['revision'],claimed['revision']+1)
            self.ev.amount('edit quantity saved',edited['payload']['lines'][0]['quantity'],4)
            self.ev.equal('edit replay same revision',self.post(dpath+'/edit',**edit_payloads[winner])['draft'],edited)
            self.ev.equal('old claim does not disclose payload','payload' in self.post(dpath+'/status',claim_id=cid)['draft'],False)
            self.ev.equal('new claim recovers persisted draft',self.post(dpath+'/status',claim_id=edited['claim_id'])['draft'],edited)
            self.call('POST',dpath+'/post',status=409,json={'claim_id':cid})
            self.check('concurrent draft edit no financial effect')
            # Least-privilege account can use own POS workflow but not edit,
            # export or read a different owner's draft.
            limited_pw=secrets.token_urlsafe(24)
            limited_id=self.item('/api/master/users',username='uat_pos_limited',full_name='UAT limited cashier',password=limited_pw,is_active=True)['user_id']
            permissions=self.get(f'/api/master/users/{limited_id}/permissions')['items']
            for p in permissions:
                if p['screen_name'] in ('QuickPOS','SalesInvoices'):p.update(can_view=True,can_add=True,can_edit=False)
                if p['screen_name']=='AuditLog':p.update(can_view=True,can_print=False)
            self.call('PUT',f'/api/master/users/{limited_id}/permissions',json={'permissions':permissions})
            with TestClient(self.app) as limited:
                self.call('POST','/api/auth/login',client=limited,json={'username':'uat_pos_limited','password':limited_pw})
                self.call('POST',dpath+'/edit',client=limited,status=403,json=edit_payloads[winner])
                self.call('POST',dpath+'/status',client=limited,status=409,json={'claim_id':edited['claim_id']})
                self.call('GET','/api/audit/financial-integrity/export',client=limited,status=403)
                self.call('GET','/api/sales/pos-search',client=limited,status=403)
                self.call('GET','/api/kpi/inventory-insight/stores',client=limited,status=403)
                self.call('GET','/api/kpi/inventory-insight/lots',client=limited,status=403,params=dict(item_code='000',store_id=self.s1))
                self.call('POST','/api/kpi/inventory-insight/lots/count',client=limited,status=403,
                          json=dict(request_id=str(uuid4()),item_code='000',store_id=self.s1,evidence_ref='denied',lines=[]))
                self.call('PUT','/api/kpi/inventory-insight/rule',client=limited,status=403,
                          json=dict(item_code='000',store_id=self.s1,minimum='1',target='2',enabled=True,revision=0))
                self.call('GET','/api/kpi/inventory-insight/alerts',client=limited,status=403,params=dict(store_id=self.s1))
                self.call('GET','/api/kpi/inventory-insight',client=limited,status=403,
                          params=dict(item_code='000',store_id=self.s1,date_from=self.today,date_to=self.today))
            # Temporarily grant user administration but not backup or financial privileges.
            elevated=[dict(p,can_view=True,can_edit=True) if p['screen_name']=='Users' else p for p in permissions]
            self.call('PUT',f'/api/master/users/{limited_id}/permissions',json={'permissions':elevated})
            with TestClient(self.app) as delegated:
                self.call('POST','/api/auth/login',client=delegated,json={'username':'uat_pos_limited','password':limited_pw})
                self.call('PUT',f'/api/master/users/{limited_id}/permissions',client=delegated,status=403,
                    json={'permissions':[{'screen_name':'BackupRestore','can_edit':True}]})
                self.call('PUT','/api/master/users/1/permissions',client=delegated,status=403,json={'permissions':[]})
                self.call('PUT','/api/master/users/1',client=delegated,status=403,
                    json={'username':'admin','full_name':'UAT attempted reset','password':'DeniedReset123!','is_active':True})
                self.call('PUT',f'/api/master/users/{limited_id}/permissions',json={'permissions':permissions})
                self.call('GET','/api/master/users',client=delegated,status=403)
            self.check('G4 delegated administration cannot escalate; revocation takes effect immediately')
            self.check('limited POS requests leave all GL unchanged')
            restore_edit=dict(claim_id=edited['claim_id'],next_claim_id=str(uuid4()),revision=edited['revision'],lines=[dict(line,quantity='5.000')])
            edited=self.post(dpath+'/edit',**restore_edit)['draft']
            cid=edited['claim_id']
            self.ev.amount('draft edit final quantity',edited['payload']['lines'][0]['quantity'],5)
            self.check('draft final edit no financial effect')
            posted=self.post(dpath+'/post',claim_id=cid)['invoice']
            self.ev.equal('draft post retry same invoice',self.post(dpath+'/post',claim_id=cid)['invoice']['invoice_id'],posted['invoice_id'])
            self.invoice('sales',body,'cash POS',[(cash,750),(rev,-750),(cogs,550),(inv,-550)],750,550,posted=posted)
            if self.sql:
                stale=self.get(lotpath,**lotargs,requested='1')
                self.ev.equal('G3 sale invalidates lot count',stale['status'],'STALE_RECOUNT_REQUIRED')
                self.ev.equal('G3 stale count no FEFO plan',stale['fefo_plan'],[])
                self.ev.equal('G3 stale count no eligible claim',stale['eligible_quantity'],None)
            mixed=self.invoice_body('sales',self.i1,2,150,'MIXED',is_pos=True,
                cash_received='120.0000',payments=[
                    {'method':'CASH','target_id':self.box['cash_box_id'],'amount':'100.0000'},
                    {'method':'BANK','target_id':self.bank['bank_account_id'],'amount':'100.0000'},
                    {'method':'CREDIT','target_id':self.cus['customer_id'],'amount':'100.0000'}])
            bad=dict(mixed,request_id=str(uuid4()),payments=[dict(mixed['payments'][0],amount='99.9999'),*mixed['payments'][1:]])
            self.call('POST',spath+'/sales',status=400,json=bad)
            self.check('mixed allocation mismatch leaves GL unchanged')
            quoted=self.post(spath+'/quote',**mixed)
            self.ev.equal('quote is not posting',quoted['posting'],False)
            self.ev.amount('mixed quote matches invoice due',quoted['quote']['net_base'],300)
            self.check('mixed quote no ledger effects')
            mi=self.post(spath+'/sales',**mixed)['invoice']
            self.invoice('sales',mixed,'mixed cash bank credit sale',[(cash,100),(bank,100),(ar,100),(rev,-300),(cogs,220),(inv,-220)],300,220,posted=mi)
            self.ev.amount('mixed initial paid',mi['initial_paid_base'],200)
            self.ev.amount('mixed receipt exact cash received',mi['pos_receipt']['cash_received'],120)
            self.ev.amount('mixed receipt exact change',mi['pos_receipt']['cash_change'],20)
            self.ev.amount('mixed paid',mi['paid_amount_base'],200)
            self.ev.equal('mixed retry same invoice',self.post(spath+'/sales',**mixed)['invoice']['invoice_id'],mi['invoice_id'])
            self.check('mixed retry unchanged')
            report=self.get(spath+'/report')
            for k,v in [('cash_sales_gross',850),('bank_sales_gross',100),('credit_sales_gross',100),('gross_posted_sales',1050)]:self.ev.amount('shift '+k,report[k],v)
            self.ev.equal('shift posted count',report['posted_count'],2)
            if self.sql:
                # Exercise the real restore path with nonempty, posted POS data,
                # not just an empty POS schema in the earlier financial lab.
                self.verify_populated_pos_restore(password, scope, body, did, cid, posted, mixed, mi, report)
            def check_mixed_open(expected,age_expected):
                rows=self.get('/api/treasury/open-invoices',voucher_type='RECEIPT',counter_account_id=ar,currency_id=self.base)['items']
                row=next((r for r in rows if r['invoice_id']==mi['invoice_id']),None)
                self.ev.amount('mixed open balance',row['remaining_foreign'] if row else 0,expected)
                age=self.get('/api/fin-reports/aging',party_type='CUSTOMERS',as_of_date=self.today)
                self.ev.amount('mixed aging total',next(r['total'] for r in age['rows'] if r['party_id']==self.cus['customer_id']),age_expected)
            check_mixed_open(100,2600)
            # First part is valid; second exceeds the original bank tender.
            # A rejected second part must rollback the first return and its GL/stock.
            split_path='/api/returns/distributed-sales'
            split=dict(request_id=str(uuid4()),original_invoice_id=mi['invoice_id'],return_date=self.today,
                       reason='UAT distributed return',
                       parts=[dict(refund_type='CASH',cash_box_id=self.box['cash_box_id'],
                                   lines=[dict(original_line_id=mi['lines'][0]['line_id'],quantity=0.5)]),
                              dict(refund_type='BANK',bank_account_id=self.bank['bank_account_id'],
                                   lines=[dict(original_line_id=mi['lines'][0]['line_id'],quantity=1)])])
            self.call('POST',split_path,status=400,json=split)
            self.check('distributed second-part failure rolls back first')
            split['parts'][1]['lines'][0]['quantity']=0.5
            distributed=self.item(split_path,**split)
            self.ev.amount('distributed return total',distributed['net_total_base'],150)
            self.ev.equal('distributed child count',len(distributed['documents']),2)
            self.check('distributed exact cash/bank return',[(ret,150),(cash,-75),(bank,-75),(inv,110),(cogs,-110)])
            self.ev.equal('distributed replay',self.item(split_path,**split),distributed)
            self.check('distributed replay does not duplicate')
            report=self.get(spath+'/report')
            self.ev.amount('shift attributed returns',report['attributed_return_total'],150)
            self.ev.amount('shift attributed net',report['attributed_net_sales'],900)
            for document in reversed(distributed['documents']):
                self.post(f"/api/returns/sales/{document['return_id']}/reverse",reversal_date=self.today,reason='reverse UAT distributed return')
            self.check('distributed reversal exact',[(ret,-150),(cash,75),(bank,75),(inv,-110),(cogs,110)])
            retbody=dict(original_invoice_id=mi['invoice_id'],return_date=self.today,refund_type='CREDIT_NOTE',reason='mixed UAT return',
                         lines=[dict(original_line_id=mi['lines'][0]['line_id'],quantity=1)])
            self.call('POST','/api/returns/sales',status=400,json=retbody)
            self.check('mixed refund above credit leg rejected')
            retbody['lines'][0]['quantity']=0.5
            mr=self.item('/api/returns/sales',**retbody)
            self.check('mixed credit-note return',[(ret,75),(ar,-75),(inv,55),(cogs,-55)])
            check_mixed_open(25,2525)
            receipt=self.voucher('mixed remaining credit settlement','RECEIPT',ar,25,[(cash,25),(ar,-25)],mi)
            check_mixed_open(0,2500)
            cancel_path=f"/api/sales/invoices/{mi['invoice_id']}/cancel"
            self.call('POST',cancel_path,status=400,json={'cancel_date':self.today,'reason':'must reverse settlements'})
            self.post(f"/api/treasury/vouchers/{receipt['voucher_id']}/cancel",cancel_date=self.today,reason='UAT reverse receipt')
            self.check('mixed settlement reversed',[(cash,-25),(ar,25)])
            self.post(f"/api/returns/sales/{mr['return_id']}/reverse",reversal_date=self.today,reason='UAT reverse return')
            self.check('mixed return reversed',[(ret,-75),(ar,75),(inv,-55),(cogs,55)])
            self.post(cancel_path,cancel_date=self.today,reason='UAT cancel mixed')
            self.check('mixed exact cancellation',[(cash,-100),(bank,-100),(ar,-100),(rev,300),(cogs,-220),(inv,220)])
            report=self.get(spath+'/report')
            self.ev.equal('shift cancelled count',report['cancelled_count'],1)
            self.ev.amount('shift posted gross after cancellation',report['gross_posted_sales'],750)
            self.ev.amount('shift exact expected cash',self.get(spath+'/close-preview')['expected_cash'],self.expected[cash])
            counted=str(self.expected[cash]-dec('0.0001'))
            self.call('POST',spath+'/close',status=400,json=dict(close_request,counted=counted))
            closing=dict(close_request,counted=counted,reason='UAT explicitly counted shortage')
            closed=self.post(spath+'/close',**closing)['shift']
            self.ev.amount('shift exact shortage',closed['difference'],'-0.0001')
            self.ev.equal('shift close replay',self.post(spath+'/close',**closing)['shift'],closed)
            self.ev.amount('shift report immutable closing shortage',self.get(spath+'/report')['shift']['difference'],'-0.0001')
            self.call('POST',spath+'/sales',status=409,json=dict(body,request_id=str(uuid4())))
            terminal=self.post(dpath+'/status',claim_id=cid)
            self.ev.equal('closed shift retains terminal draft status',terminal['shift_status'],'CLOSED')
            self.ev.equal('closed shift posted draft invoice link',terminal['draft']['invoice_id'],posted['invoice_id'])
            self.ev.equal('closed shift terminal recovery omits payload','payload' in terminal['draft'],False)
            self.call('POST',dpath+'/post',status=409,json={'claim_id':cid})
            self.ev.equal('closed shift original committed request recoverable',self.get('/api/sales/invoices/request-status/'+did)['invoice']['invoice_id'],posted['invoice_id'])
            self.check('shift closing preserves ledger without automatic adjustment')

            # One real stock unit in an independently scoped store; two distinct
            # authenticated cashiers and distinct cash accounts. Restore the
            # original fixture by normal reversals, never direct stock edits.
            self.item('/api/ops/transactions',request_id=str(uuid4()),trans_type='TRANSFER',
                      from_store_id=self.s1,to_store_id=self.s2,trans_date=self.today,
                      lines=[dict(item_id=self.i1,unit_id=self.unit,quantity=1)])
            self.check('last-unit race transfer no ledger change')
            self.stock(self.i1,{self.s1:164,self.s2:1},18150,110)
            second_box=self.item('/api/treasury/cash-boxes',box_name='UAT Race Cash',branch_id=self.branch,currency_id=self.base)
            second_cash=second_box['account_id']
            self.ev.equal('race independent cash accounts',second_cash!=cash,True)
            self.refresh()
            # limited user from the earlier RBAC fixture has QuickPOS and
            # SalesInvoices add but no edit; matching cash counts require no edit.
            def race(calls):
                barrier=Barrier(len(calls),timeout=15)
                def issue(spec):
                    client,url,payload=spec
                    barrier.wait()
                    response=client.post(url,json=payload)
                    return response.status_code,response.json()
                with ThreadPoolExecutor(max_workers=len(calls)) as pool:
                    return list(pool.map(issue,calls))
            sid_a,sid_b=str(uuid4()),str(uuid4())
            sa,sb=path+'/'+sid_a,path+'/'+sid_b
            opening_a=str(self.expected[cash]); opening_b='0.0000'
            opened_a=self.post(path,shift_id=sid_a,branch_id=self.branch,store_id=self.s2,
                               cash_box_id=self.box['cash_box_id'],opening_count=opening_a,device_label='UAT race A')['shift']
            with TestClient(self.app) as cashier_b:
                self.call('POST','/api/auth/login',client=cashier_b,json={'username':'uat_pos_limited','password':limited_pw})
                opened_b=self.call('POST',path,client=cashier_b,json=dict(shift_id=sid_b,branch_id=self.branch,store_id=self.s2,
                    cash_box_id=second_box['cash_box_id'],opening_count=opening_b,device_label='UAT race B'))['shift']
                self.ev.equal('race different owners',opened_a['owner_id']!=opened_b['owner_id'],True)
                for iteration in range(3):
                    ba=self.invoice_body('sales',self.i1,1,150,'CASH',is_pos=True,store_id=self.s2)
                    bb=dict(ba,request_id=str(uuid4()),cash_box_id=second_box['cash_box_id'])
                    replies=race([(self.client,sa+'/sales',ba),(cashier_b,sb+'/sales',bb)])
                    self.ev.equal('last unit exactly one committed sale '+str(iteration),sorted(x[0] for x in replies),[200,400])
                    winner=next(i for i,r in enumerate(replies) if r[0]==200)
                    win=replies[winner][1]['invoice'];win_account=(cash,second_cash)[winner]
                    win_client=(self.client,cashier_b)[winner];win_path=(sa,sb)[winner];win_body=(ba,bb)[winner]
                    self.check('last-unit single journal and stock issue',[(win_account,150),(rev,-150),(cogs,110),(inv,-110)])
                    self.stock(self.i1,{self.s1:164,self.s2:0},18040,110)
                    replay=self.call('POST',win_path+'/sales',client=win_client,json=win_body)['invoice']
                    self.ev.equal('last-unit winner exact replay',replay['invoice_id'],win['invoice_id'])
                    self.check('last-unit replay leaves all balances unchanged')
                    if self.sql:
                        losing_id=(bb,ba)[winner]['request_id']
                        self.ev.equal('losing request no committed posting record',len(self.query(
                            "SELECT RequestId FROM dbo.PostingRequests WHERE Operation=N'create_sales_invoice' AND RequestId=?",losing_id)),0)
                    self.post(f"/api/sales/invoices/{win['invoice_id']}/cancel",cancel_date=self.today,reason='UAT reverse last-unit winner')
                    self.check('last-unit normal reversal',[(win_account,-150),(rev,150),(cogs,-110),(inv,110)])
                    self.stock(self.i1,{self.s1:164,self.s2:1},18150,110)
                self.call('POST',sb+'/close',client=cashier_b,json=dict(request_id=str(uuid4()),counted=opening_b,reason=''))
            # Concurrent close and sale, same owner but independently authenticated
            # sessions. Either linearization is valid, never a sale outside close.
            race_body=self.invoice_body('sales',self.i1,1,150,'CASH',is_pos=True,store_id=self.s2)
            race_close=dict(request_id=str(uuid4()),counted=opening_a,reason='UAT concurrent close physical declaration')
            with TestClient(self.app) as peer:
                self.call('POST','/api/auth/login',client=peer,json={'username':'admin','password':password})
                sale_reply,close_reply=race([(self.client,sa+'/sales',race_body),(peer,sa+'/close',race_close)])
            self.ev.equal('race close succeeds',close_reply[0],200)
            self.ev.equal('race sale either commits before close or conflicts',sale_reply[0] in (200,409),True)
            close_evidence=close_reply[1]['shift']
            self.ev.equal('race shift closed',close_evidence['status'],'CLOSED')
            sold=sale_reply[0]==200
            expected_cash=dec(opening_a)+(dec(150) if sold else ZERO)
            self.ev.amount('race close includes only committed cash',close_evidence['expected_cash'],expected_cash)
            self.ev.amount('race close exact difference',close_evidence['difference'],dec(opening_a)-expected_cash)
            self.call('POST',sa+'/sales',status=409,json=dict(race_body,request_id=str(uuid4())))
            if sold:
                race_invoice=sale_reply[1]['invoice']
                recovered=self.get('/api/sales/invoices/request-status/'+race_body['request_id'])
                self.ev.equal('race committed response recoverable after shift close',recovered['state'],'COMMITTED')
                self.ev.equal('race recovered original invoice',recovered['invoice']['invoice_id'],race_invoice['invoice_id'])
                self.check('sale won close race',[(cash,150),(rev,-150),(cogs,110),(inv,-110)])
                self.stock(self.i1,{self.s1:164,self.s2:0},18040,110)
                self.post(f"/api/sales/invoices/{race_invoice['invoice_id']}/cancel",cancel_date=self.today,reason='UAT reverse close-race sale')
                self.check('race sale normal reversal',[(cash,-150),(rev,150),(cogs,-110),(inv,110)])
            else:
                self.ev.equal('race rejected sale has no committed response',self.get('/api/sales/invoices/request-status/'+race_body['request_id'])['state'],'UNKNOWN')
                self.check('close won race no sale effect')
            self.ev.equal('race close evidence immutable after reversal',self.get(sa+'/report')['shift'],close_evidence)
            self.ev.equal('race close replay exact',self.post(sa+'/close',**race_close)['shift'],close_evidence)
            self.stock(self.i1,{self.s1:164,self.s2:1},18150,110)
            self.item('/api/ops/transactions',request_id=str(uuid4()),trans_type='TRANSFER',
                      from_store_id=self.s2,to_store_id=self.s1,trans_date=self.today,
                      lines=[dict(item_id=self.i1,unit_id=self.unit,quantity=1)])
            self.check('POS races final ledger restored by normal documents')
            self.stock(self.i1,{self.s1:165,self.s2:0},18150,110)
            # Separate shift: preserve all earlier direct mixed-sale assertions.
            msid,mdid,mcid=str(uuid4()),str(uuid4()),str(uuid4())
            mpath=path+'/'+msid
            self.post(path,**dict(scope,shift_id=msid,opening_count=str(self.expected[cash])))
            mp=dict(mixed,request_id=mdid)
            self.call('POST',mpath+'/drafts',status=400,json=dict(mp,payments=bad['payments']))
            invalid_target=[dict(mp['payments'][0],target_id=second_box['cash_box_id']),*mp['payments'][1:]]
            self.call('POST',mpath+'/drafts',status=400,json=dict(mp,payments=invalid_target))
            self.check('mixed draft invalid allocations no GL')
            mh=self.post(mpath+'/drafts',**mp)['draft']
            self.ev.equal('mixed draft suspended',mh['status'],'SUSPENDED')
            self.ev.equal('mixed draft hold idempotent',self.post(mpath+'/drafts',**mp)['draft'],mh)
            self.call('POST',mpath+'/sales',status=409,json=mp)
            self.check('mixed draft hold no GL')
            self.stock(self.i1,{self.s1:165,self.s2:0},18150,110)
            mdpath=mpath+'/drafts/'+mdid
            mc=self.post(mdpath+'/claim',claim_id=mcid,revision=mh['revision'])['draft']
            self.ev.equal('mixed draft claim exact payments',mc['payload']['payments'],mp['payments'])
            self.ev.equal('mixed draft claim exact received',mc['payload']['cash_received'],mp['cash_received'])
            self.call('POST',mdpath+'/claim',status=409,json={'claim_id':str(uuid4()),'revision':mh['revision']})
            self.call('POST',mdpath+'/edit',status=400,json=dict(claim_id=mcid,next_claim_id=str(uuid4()),
                           revision=mc['revision'],lines=[dict(item_id=self.i1,unit_id=self.unit,quantity='2',unit_price_foreign='150')]))
            with patch.dict(os.environ,{"MOIT_POS_MIXED_PILOT":"0"}):
                self.call('POST',mdpath+'/post',status=400,json={'claim_id':mcid})
            self.check('mixed draft disabled pilot no GL')
            self.post(mdpath+'/release',claim_id=mcid)
            mrh=next(d for d in self.get('/api/sales/pos/workspace')['drafts'] if d['draft_id']==mdid)
            mcid=str(uuid4())
            mc=self.post(mdpath+'/claim',claim_id=mcid,revision=mrh['revision'])['draft']
            self.ev.equal('mixed draft status recovery exact payments',self.post(mdpath+'/status',claim_id=mcid)['draft']['payload']['payments'],mp['payments'])
            mm=self.post(mdpath+'/post',claim_id=mcid)['invoice']
            self.invoice('sales',mp,'resumed mixed sale',[(cash,100),(bank,100),(ar,100),(rev,-300),(cogs,220),(inv,-220)],300,220,posted=mm)
            self.ev.equal('mixed draft post replay exact',self.post(mdpath+'/post',claim_id=mcid)['invoice']['invoice_id'],mm['invoice_id'])
            self.check('mixed draft replay no GL duplication')
            self.ev.amount('mixed draft receipt change',mm['pos_receipt']['cash_change'],20)
            self.post(f"/api/sales/invoices/{mm['invoice_id']}/cancel",cancel_date=self.today,reason='UAT reverse resumed mixed sale')
            self.check('mixed draft reversal exact',[(cash,-100),(bank,-100),(ar,-100),(rev,300),(cogs,-220),(inv,220)])
            self.stock(self.i1,{self.s1:165,self.s2:0},18150,110)
            self.post(mpath+'/close',request_id=str(uuid4()),counted=str(self.expected[cash]),reason='')
            self.ev.equal('mixed draft terminal after close',self.post(mdpath+'/status',claim_id=mcid)['draft']['invoice_id'],mm['invoice_id'])

        self.stock(self.i1,{self.s1:165,self.s2:0},18150,110)
        tables=('SalesInvoices','SalesInvoiceLines','Transactions','JournalHeaders','JournalLines','ItemCosts','PostingRequests','AuditLog')
        before=[self.query('SELECT COUNT(*) FROM dbo.'+t)[0][0] for t in tables] if self.sql else None
        self.call('POST','/api/sales/invoices',status=400,json=self.invoice_body('sales',self.i1,166,150,'CASH'))
        split=self.invoice_body('sales',self.i1,100,150,'CASH')
        split['lines'].append(dict(split['lines'][0],quantity=66))
        self.call('POST','/api/sales/invoices',status=400,json=split)
        self.check('negative stock rejected')
        self.stock(self.i1,{self.s1:165,self.s2:0},18150,110)
        if self.sql:
            self.ev.equal('oversale no partial rows',[self.query('SELECT COUNT(*) FROM dbo.'+t)[0][0] for t in tables],before)
        scope_transfer=self.item('/api/ops/transactions',request_id=str(uuid4()),trans_type='TRANSFER',from_store_id=self.s1,to_store_id=self.s2,trans_date=self.today,lines=[dict(item_id=self.i1,unit_id=self.unit,quantity=20)])
        self.check('transfer no net GL');self.stock(self.i1,{self.s1:145,self.s2:20},18150,110)
        if self.sql:
            # Separate isolated app/session on same laboratory DB. Explicitly
            # constrain the lab admin for this HTTP test; no production changes.
            from app.main import create_app
            from app.config import SecurityStateStore
            from fastapi.testclient import TestClient
            tid=scope_transfer['trans_id']
            blob=b"synthetic cross-store restricted attachment"
            cross_att=self.post(f'/api/ops/transactions/{tid}/attachments',file_name='scope-test.txt',content_base64=base64.b64encode(blob).decode())['attachment']
            with tempfile.TemporaryDirectory() as directory:
                scoped_cfg=replace(self.app.state.settings,record_scope_pilot={"1":{"username":"admin","branch_ids":[self.branch],"store_ids":[self.s1]}})
                scoped_app=create_app(settings=scoped_cfg,security_state=SecurityStateStore(Path(directory)/"state.json"))
                with TestClient(scoped_app) as scoped:
                    self.call("POST","/api/auth/login",client=scoped,json={"username":"admin","password":password})
                    rows=self.call("GET","/api/ops/transactions",client=scoped,params={"page":1,"page_size":500}) 
                    reference=self.query("SELECT TransId FROM dbo.Transactions WHERE (FromStoreId IS NOT NULL OR ToStoreId IS NOT NULL) AND (FromStoreId IS NULL OR FromStoreId=?) AND (ToStoreId IS NULL OR ToStoreId=?) ORDER BY TransId DESC",self.s1,self.s1)
                    self.ev.equal("scope SQL count",rows["total_count"],len(reference))
                    self.ev.equal("scope SQL page exact",[r["trans_id"] for r in rows["items"]],[r[0] for r in reference[:500]])
                    self.call("GET",f"/api/ops/transactions/{tid}",client=scoped,status=404)
                    self.call("GET",f"/api/ops/attachments/{cross_att['attachment_id']}",client=scoped,status=404)
                    self.call("GET",f"/api/ops/transactions/{linked}",client=scoped)
                    fetched=scoped.get(f"/api/ops/attachments/{attachment['attachment_id']}")
                    self.ev.equal("scope allowed attachment HTTP",fetched.status_code,200)
                    self.ev.equal("scope allowed attachment bytes",fetched.content.hex(),doc.hex())
                    self.call("GET","/api/ops/transactions",client=scoped,status=403,params={"store_id":self.s2})
                    self.call("POST","/api/ops/transactions",client=scoped,status=403,json={"trans_type":"IN"})
                    for name,table,iid in (("sales","SalesInvoices",scope_sale_id),("purchasing","PurchaseInvoices",scope_purchase_id)):
                        route=f"/api/{name}/invoices"
                        result=self.call("GET",route,client=scoped,params={"page_size":200})
                        expected_ids=self.query(f"SELECT InvoiceId FROM dbo.{table} WHERE BranchId=? AND StoreId=? ORDER BY InvoiceDate DESC,InvoiceId DESC",self.branch,self.s1)
                        self.ev.equal("scoped invoice count "+name,result["total_count"],len(expected_ids))
                        self.ev.equal("scoped invoice ids "+name,[r["invoice_id"] for r in result["items"]],[r[0] for r in expected_ids[:200]])
                        self.ev.equal("scoped invoice detail "+name,self.call("GET",f"{route}/{iid}",client=scoped)["invoice_id"],iid)
                # A matching branch without store access cannot reveal a header.
                for branches,stores in (([self.branch],[self.s2]),([],[self.s1])):
                    other_cfg=replace(self.app.state.settings,record_scope_pilot={"1":{"username":"admin","branch_ids":branches,"store_ids":stores}})
                    other_app=create_app(settings=other_cfg,security_state=SecurityStateStore(Path(directory)/"other-state.json"))
                    with TestClient(other_app) as other:
                        self.call("POST","/api/auth/login",client=other,json={"username":"admin","password":password})
                        for name,table,iid in (("sales","SalesInvoices",scope_sale_id),("purchasing","PurchaseInvoices",scope_purchase_id)):
                            route=f"/api/{name}/invoices"
                            result=self.call("GET",route,client=other,params={"page_size":200})
                            reference=self.query(f"SELECT InvoiceId FROM dbo.{table} WHERE BranchId=? AND StoreId=? ORDER BY InvoiceDate DESC,InvoiceId DESC",branches[0],stores[0]) if branches and stores else []
                            self.ev.equal("foreign scope invoice count "+name,result["total_count"],len(reference))
                            self.ev.equal("foreign scope invoice list "+name,[r["invoice_id"] for r in result["items"]],[r[0] for r in reference[:200]])
                            self.call("GET",f"{route}/{iid}",client=other,status=404)
                # Explicit opt-in for transfer create only. Verify posting and
                # idempotency on actual isolated SQL. No extra financial posting.
                write_cfg=replace(self.app.state.settings,record_scope_pilot={"1":{"username":"admin","branch_ids":[self.branch],"store_ids":[self.s1,self.s2],"allow_transfer_create":True}})
                write_app=create_app(settings=write_cfg,security_state=SecurityStateStore(Path(directory)/"write-state.json"))
                with TestClient(write_app) as writer:
                    self.call("POST","/api/auth/login",client=writer,json={"username":"admin","password":password})
                    allowed=dict(request_id=str(uuid4()),trans_type="TRANSFER",from_store_id=self.s2,to_store_id=self.s1,trans_date=self.today,lines=[dict(item_id=self.i1,unit_id=self.unit,quantity=1)])
                    snapshot=self.query("SELECT COUNT(*) FROM dbo.Transactions")[0][0]
                    for bad in (dict(allowed,to_store_id=2147483647),dict(allowed,from_store_id=2147483647),dict(allowed,trans_type="OUT"),dict(allowed,vehicle_id=1)):
                        self.call("POST","/api/ops/transactions",client=writer,status=403,json=bad)
                    self.ev.equal("denied transfer leaves count unchanged",self.query("SELECT COUNT(*) FROM dbo.Transactions")[0][0],snapshot)
                    posted=self.call("POST","/api/ops/transactions",client=writer,json=allowed)["item"]
                    replay=self.call("POST","/api/ops/transactions",client=writer,json=allowed)["item"]
                    self.ev.equal("scoped transfer exact replay",posted,replay)
                    recovery=f"/api/ops/transaction-requests/{allowed['request_id']}"
                    self.ev.equal("scoped transfer recovery after commit",self.call("GET",recovery,client=writer),{"status":"COMMITTED","trans_id":posted["trans_id"]})
                    self.call("GET",recovery+"?operation=update",client=writer,status=403)
                    self.ev.equal("unknown scoped transfer recovery",self.call("GET",f"/api/ops/transaction-requests/{uuid4()}",client=writer),{"status":"NOT_FOUND"})
                    self.ev.equal("scoped transfer exactly one",self.query("SELECT COUNT(*) FROM dbo.Transactions")[0][0],snapshot+1)
                    self.stock(self.i1,{self.s1:146,self.s2:19},18150,110)
                    self.call("POST",f"/api/ops/transactions/{posted['trans_id']}/cancel",client=writer,status=403,json={"reason":"must not allow"})
                    self.call("POST","/api/sales/invoices",client=writer,status=403,json={})
                    self.call("POST","/api/purchasing/invoices",client=writer,status=403,json={})
                    self.call("POST",f"/api/ops/transactions/{posted['trans_id']}/cancel",json={"reason":"isolated scope test cleanup"})
                    self.check("scoped transfer create/replay/cancel by admin no GL")
                    self.stock(self.i1,{self.s1:145,self.s2:20},18150,110)
            print("PASS scoped movement paging/detail/attachment SQL both endpoints",flush=True)
            print("PASS scoped invoice two-dimension reads and atomic transfer write/replay",flush=True)
        self.policies(mod_vat=True,vat_mode='EXCLUSIVE',default_vat_rate='15.0000')
        pv=self.invoice('purchasing',self.invoice_body('purchasing',self.i2,10,100,'CREDIT'),'VAT purchase',[(inv,1000),(a['1107'],150),(ap,-1150)],1150)
        self.ev.amount('VAT purchase snapshot taxable',pv['lines'][0]['line_taxable_base'],1000)
        self.ev.amount('VAT purchase snapshot VAT',pv['lines'][0]['line_vat_base'],150)
        pr=self.item('/api/returns/purchases',original_invoice_id=pv['invoice_id'],return_date=self.today,refund_type='DEBIT_NOTE',lines=[dict(original_line_id=pv['lines'][0]['line_id'],quantity=2)])
        self.ev.amount('purchase return total',pr['net_total_base'],230);self.check('VAT purchase return',[(ap,230),(inv,-200),(a['1107'],-30)])
        sv=self.invoice('sales',self.invoice_body('sales',self.i2,4,200,'CREDIT'),'VAT sale',[(ar,920),(rev,-800),(a['210401'],-120),(cogs,400),(inv,-400)],920,400)
        self.ev.amount('VAT sale snapshot taxable',sv['lines'][0]['line_taxable_base'],800)
        self.ev.amount('VAT sale snapshot VAT',sv['lines'][0]['line_vat_base'],120)
        sr=self.item('/api/returns/sales',original_invoice_id=sv['invoice_id'],return_date=self.today,refund_type='CREDIT_NOTE',lines=[dict(original_line_id=sv['lines'][0]['line_id'],quantity=1)])
        self.ev.amount('VAT sales return total',sr['net_total_base'],230);self.check('VAT sales return',[(ret,200),(a['210401'],30),(ar,-230),(inv,100),(cogs,-100)])
        for endpoint,party,party_id,balance,expected in (
            ('/api/sales/customers','customer',self.cus['customer_id'],'receivable_balance_base',3190),
            ('/api/purchasing/suppliers','supplier',self.sup['supplier_id'],'payable_balance_base',8920),
        ):
            record=next(r for r in self.get(endpoint)['items'] if r[party+'_id']==party_id)
            self.ev.amount(party+' list balance after VAT credit/debit note',record[balance],expected)
        self.stock(self.i2,{self.s1:5,self.s2:0},500,100)
        vat=self.get('/api/vat/return',date_from=self.today,date_to=self.today)
        for k,v in [('input_vat_base',120),('output_vat_base',90),('net_vat_payable_base',-30)]:self.ev.amount('VAT '+k,vat['net_position'][k],v)
        self.ev.equal('VAT report reconciled',vat['gl_reconciliation']['is_reconciled'],True)
        self.policies(mod_vat=False)
        ch=self.voucher('incoming cheque','RECEIPT',ar,500,[(a['1103'],500),(ar,-500)],s,method='CHEQUE',cheque_no='UAT-CH1',cheque_due_date=self.today,cheque_bank_name='UAT Bank')
        self.post(f"/api/treasury/cheques/{ch['cheque_id']}/clear",bank_account_id=self.bank['bank_account_id'],clear_date=self.today)
        self.check('cheque cleared',[(bank,500),(a['1103'],-500)])
        self.call('POST',f"/api/treasury/cheques/{ch['cheque_id']}/clear",status=400,json=dict(bank_account_id=self.bank['bank_account_id'],clear_date=self.today));self.check('double clear rejected')
        asset=self.item('/api/assets',asset_name='UAT machine',purchase_date=self.today,depreciation_start_date=self.today,acquisition_cost_base=12000,salvage_value_base=1200,useful_life_months=12,post_acquisition_journal=True,credit_account_id=cash,branch_id=self.branch,cost_center_id=self.cc)
        self.check('asset acquisition',[(a['1201'],12000),(cash,-12000)])
        dep=self.post('/api/assets/depreciate',period_ym=self.today[:7],run_date=self.today,asset_id=asset['asset_id']);self.ev.amount('depreciation amount',dep['total_depreciation_base'],900)
        self.check('depreciation',[(a['5205'],900),(a['1202'],-900)])
        self.ev.equal('depreciation replay',self.post('/api/assets/depreciate',period_ym=self.today[:7],run_date=self.today,asset_id=asset['asset_id'])['posted_count'],0);self.check('depreciation replay unchanged')
        disp=self.post(f"/api/assets/{asset['asset_id']}/dispose",disposal_date=self.today,proceeds_base=11200,debit_account_id=cash);self.ev.amount('disposal gain',disp['gain_or_loss_base'],100)
        self.check('asset disposal',[(cash,11200),(a['1202'],900),(a['1201'],-12000),(a['4201'],-100)])
        self.reports('before inventory count')
        # Count actual stock, deliberately one shortage. Verify quantity and monetary posting.
        session=self.item('/api/ops/annual-inventory',inventory_year=self.year,store_id=self.s2,inventory_date=self.today)
        # SQL legacy procedure deliberately includes all active items, including
        # items with zero stock; Demo currently includes only positive quantities.
        counted={self.i1:19,self.i2:0} if self.sql else {self.i1:19}
        system={self.i1:20,self.i2:0} if self.sql else {self.i1:20}
        self.ev.equal('count fixture item set',sorted(ln['item_id'] for ln in session['lines']),sorted(counted))
        for ln in session['lines']:
            self.ev.amount('count opening system quantity',ln['system_quantity'],system[ln['item_id']])
            self.call('PUT',f"/api/ops/annual-inventory/lines/{ln['inventory_line_id']}",json={'counted_quantity':counted[ln['item_id']],'notes':'UAT actual count'})
        self.item(f"/api/ops/annual-inventory/{session['inventory_id']}/review")
        inv_id=session['inventory_id']
        original=self.app.state.ops_svc._post_inventory_variance_journal
        fired=[]
        rollback_tables=('Transactions','TransactionLines','JournalHeaders','JournalLines','AnnualInventoryAudit','AuditLog')
        before={t:self.query(f'SELECT COUNT(*) FROM dbo.{t}')[0][0] for t in rollback_tables} if self.sql else None
        def fail_after(*args,**kwargs):
            original(*args,**kwargs)
            fired.append(True)
            raise RuntimeError('injected count posting failure')
        with patch.object(self.app.state.ops_svc,'_post_inventory_variance_journal',side_effect=fail_after):
            self.call('POST',f'/api/ops/annual-inventory/{inv_id}/approve',status=500,json={'notes':'rollback test'})
        self.ev.equal('inventory fault fired after actual posting',len(fired),1)
        if self.sql:
            after={t:self.query(f'SELECT COUNT(*) FROM dbo.{t}')[0][0] for t in rollback_tables}
            self.ev.equal('inventory rollback all six table counts',after,before)
        self.check('inventory approval injected failure unchanged GL')
        self.stock(self.i1,{self.s1:145,self.s2:20},18150,110)
        self.ev.equal('inventory rollback leaves review',self.get(f'/api/ops/annual-inventory/{inv_id}')['item']['status'],'REVIEW' if self.sql else 'IN_REVIEW')
        closed=self.item(f'/api/ops/annual-inventory/{inv_id}/approve')
        self.ev.equal('approved count state',closed['status'],'CLOSED' if self.sql else 'APPROVED')
        self.check('inventory shortage',[(cogs,110),(inv,-110)])
        if self.sql:
            jrows=self.query("SELECT BranchId,TotalDebitBase,TotalCreditBase FROM dbo.JournalHeaders WHERE SourceModule=N'INVENTORY_VARIANCE' AND SourceRefId=? AND Status=N'POSTED'",inv_id)
            self.ev.equal('count one persistent variance journal',len(jrows),1)
            self.ev.equal('count journal store branch',jrows[0][0],self.branch)
            self.ev.amount('count journal debit',jrows[0][1],110)
            self.ev.amount('count journal credit',jrows[0][2],110)
        self.stock(self.i1,{self.s1:145,self.s2:19},18040,110)
        self.reports('after inventory count')
        # Independent approval maker/checker.
        from fastapi.testclient import TestClient
        pw=secrets.token_urlsafe(24)
        uid=self.item('/api/master/users',username='uat_checker',full_name='UAT independent checker',password=pw,is_active=True)['user_id']
        mat=self.get(f'/api/master/users/{uid}/permissions')['items']
        for row in mat:
            if row['screen_name'] in ('Dashboard','ApprovalsCenter','GeneralJournal'):row.update(can_view=True,can_edit=True)
        self.call('PUT',f'/api/master/users/{uid}/permissions',json={'permissions':mat})
        self.policies(mod_maker_checker=True,maker_checker_threshold='1000.0000')
        body=self.journal_body('additional approved capital',[(cash,1000),(cap,-1000)])
        draft=self.post('/api/gl/journals',**body);self.ev.equal('maker holds draft',draft['journal']['status'],'DRAFT');self.check('draft not posted')
        rid=draft['approval_request']['request_id']
        self.call('POST',f'/api/approvals/{rid}/approve',status=403,json={'decision_note':'self approval'});self.check('self approval rejected')
        with TestClient(self.app) as checker:
            self.call('POST','/api/auth/login',client=checker,json={'username':'uat_checker','password':pw})
            self.call('POST',f'/api/approvals/{rid}/approve',client=checker,json={'decision_note':'independent approved'})
        self.check('independent approval',[(cash,1000),(cap,-1000)])
        # A receipt above the threshold may only move once. Preserve the
        # submitted identity even if the approval order differs from creation.
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        def pending(name):
            data=dict(request_id=str(uuid4()),voucher_type="RECEIPT",payment_method="CASH",
                      cash_box_id=self.box["cash_box_id"],voucher_date=self.today,branch_id=self.branch,
                      counter_account_id=cap,currency_id=self.base,exchange_rate=1,
                      amount_foreign=1100,description=name, party_name="تجربة 00001")
            for field in ("branch_id","currency_id","cost_center_id"):
                self.call('POST','/api/treasury/vouchers',status=422,
                          json={**data, field:0, "request_id":str(uuid4())})
            for field in ("branch_id","counter_account_id","cost_center_id"):
                self.call('POST','/api/treasury/vouchers',status=400,
                          json={**data, field:2147483601, "request_id":str(uuid4())})
            submitted=self.post('/api/treasury/vouchers',**data)
            voucher=submitted["voucher"]
            self.ev.equal(name+" waiting",voucher["status"],"PENDING_APPROVAL")
            self.ev.equal(name+" no premature journal",voucher["journal_id"],None)
            self.ev.equal(name+" submission replay exact id",self.post('/api/treasury/vouchers',**data)["voucher"]["voucher_id"],voucher["voucher_id"])
            return voucher,submitted["approval_request"]["request_id"],data
        first,rid1,original=pending("تحقق اعتماد الخزينة أ")
        second,rid2,_=pending("تحقق اعتماد الخزينة ب")
        self.check("two pending treasury vouchers no GL")
        for entity in ("GL_JOURNAL","TREASURY_VOUCHER"):
            self.call("POST","/api/approvals/submit",status=403,json=dict(entity_type=entity,summary_ar="manual"))
        self.call("POST",f"/api/approvals/{rid1}/approve",status=403,json={})
        with TestClient(self.app) as checker:
            self.call('POST','/api/auth/login',client=checker,json={'username':'uat_checker','password':pw})
            self.call('POST',f'/api/approvals/{rid2}/reject',client=checker,status=400,json={'decision_note':'ر'*399+'🚚'})
            self.call('POST',f'/api/approvals/{rid2}/reject',client=checker,json={'decision_note':'مرفق ناقص'})
            rejected=self.get('/api/treasury/vouchers/'+str(second["voucher_id"]))
            self.ev.equal("rejected voucher preserved",[rejected[k] for k in ("status","voucher_no","journal_id")],["REJECTED",second["voucher_no"],None])
            self.check("treasury reject no GL")
            endpoint=f"/api/approvals/{rid1}/approve"
            # Exercise private posting path under rollback before the actual race.
            if self.sql and self.ev.path.name.endswith("-2.json"):
                if self.precommit_probe("POST",endpoint,{"json":{"decision_note":"اعتماد"}},checker) is not None:
                    raise AssertionError("approval did not reach the precommit guard")
            barrier=Barrier(2)
            def approve(_):
                barrier.wait(timeout=15)
                return checker.post(endpoint,json={"decision_note":"مراجعة مستقلة"}).status_code
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.ev.equal("exactly one treasury approval",sorted(pool.map(approve,range(2))),[200,400])
        vid=first["voucher_id"]
        current=self.get('/api/treasury/vouchers/'+str(vid))
        self.ev.equal("treasury voucher unchanged identity",[current[k] for k in ("status","voucher_id","voucher_no","party_name")],["POSTED",vid,first["voucher_no"],"تجربة 00001"])
        self.ev.equal("treasury single journal",bool(current["journal_id"]),True)
        self.ev.equal("treasury replay after checker",self.post('/api/treasury/vouchers',**original)["voucher"]["voucher_id"],vid)
        self.check("approved treasury receipt once",[(cash,1100),(cap,-1100)])
        self.post(f"/api/treasury/vouchers/{vid}/cancel",cancel_date=self.today,reason="عكس اختبار الاعتماد")
        self.check("approved treasury reversal",[(cash,-1100),(cap,1100)])
        self.policies(mod_maker_checker=False)
        # Currency revaluation using a foreign monetary account balance; independent expected gain.
        fx=next(x for x in self.get('/api/accounting/currencies')['items'] if not x['is_base'])
        fxid=fx['currency_id'];rate=500
        fs=self.invoice('sales',self.invoice_body('sales',self.i1,10,2,'CREDIT',currency_id=fxid,exchange_rate=500),'foreign credit sale',[(ar,10000),(rev,-10000),(cogs,1100),(inv,-1100)],10000,1100)
        fv=self.voucher('foreign receipt at new rate','RECEIPT',ar,20,[(cash,11000),(ar,-10000),(a['4202'],-1000)],fs,currency_id=fxid,exchange_rate=550)
        self.ev.amount('realized FX gain',fv['realized_fx_diff_base'],1000)
        self.stock(self.i1,{self.s1:135,self.s2:19},16940,110)
        self.reports('foreign settlement')
        self.post('/api/gl/journals',request_id=str(uuid4()),journal_date=self.today,description='FX deposit',branch_id=self.branch,lines=[dict(account_id=bank,currency_id=fxid,exchange_rate=rate,debit_foreign=100),dict(account_id=cap,currency_id=fxid,exchange_rate=rate,credit_foreign=100)])
        self.check('FX capital deposit',[(bank,50000),(cap,-50000)])
        prev=self.get('/api/closing/fx-reval/preview',currency_id=fxid,reval_date=self.today,closing_rate=550,branch_id=self.branch)
        self.ev.amount('FX independent gain preview',prev['total_gain_loss_base'],5000)
        self.post('/api/closing/fx-reval/execute',currency_id=fxid,reval_date=self.today,closing_rate=550,branch_id=self.branch,auto_reverse=False)
        self.check('FX revaluation',[(bank,5000),(a['4202'],-5000)])
        # Actual 100-line financial posting; new synthetic item in generated lab DB only.
        if self.sql:
            bulk_item=master.create_item('UAT 100-row item',cat,self.unit,1)['item_id']
            quantities=[1 if n%2==0 else 2 for n in range(100)]
            for kind,price,entries,total,cost in (
                ('purchasing',10,[(inv,1500),(ap,-1500)],1500,None),
                ('sales',15,[(ar,2250),(rev,-2250),(cogs,1500),(inv,-1500)],2250,1500),
            ):
                body=self.invoice_body(kind,bulk_item,1,price,'CREDIT')
                body['lines']=[dict(item_id=bulk_item,unit_id=self.unit,quantity=q,unit_price_foreign=price) for q in quantities]
                invoice=self.invoice(kind,body,'v192 100-row '+kind,entries,total,cost)
                self.ev.equal(kind+' 100-row count',len(invoice['lines']),100)
                self.ev.equal(kind+' exact 100 quantities',sorted(dec(x['quantity']) for x in invoice['lines']),sorted(dec(q) for q in quantities))
                self.ev.equal(kind+' exact 100 prices',[dec(x['unit_price_foreign']) for x in invoice['lines']],[dec(price)]*100)
                table='PurchaseInvoices' if kind=='purchasing' else 'SalesInvoices'
                before=self.query(f'SELECT COUNT(*) FROM dbo.{table}')[0][0]
                replay=self.post('/api/'+kind+'/invoices',**body)['invoice']
                self.ev.equal(kind+' 100-row replay ID',replay['invoice_id'],invoice['invoice_id'])
                self.ev.equal(kind+' replay document count',self.query(f'SELECT COUNT(*) FROM dbo.{table}')[0][0],before)
                self.check(kind+' 100-row replay unchanged GL')
                self.stock(bulk_item,{self.s1:150 if kind=='purchasing' else 0,self.s2:0},1500 if kind=='purchasing' else 0,10 if kind=='purchasing' else 0)
        if self.sql:
            # Opt-in only on synthetic bulk item.
            from datetime import timedelta
            from concurrent.futures import ThreadPoolExecutor
            from threading import Barrier
            code=self.query('SELECT ItemCode FROM dbo.Items WHERE ItemId=?',bulk_item)[0][0]
            lotpath='/api/kpi/inventory-insight/lots'
            early=(date.today()+timedelta(days=5)).isoformat()
            late=(date.today()+timedelta(days=60)).isoformat()
            self.invoice('purchasing',self.invoice_body('purchasing',bulk_item,10,10,'CREDIT'),
                'lot opening purchase',[(inv,100),(ap,-100)],100)
            transfer=dict(request_id=str(uuid4()),trans_type='TRANSFER',from_store_id=self.s1,to_store_id=self.s2,trans_date=self.today,
                          lines=[dict(item_id=bulk_item,unit_id=self.unit,quantity=2)])
            self.item('/api/ops/transactions',**transfer)
            for sid,lines in ((self.s1,[dict(batch_code='EARLY',expiry_date=early,quantity='3'),dict(batch_code='LATE',expiry_date=late,quantity='5')]),
                              (self.s2,[dict(batch_code='LATE',expiry_date=late,quantity='2')])):
                count=self.post(lotpath+'/count',request_id=str(uuid4()),item_code=code,store_id=sid,evidence_ref='UAT physical count',lines=lines)
                self.call('POST',lotpath+'/activate',status=400,json=dict(item_code=code,store_id=sid,count_id=count['count_id']))
                with patch.dict(os.environ,{"MOIT_LIVE_LOT_PILOT":"1"}):
                    self.post(lotpath+'/activate',item_code=code,store_id=sid,count_id=count['count_id'])
            def balances(sid):
                return {x['batch_code']:dec(x['quantity']) for x in self.get(lotpath+'/live',item_code=code,store_id=sid)['items']}
            self.ev.equal('live lot initial scope',balances(self.s1),{'EARLY':D(3),'LATE':D(5)})
            receipt=self.invoice_body('purchasing',bulk_item,2,10,'CREDIT')
            self.call('POST','/api/purchasing/invoices',status=400,json=receipt)
            self.check('tracked receipt missing lots rollback')
            receipt['lot_receipts']=[dict(item_id=bulk_item,batch_code='NEW',expiry_date=late,quantity='1')]
            self.call('POST','/api/purchasing/invoices',status=400,json=receipt)
            self.check('tracked receipt wrong lot quantity rollback')
            receipt['lot_receipts'][0]['quantity']='2'
            received=self.invoice('purchasing',receipt,'tracked receipt',[(inv,20),(ap,-20)],20)
            self.ev.equal('tracked receipt lot',balances(self.s1)['NEW'],D(2))
            self.ev.equal('tracked receipt replay',self.post('/api/purchasing/invoices',**receipt)['invoice']['invoice_id'],received['invoice_id'])
            self.check('tracked receipt replay unchanged')
            sale=self.invoice_body('sales',bulk_item,4,15,'CREDIT')
            sold=self.invoice('sales',sale,'tracked FEFO sale',[(ar,60),(rev,-60),(cogs,40),(inv,-40)],60,40)
            self.ev.equal('FEFO exact consumed earliest',balances(self.s1)['EARLY'],D(0))
            self.ev.equal('FEFO remaining later',balances(self.s1)['LATE'],D(4))
            self.ev.equal('FEFO sale replay',self.post('/api/sales/invoices',**sale)['invoice']['invoice_id'],sold['invoice_id'])
            self.check('FEFO replay unchanged')
            self.call('POST','/api/returns/sales',status=400,json=dict(original_invoice_id=sold['invoice_id'],return_date=self.today,
                refund_type='CREDIT_NOTE',reason='blocked until original lot linkage',lines=[dict(original_line_id=sold['lines'][0]['line_id'],quantity=1)]))
            self.check('missing original batch declaration blocked without GL')
            rbody=dict(request_id=str(uuid4()),original_invoice_id=sold['invoice_id'],return_date=self.today,
                refund_type='CREDIT_NOTE',reason='UAT physical returned batch',
                lines=[dict(original_line_id=sold['lines'][0]['line_id'],quantity=1)],
                lot_returns=[dict(item_id=bulk_item,batch_code='NEW',quantity='1')])
            self.call('POST','/api/returns/sales',status=400,json=rbody)
            self.check('wrong original return batch rejected')
            rbody['lot_returns'][0]['batch_code']='EARLY'
            sr=self.item('/api/returns/sales',**rbody)
            self.check('tracked sales return',[(ret,15),(ar,-15),(inv,10),(cogs,-10)])
            self.ev.equal('sales return exact original batch',balances(self.s1)['EARLY'],D(1))
            self.ev.equal('sales return replay',self.item('/api/returns/sales',**rbody),sr)
            self.check('tracked return replay unchanged')
            self.call('POST',f"/api/sales/invoices/{sold['invoice_id']}/cancel",status=400,
                      json=dict(cancel_date=self.today,reason='must reverse return first'))
            self.post(f"/api/returns/sales/{sr['return_id']}/reverse",reversal_date=self.today,reason='UAT reverse original batch')
            self.check('tracked sales return reversal',[(ret,-15),(ar,15),(inv,-10),(cogs,10)])
            self.ev.equal('sales return reversal exact original batch',balances(self.s1)['EARLY'],D(0))
            self.post(f"/api/sales/invoices/{sold['invoice_id']}/cancel",cancel_date=self.today,reason='UAT exact lot cancellation')
            self.check('tracked sale cancellation',[(ar,-60),(rev,60),(cogs,-40),(inv,40)])
            self.ev.equal('tracked cancellation exact original lot',balances(self.s1)['EARLY'],D(3))
            moved=self.item('/api/ops/transactions',**dict(transfer,request_id=str(uuid4())))
            self.ev.equal('tracked transfer source',balances(self.s1)['EARLY'],D(1))
            self.ev.equal('tracked transfer destination',balances(self.s2)['EARLY'],D(2))
            self.post(f"/api/ops/transactions/{moved['trans_id']}/cancel",reason='UAT reverse transfer')
            self.ev.equal('tracked transfer reversal',balances(self.s1)['EARLY'],D(3))
            self.ev.equal('tracked transfer reversal destination',balances(self.s2)['EARLY'],D(0))
            self.check('tracked transfer and reversal no GL')
            pbody=dict(request_id=str(uuid4()),original_invoice_id=received['invoice_id'],return_date=self.today,
                refund_type='DEBIT_NOTE',reason='UAT physical purchase return',
                lines=[dict(original_line_id=received['lines'][0]['line_id'],quantity=1)],
                lot_returns=[dict(item_id=bulk_item,batch_code='NEW',quantity='1')])
            pr=self.item('/api/returns/purchases',**pbody)
            self.check('tracked purchase return',[(inv,-10),(ap,10)])
            self.ev.equal('purchase return original lot',balances(self.s1)['NEW'],D(1))
            self.post(f"/api/returns/purchases/{pr['return_id']}/reverse",reversal_date=self.today,reason='UAT reverse purchase return')
            self.check('tracked purchase return reversal',[(inv,10),(ap,-10)])
            self.ev.equal('purchase return reverse original lot',balances(self.s1)['NEW'],D(2))
            alerts=self.get(lotpath+'/expiry-alerts',store_id=self.s1,near_days=10)
            self.ev.equal('tracked expiry alert scoped only',[(x['batch_code'],x['status']) for x in alerts['items']],[('EARLY','NEAR_EXPIRY')])
            self.post(f"/api/purchasing/invoices/{received['invoice_id']}/cancel",cancel_date=self.today,reason='UAT exact lot cancellation')
            self.check('tracked receipt cancellation',[(inv,-20),(ap,20)])
            self.ev.equal('tracked receipt reverse exact lot',balances(self.s1)['NEW'],D(0))
            barrier=Barrier(2)
            def last_lot(_):
                body=self.invoice_body('sales',bulk_item,8,15,'CREDIT')
                with TestClient(self.app) as client:
                    self.call('POST','/api/auth/login',client=client,json={'username':'admin','password':password})
                    barrier.wait(timeout=20)
                    result=client.post('/api/sales/invoices',json=body)
                    return result.status_code,result.json()
            with ThreadPoolExecutor(max_workers=2) as pool: replies=list(pool.map(last_lot,range(2)))
            self.ev.equal('tracked last unit concurrent single winner',sorted(r[0] for r in replies),[200,400])
            winner=next(r[1]['invoice'] for r in replies if r[0]==200)
            self.check('tracked race exact single GL',[(ar,120),(rev,-120),(cogs,80),(inv,-80)])
            self.ev.equal('tracked race no negative quantity',sum(balances(self.s1).values()),D(0))
            self.post(f"/api/sales/invoices/{winner['invoice_id']}/cancel",cancel_date=self.today,reason='UAT reverse race winner')
            self.check('tracked race reversal exact',[(ar,-120),(rev,120),(cogs,-80),(inv,80)])
            self.stock(bulk_item,{self.s1:8,self.s2:2},100,10)
            self.ev.equal('tracked race restoration exact',balances(self.s1)['EARLY'],D(3))
            pos_body=self.invoice_body('sales',bulk_item,1,15,'CASH',is_pos=True)
            plan=self.post('/api/sales/pos/lot-plan',store_id=self.s1,lines=pos_body['lines'])
            self.ev.equal('POS physical confirmation required',plan['required'],True)
            self.ev.equal('POS physical first lot',plan['items'][0]['batch_code'],'EARLY')
            self.call('POST','/api/sales/invoices',status=400,json=pos_body)
            self.check('POS missing physical confirmation no GL')
            self.call('POST','/api/sales/invoices',status=400,json=dict(pos_body,lot_confirmation='0'*64))
            self.check('POS wrong physical confirmation no GL')
            pos_body['lot_confirmation']=plan['confirmation']
            p_sale=self.invoice('sales',pos_body,'POS physically confirmed lot',[(cash,15),(rev,-15),(cogs,10),(inv,-10)],15,10)
            self.ev.equal('POS confirmed exact lot decrement',balances(self.s1)['EARLY'],D(2))
            self.post(f"/api/sales/invoices/{p_sale['invoice_id']}/cancel",cancel_date=self.today,reason='UAT reverse physical lot sale')
            self.check('POS physical confirmation reversal',[(cash,-15),(rev,15),(cogs,-10),(inv,10)])
            self.ev.equal('POS exact original lot restored',balances(self.s1)['EARLY'],D(3))
            # Independent second tracked item demonstrates pure zero-net redistribution.
            other_code=self.query('SELECT ItemCode FROM dbo.Items WHERE ItemId=?',self.i2)[0][0]
            other_count=self.post(lotpath+'/count',request_id=str(uuid4()),item_code=other_code,store_id=self.s1,
                evidence_ref='UAT zero-net physical count',lines=[
                    dict(batch_code='A',expiry_date=early,quantity='2'),
                    dict(batch_code='B',expiry_date=late,quantity='3')])
            with patch.dict(os.environ,{"MOIT_LIVE_LOT_PILOT":"1"}):
                self.post(lotpath+'/activate',item_code=other_code,store_id=self.s1,count_id=other_count['count_id'])
            # Separate year/store session; existing S2 annual count is already closed.
            # S1 tracked item shortage, all other current quantities unchanged.
            count=self.item('/api/ops/annual-inventory',inventory_year=self.year,store_id=self.s1,inventory_date=self.today)
            for ln in count['lines']:
                qty='7' if ln['item_id']==bulk_item else str(ln['system_quantity'])
                self.call('PUT',f"/api/ops/annual-inventory/lines/{ln['inventory_line_id']}",json=dict(counted_quantity=qty))
            aid=count['inventory_id']
            self.call('POST',f'/api/ops/annual-inventory/{aid}/approve',status=400,json={'notes':'missing physical lots'})
            self.check('tracked annual missing evidence rollback')
            rows=[dict(item_id=bulk_item,batch_code='EARLY',expiry_date=early,quantity='1'),
                  dict(item_id=bulk_item,batch_code='LATE',expiry_date=late,quantity='6'),
                  dict(item_id=self.i2,batch_code='A',expiry_date=early,quantity='1'),
                  dict(item_id=self.i2,batch_code='B',expiry_date=late,quantity='4')]
            body=dict(notes='UAT actual shortage',lot_evidence='UAT physical batch recount',lot_counts=rows)
            with patch.object(self.app.state.ops_svc,'_post_inventory_variance_journal',side_effect=RuntimeError('injected lot variance GL failure')):
                self.call('POST',f'/api/ops/annual-inventory/{aid}/approve',status=500,json=body)
            self.ev.equal('tracked annual rollback exact lot',balances(self.s1)['EARLY'],D(3))
            self.check('tracked annual GL failure rollback')
            self.ev.equal('tracked reclassification rollback rows',
                self.query('SELECT COUNT(*) FROM dbo.InventoryLotReclassifications WHERE InventoryId=?',aid)[0][0],0)
            self.item(f'/api/ops/annual-inventory/{aid}/approve',**body)
            self.ev.equal('tracked annual mixed shortage lot',balances(self.s1)['EARLY'],D(1))
            self.ev.equal('tracked annual mixed increase lot',balances(self.s1)['LATE'],D(6))
            self.ev.equal('tracked annual redistribution zero sum per item',
                self.query('SELECT ItemId,SUM(DeltaQty) FROM dbo.InventoryLotReclassifications WHERE InventoryId=? GROUP BY ItemId ORDER BY ItemId',aid),
                [(i,D(0)) for i in sorted([bulk_item,self.i2])])
            self.ev.equal('tracked annual pure redistribution quantities',
                {x['batch_code']:dec(x['quantity']) for x in self.get(lotpath+'/live',item_code=other_code,store_id=self.s1)['items']},
                {'A':D(1),'B':D(4)})
            self.stock(self.i2,{self.s1:5,self.s2:0},500,100)
            self.check('tracked annual variance',[(cogs,10),(inv,-10)])
            self.stock(bulk_item,{self.s1:7,self.s2:2},90,10)
            self.verify_populated_lot_restore(password,code,bulk_item,lotpath,balances(self.s1))
        if self.sql:
            from datetime import timedelta
            from decimal import localcontext
            path='/api/kpi/inventory-insight/ledger-turnover'
            # Prospective valuation snapshot: exact total and deterministic allocation.
            vp='/api/kpi/inventory-insight/valuation'
            vbody=dict(request_id=str(uuid4()),evidence_ref='UAT observed store allocation')
            self.call('POST',vp+'/capture',status=400,json=vbody)
            with patch.dict(os.environ,{'MOIT_STORE_VALUATION_PILOT':'1'}):
                snap=self.post(vp+'/capture',**vbody)
                self.ev.equal('valuation same request replay',self.post(vp+'/capture',**vbody),snap)
                self.call('POST',vp+'/capture',status=409,json=dict(vbody,evidence_ref='different'))
            self.ev.amount('valuation company exact ledger',snap['company_value'],self.expected[inv])
            self.ev.equal('valuation not independent costing',snap['independent_store_cost'],False)
            saved=self.get(vp+'/history',store_id=self.s1,date_from=self.today,date_to=self.today)
            self.ev.equal('valuation observed snapshot',saved['items'][0]['snapshot_id'],snap['snapshot_id'])
            self.ev.amount('valuation exact store allocation',self.query('SELECT AllocatedValue FROM dbo.InventoryValuationStores WHERE SnapshotId=? AND StoreId=? AND ItemId=?',snap['snapshot_id'],self.s1,bulk_item)[0][0],70)
            self.ev.amount('valuation second store allocation',self.query('SELECT AllocatedValue FROM dbo.InventoryValuationStores WHERE SnapshotId=? AND StoreId=? AND ItemId=?',snap['snapshot_id'],self.s2,bulk_item)[0][0],20)
            self.check('valuation capture independent ledger unchanged')
            # All preceding lab events were posted on today's date.
            turnover=self.get(path,date_from=self.today,date_to=self.today)
            self.ev.equal('GL turnover no fabricated opening',turnover['opening_inventory_base'],None)
            self.ev.equal('GL turnover no fabricated ratio',turnover['turnover_times'],None)
            self.ev.amount('GL turnover closing exact independent ledger',turnover['closing_inventory_base'],self.expected[inv])
            self.ev.amount('GL turnover net cost exact independent ledger',turnover['period_cogs_base'],self.expected[cogs])
            self.call('GET',path,status=400,params=dict(date_from=self.today,date_to=(date.today()+timedelta(days=1)).isoformat()))
            if date.today().month!=1 or date.today().day!=1:
                yesterday=(date.today()-timedelta(days=1)).isoformat()
                historical=master.create_item('UAT turnover dated history',cat,self.unit,1)['item_id']
                historical_invoice=self.invoice('purchasing',self.invoice_body('purchasing',historical,5,20,'CREDIT',invoice_date=yesterday,due_date=self.today),
                    'historical turnover opening purchase',[(inv,100),(ap,-100)],100)
                data=self.get(path,date_from=self.today,date_to=self.today)
                self.ev.amount('GL turnover historical opening',data['opening_inventory_base'],100)
                self.ev.amount('GL turnover historical closing',data['closing_inventory_base'],self.expected[inv])
                self.ev.amount('GL turnover period net cost',data['period_cogs_base'],self.expected[cogs])
                with patch.dict(os.environ,{'MOIT_STORE_VALUATION_PILOT':'1'}):
                    newer=self.post(vp+'/capture',request_id=str(uuid4()),evidence_ref='UAT after later purchase')
                self.ev.amount('valuation new evidence independent company value',newer['company_value'],self.expected[inv])
                old=self.get(vp+'/history',store_id=self.s1,date_from=self.today,date_to=self.today)['items']
                self.ev.equal('valuation old snapshot unchanged',old[1],saved['items'][0])
                with localcontext() as ctx:
                    ctx.prec=48
                    avg=(D(100)+dec(self.expected[inv]))/D(2)
                    ratio=(dec(self.expected[cogs])/avg).quantize(D('0.000001'))
                self.ev.amount('GL turnover average independent',data['average_inventory_base'],avg)
                self.ev.amount('GL turnover ratio independent',data['turnover_times'],ratio)
                self.post(f"/api/purchasing/invoices/{historical_invoice['invoice_id']}/cancel",cancel_date=self.today,reason='UAT historical turnover reversal')
                self.check('historical opening purchase reversed',[(inv,-100),(ap,100)])
                after=self.get(path,date_from=self.today,date_to=self.today)
                self.ev.amount('GL turnover preserves opening after later reversal',after['opening_inventory_base'],100)
                self.ev.amount('GL turnover closing after later reversal',after['closing_inventory_base'],self.expected[inv])
            # A second real observed valuation is required even on January 1.
            # Keep the ordinary business fixture balanced after the restore.
            restore_item=master.create_item('UAT SQL040 populated restore',cat,self.unit,1)['item_id']
            restore_body=self.invoice_body('purchasing',restore_item,5,20,'CREDIT')
            restore_invoice=self.invoice('purchasing',restore_body,'valuation restore purchase',[(inv,100),(ap,-100)],100)
            restore_vbody=dict(request_id=str(uuid4()),evidence_ref='UAT populated restore baseline')
            with patch.dict(os.environ,{'MOIT_STORE_VALUATION_PILOT':'1'}):
                restore_snap=self.post(vp+'/capture',**restore_vbody)
            self.verify_populated_valuation_restore(password,restore_body,restore_invoice,restore_vbody,restore_snap,inv)
            self.post(f"/api/purchasing/invoices/{restore_invoice['invoice_id']}/cancel",
                      cancel_date=self.today,reason='UAT restore fixture reversal')
            self.check('valuation restore fixture reversed',[(inv,-100),(ap,100)])
        pnl=self.reports('pre-close')
        prev=self.get('/api/closing/year-end/preview',fiscal_year_id=self.fy);self.ev.amount('closing preview',prev['net_income_base'],pnl)
        close_entries=[(aid,-amt) for aid,amt in self.expected.items() if amt and self.roots[aid] in ('REVENUE','EXPENSE')]+[(a['3103'],-pnl)]
        self.post('/api/closing/year-end/execute',fiscal_year_id=self.fy,notes='UAT year close');self.check('year closing',close_entries);self.ev.amount('post-close income',self.reports('closed'),ZERO)
        self.call('POST','/api/gl/journals',status=400,json=self.journal_body('blocked closed posting',[(cash,1),(cap,-1)]));self.check('closed period rejection')
        self.call('POST','/api/closing/year-end/execute',status=400,json={'fiscal_year_id':self.fy});self.check('duplicate closing rejected')
        if self.sql:
            for table in ('PurchaseInvoices','SalesInvoices','SalesReturns','PurchaseReturns'):
                rows=self.query(f'SELECT I.JournalId,I.StockTransId FROM dbo.{table} I LEFT JOIN dbo.JournalHeaders J ON J.JournalId=I.JournalId LEFT JOIN dbo.Transactions T ON T.TransId=I.StockTransId WHERE J.JournalId IS NULL OR T.TransId IS NULL')
                self.ev.equal(table+' orphan journal/movement',len(rows),0)
                dup=self.query(f'SELECT JournalId FROM dbo.{table} GROUP BY JournalId HAVING COUNT(*)>1')
                self.ev.equal(table+' duplicate journal links',len(dup),0)
                dup=self.query(f'SELECT StockTransId FROM dbo.{table} GROUP BY StockTransId HAVING COUNT(*)>1')
                self.ev.equal(table+' duplicate stock movement links',len(dup),0)
            for item,expected_qty in ((self.i1,154),(self.i2,5)):
                rows=self.query('''SELECT COALESCE(SUM(CASE WHEN T.TransType='IN' THEN L.BaseQuantity WHEN T.TransType='OUT' THEN -L.BaseQuantity ELSE 0 END),0) FROM dbo.TransactionLines L JOIN dbo.Transactions T ON T.TransId=L.TransId WHERE L.ItemId=? AND T.IsCancelled=0''',item)
                self.ev.amount('independent movement total',rows[0][0],expected_qty)
            # Independent exact reconstruction of every store/item movement balance.
            # The laboratory is newly installed; no opening stock is imported.
            differences=self.query("""
                WITH movement AS (
                    SELECT T.ToStoreId AS StoreId,L.ItemId,L.BaseQuantity AS Qty
                    FROM dbo.Transactions T JOIN dbo.TransactionLines L ON L.TransId=T.TransId
                    WHERE T.IsCancelled=0 AND T.TransType IN (N'IN',N'TRANSFER')
                    UNION ALL
                    SELECT T.FromStoreId,L.ItemId,-L.BaseQuantity
                    FROM dbo.Transactions T JOIN dbo.TransactionLines L ON L.TransId=T.TransId
                    WHERE T.IsCancelled=0 AND T.TransType IN (N'OUT',N'TRANSFER')
                ), expected AS (
                    SELECT StoreId,ItemId,SUM(Qty) AS Qty FROM movement GROUP BY StoreId,ItemId
                )
                SELECT COALESCE(E.StoreId,B.StoreId),COALESCE(E.ItemId,B.ItemId),E.Qty,B.Quantity
                FROM expected E FULL OUTER JOIN dbo.StockBalances B ON E.StoreId=B.StoreId AND E.ItemId=B.ItemId
                WHERE COALESCE(E.Qty,0)<>COALESCE(B.Quantity,0)
            """)
            self.ev.equal('independent all store/item stock movements versus balances',differences,[])
            from app.reconciliation import audit_cursor, REVIEW
            # Run the actual audit predicate against isolated, typed SQL fixtures.
            # One over-return of 0.0001, one exact settlement, one positive balance.
            for prefix,note in (('Sales','CREDIT_NOTE'),('Purchase','DEBIT_NOTE')):
                fixture = """
                    WITH TestInvoices AS (
                        SELECT InvoiceId,CAST(NetTotalBase AS DECIMAL(18,4)) NetTotalBase,
                               CAST(PaidAmountBase AS DECIMAL(18,4)) PaidAmountBase,
                               N'POSTED' Status,N'CREDIT' PaymentType
                        FROM (VALUES (1,1.0000,0.0000),(2,1.0000,0.0000),(3,1.0001,0.0000))
                             V(InvoiceId,NetTotalBase,PaidAmountBase)
                    ), TestReturns AS (
                        SELECT OriginalInvoiceId,CAST(NetTotalBase AS DECIMAL(18,4)) NetTotalBase,
                               N'POSTED' Status,N'""" + note + """' RefundType
                        FROM (VALUES (1,1.0001),(2,1.0000),(3,1.0000))
                             V(OriginalInvoiceId,NetTotalBase)
                    )
                """
                query=REVIEW[prefix.lower()+'_negative_open_balance'].replace(
                    'dbo.'+prefix+'Invoices','TestInvoices').replace('dbo.'+prefix+'Returns','TestReturns')
                self.ev.equal(prefix+' reconciliation detects 0.0001 over-return',
                              self.query(fixture+query)[0][0],1)
            # Exercise actual production audit SQL with typed, isolated CTEs.
            # A balanced header alone must not conceal a 0.0001 mismatch.
            from app.reconciliation import CHECKS
            fixture = """
                WITH TestRuns AS (
                    SELECT RunId, 1 AssetId, JournalId, CAST('2026-01-31' AS DATE) RunDate,
                           CAST(900.0000 AS DECIMAL(18,4)) DeprAmountBase
                    FROM (VALUES (1,1),(2,2),(3,3),(4,4)) V(RunId,JournalId)
                ), TestAssets AS (
                    SELECT 1 AssetId, 1 BranchId, 20 DeprExpenseAccountId, 21 AccumDeprAccountId
                ), TestHeaders AS (
                    SELECT JournalId, BranchId, CAST('2026-01-31' AS DATE) JournalDate,
                           N'POSTED' Status,N'ASSET_DEPR' SourceModule,
                           CAST(900.0000 AS DECIMAL(18,4)) TotalDebitBase
                    FROM (VALUES (1,1),(2,1),(3,2)) V(JournalId,BranchId)
                ), TestLines AS (
                    SELECT JournalId,AccountId,CAST(DebitBase AS DECIMAL(18,4)) DebitBase,
                           CAST(CreditBase AS DECIMAL(18,4)) CreditBase
                    FROM (VALUES (1,20,900.0000,0),(1,21,0,900.0000),
                                 (2,20,899.9999,0),(2,21,0,899.9999),
                                 (3,20,900.0000,0),(3,21,0,900.0000))
                         V(JournalId,AccountId,DebitBase,CreditBase)
                )
            """
            query=CHECKS['asset_depreciation_posted_amount']
            for source,target in (('FixedAssetDepreciationRuns','TestRuns'),('FixedAssets','TestAssets'),
                                  ('JournalHeaders','TestHeaders'),('JournalLines','TestLines')):
                query=query.replace('dbo.'+source,target)
            self.ev.equal('asset depreciation reconciliation wrong amount/branch/missing journal',
                          self.query(fixture+query)[0][0],3)
            fixture = """
                WITH TestAssets AS (
                    SELECT AssetId,CAST(AccumulatedDeprBase AS DECIMAL(18,4)) AccumulatedDeprBase
                    FROM (VALUES (1,10000000000000.0001),(2,0.0000),(3,0.0001))
                         V(AssetId,AccumulatedDeprBase)
                ), TestRuns AS (
                    SELECT 1 AssetId,CAST(10000000000000.0000 AS DECIMAL(18,4)) DeprAmountBase
                )
            """
            query=REVIEW['asset_depreciation_history_residual'].replace(
                'dbo.FixedAssetDepreciationRuns','TestRuns').replace('dbo.FixedAssets','TestAssets')
            self.ev.equal('asset historical residual preserves 0.0001 and missing history',
                          self.query(fixture+query)[0][0],2)
            for prefix,source,side in (('Sales','SALES_INV','Debit'),('Purchase','PURCHASE_INV','Credit')):
                # Correct, wrong amount, wrong currency and missing journal.
                debit = "Amount" if side == "Debit" else "0"
                credit = "Amount" if side == "Credit" else "0"
                fixture = f"""
                    WITH TestInvoices AS (
                        SELECT JournalId,1 BranchId,CAST('2026-01-31' AS DATE) InvoiceDate,
                               1 CurrencyId,CAST(1 AS DECIMAL(18,6)) ExchangeRate,
                               CAST(100.0000 AS DECIMAL(18,4)) NetTotalForeign,
                               CAST(100.0000 AS DECIMAL(18,4)) NetTotalBase,
                               N'POSTED' Status,N'CREDIT' PaymentType
                        FROM (VALUES (1),(2),(3),(4)) V(JournalId)
                    ), TestHeaders AS (
                        SELECT JournalId,1 BranchId,CAST('2026-01-31' AS DATE) JournalDate,
                               N'POSTED' Status,N'{source}' SourceModule
                        FROM (VALUES (1),(2),(3)) V(JournalId)
                    ), TestLines AS (
                        SELECT JournalId,CurrencyId,CAST(1 AS DECIMAL(18,6)) ExchangeRate,
                               CAST({debit} AS DECIMAL(18,4)) DebitForeign,
                               CAST({credit} AS DECIMAL(18,4)) CreditForeign,
                               CAST({debit} AS DECIMAL(18,4)) DebitBase,
                               CAST({credit} AS DECIMAL(18,4)) CreditBase
                        FROM (VALUES (1,1,100.0000),(2,1,99.9999),(3,2,100.0000))
                             V(JournalId,CurrencyId,Amount)
                    )
                """
                query=CHECKS[prefix.lower()+'_credit_journal_document']
                for original,replacement in ((prefix+'Invoices','TestInvoices'),
                                              ('JournalHeaders','TestHeaders'),('JournalLines','TestLines')):
                    query=query.replace('dbo.'+original,replacement)
                self.ev.equal(prefix+' credit journal rejects amount/currency/missing link',
                              self.query(fixture+query)[0][0],3)
            # Independent typed account/branch fixture: exact large amount plus
            # 0.0001 residual; disposed register row contributes nothing.
            fixture = """
                WITH TestAssets AS (
                    SELECT AssetAccountId,AccumDeprAccountId,BranchId,Status,
                           CAST(Cost AS DECIMAL(18,4)) AcquisitionCostBase,
                           CAST(0 AS DECIMAL(18,4)) AccumulatedDeprBase
                    FROM (VALUES (1,2,1,N'ACTIVE',10000000000000.0001),
                                 (1,2,2,N'DISPOSED',100.0000))
                         V(AssetAccountId,AccumDeprAccountId,BranchId,Status,Cost)
                ), TestSettings AS (
                    SELECT 1 AccountId,N'FIXED_ASSETS_COST' SettingKey
                ), TestLines AS (
                    SELECT 1 JournalId,1 AccountId,
                           CAST(10000000000000.0000 AS DECIMAL(18,4)) DebitBase,
                           CAST(0 AS DECIMAL(18,4)) CreditBase
                ), TestHeaders AS (
                    SELECT 1 JournalId,1 BranchId,N'POSTED' Status
                ),
            """
            query=REVIEW['asset_current_control_balance_residual'].replace('WITH Accounts AS','Accounts AS',1)
            for original,replacement in (('FixedAssets','TestAssets'),('AccountingSettings','TestSettings'),
                                         ('JournalHeaders','TestHeaders'),('JournalLines','TestLines')):
                query=query.replace('dbo.'+original,replacement)
            self.ev.equal('asset GL residual retains 0.0001 and excludes disposed asset',
                          self.query(fixture+query)[0][0],1)
            # Exact reversal multiset: one correct pair and one balanced but
            # altered amount by 0.0001, which header balance alone cannot detect.
            fixture = """
                WITH TestHeaders AS (
                    SELECT JournalId,ReversedByJournalId,Status
                    FROM (VALUES (1,2,N'REVERSED'),(2,NULL,N'POSTED'),
                                 (3,4,N'REVERSED'),(4,NULL,N'POSTED'))
                         V(JournalId,ReversedByJournalId,Status)
                ), TestLines AS (
                    SELECT JournalId,AccountId,CAST(NULL AS INT) CostCenterId,1 CurrencyId,
                           CAST(1 AS DECIMAL(18,6)) ExchangeRate,
                           CAST(Debit AS DECIMAL(18,4)) DebitForeign,
                           CAST(Credit AS DECIMAL(18,4)) CreditForeign,
                           CAST(Debit AS DECIMAL(18,4)) DebitBase,
                           CAST(Credit AS DECIMAL(18,4)) CreditBase
                    FROM (VALUES (1,10,100.0000,0),(1,11,0,100.0000),
                                 (2,10,0,100.0000),(2,11,100.0000,0),
                                 (3,10,100.0000,0),(3,11,0,100.0000),
                                 (4,10,0,99.9999),(4,11,99.9999,0))
                         V(JournalId,AccountId,Debit,Credit)
                ),
            """
            query=CHECKS["journal_reversal_exact_lines"].replace("WITH Pairs AS","Pairs AS",1)
            query=query.replace("dbo.JournalHeaders","TestHeaders").replace("dbo.JournalLines","TestLines")
            self.ev.equal("reversal multiset detects balanced but incorrect 0.0001",
                          self.query(fixture+query)[0][0],1)
            # Negative typed fixture tests the actual new audit predicate without
            # corrupting the real lab tables, including 0.0001 expected-cash error.
            fixture="""WITH TestShifts AS (
              SELECT N'CLOSED' Status,1 OwnerId,1 ClosedBy,
                CAST(10000000000000.0000 AS DECIMAL(18,4)) OpeningCount,
                CAST(10000000000000.0000 AS DECIMAL(18,4)) OpeningGL,
                CAST(10000000000000.0001 AS DECIMAL(18,4)) ClosingGL,
                CAST(V.Expected AS DECIMAL(18,4)) ExpectedCash,
                CAST(V.Expected AS DECIMAL(18,4)) CountedCash,
                CAST(0 AS DECIMAL(18,4)) Difference
              FROM (VALUES (10000000000000.0001),(10000000000000.0000)) V(Expected)
            ) """
            self.ev.equal('POS close audit exact 0.0001 difference',self.query(
                fixture+CHECKS['pos_closed_shift_arithmetic'].replace('dbo.PosShifts','TestShifts'))[0][0],1)
            with self.store._connect() as connection:
                audit=audit_cursor(connection.cursor())
            self.ev.data['independent_reconciliation']=audit
            self.ev.equal('independent reconciliation no differences',
                          [k for k,v in audit['checks'].items() if v['status']=='DIFFERENCE'],[])
            # Same-run exact equivalence of batch reference lookup to existing path.
            sample_ids=[self.i1,self.i2,bulk_item]
            reference={i:master.list_item_units(i) for i in sample_ids}
            self.ev.equal('bulk item units exact parity',master.list_item_units_bulk(sample_ids),reference)
            self.ev.equal('bulk item units empty',master.list_item_units_bulk([]),{})
            self.ev.equal('negative stock rows',len(self.query('SELECT ItemId FROM dbo.StockBalances WHERE Quantity<0')),0)
            self.ev.amount('inventory GL vs total valued item cost',self.expected[inv],self.query('SELECT SUM(CarryingValueBase) FROM dbo.ItemCosts')[0][0])


def main():
    p=argparse.ArgumentParser();p.add_argument('--server');p.add_argument('--demo-rehearsal',action='store_true');p.add_argument('--evidence',required=True);args=p.parse_args()
    if bool(args.server)==args.demo_rehearsal:p.error('Choose exactly one explicit isolated SQL server or Demo rehearsal')
    ev=Evidence(args.evidence,'demo-rehearsal' if args.demo_rehearsal else 'real-sql')
    try:
        from app.config import AppSettings,SecurityStateStore
        from app.db import DemoDataStore
        from app.db_bootstrap import ensure_database_initialized
        from app.provision_admin import provision
        from app.main import create_app
        from fastapi.testclient import TestClient
        with tempfile.TemporaryDirectory() as td:
            state=SecurityStateStore(Path(td)/'state.json')
            if args.demo_rehearsal:
                app=create_app(AppSettings(mode='demo'),DemoDataStore(),state);password='Admin@2026'
            else:
                import pyodbc
                name='ERP_P23_LAB_'+uuid4().hex[:12];ev.data['database']=name
                cfg=lab_config(args.server,name)
                with closing(pyodbc.connect(replace(cfg.sql,database='master').build_connection_string(),autocommit=True)) as conn:verify_engine(conn)
                ensure_database_initialized(cfg,install=True);password=secrets.token_urlsafe(24);provision(cfg,password)
                app=create_app(settings=cfg,security_state=state)
                ev.equal('real SQL schema ready',app.state.schema_ready,True)
                with app.state.store._connect() as conn:verify_engine(conn,database=True)
            with TestClient(app) as client:BusinessCycle(app,client,ev).run(password)
        ev.data['status']='PASS'
    except Exception as exc:
        ev.data['error']=str(exc);raise
    finally:ev.save()


if __name__=='__main__':main()
