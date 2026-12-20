"""Create an isolated financial posting lab on SQL Server. Retains the lab for review."""
import argparse
import base64
import hashlib
import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from contextlib import closing
from time import perf_counter
from statistics import median
from threading import Barrier
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.config import AppSettings, SqlServerConfig
from app.db_bootstrap import ensure_database_initialized
from acceptance.lab_settings import lab_config, verify_engine
from dataclasses import replace
from app.provision_admin import provision
import secrets


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(server, evidence=None, *, comparison=False):
    name = "ERP_P23_LAB_" + uuid4().hex[:12]
    cfg = lab_config(server,name)
    import pyodbc
    with closing(pyodbc.connect(replace(cfg.sql,database="master").build_connection_string(),autocommit=True)) as probe:
        verify_engine(probe)
    ensure_database_initialized(cfg,install=True)
    password=secrets.token_urlsafe(24)
    provision(cfg,password)
    from app.main import create_app
    from fastapi.testclient import TestClient
    app = create_app(settings=cfg)
    state=app.state
    require(state.schema_ready,"SQL schema check")
    with state.store._connect() as db:
        verify_engine(db,database=True)
    today = date.today().isoformat()
    with TestClient(app) as client:
        health=client.get("/api/health")
        require(health.status_code==200 and health.json()["database"]["mode"]=="sqlserver" and health.json()["database"]["ok"],"live SQL HTTP health")
        require(client.post("/api/auth/login",json={"username":"admin","password":password}).status_code==200,"live SQL HTTP login")
        require(client.get("/api/auth/me").status_code==200,"live SQL HTTP session")
        years = client.get('/api/accounting/fiscal-years')
        require(years.status_code==200, 'list fiscal years')
        if not any(y['start_date'] <= today <= y['end_date'] for y in years.json()['items']):
            year = date.today().year
            response = client.post('/api/accounting/fiscal-years', json={
                'year_code': str(year), 'year_name': f'Synthetic SQL laboratory {year}',
                'start_date': f'{year}-01-01', 'end_date': f'{year}-12-31'})
            require(response.status_code==200, 'create fiscal year fixture: '+response.text)
            require(len(response.json()['item']['periods'])==12, '12 fiscal periods created')
        fy, period = state.gl_svc._resolve_open_period(today)
        require(fy>0 and period>0, 'active fiscal period fixture')
        print('PASS live SQL HTTP login and fiscal period fixture', flush=True)
    svc = state.purchasing_svc
    store = state.master_svc
    sid = store.create_store("مختبر مالي",None,1)["store_id"]
    category = store.create_category("مختبر مالي",None,1)["category_id"]
    uid = store.create_unit("وحدة مختبر",1)["unit_id"]
    iid = store.create_item("صنف مختبر",category,uid,1)["item_id"]
    supplier = svc.create_supplier(dict(supplier_name="مورد مختبر"),1)["supplier_id"]
    purchase = dict(request_id=str(uuid4()),supplier_id=supplier,store_id=sid,invoice_date=today,
                    payment_type="CREDIT",lines=[dict(item_id=iid,unit_id=uid,quantity=10,unit_price_foreign=120)])
    def counts():
        with state.store._connect() as conn:
            cursor=conn.cursor()
            return [cursor.execute("SELECT COUNT(*) FROM dbo."+t).fetchone()[0] for t in
                    ("PurchaseInvoices","PurchaseInvoiceLines","Transactions","JournalHeaders","JournalLines","ItemCosts","PostingRequests","AuditLog")]
    before = counts()
    for service, method in ((state.gl_svc,"create_journal"),(state.ops_svc,"save_transaction"),(svc,"_update_item_wac")):
        original = getattr(service,method)
        def fail_after(*args,**kwargs):
            original(*args,**kwargs)
            raise RuntimeError("injected")
        with patch.object(service,method,side_effect=fail_after):
            try:
                svc.create_purchase_invoice(purchase,1)
            except RuntimeError as exc:
                if str(exc)!="injected":
                    raise
            else:
                raise RuntimeError("fault did not fire")
        require(counts()==before,"partial SQL writes after "+method)
    with ThreadPoolExecutor(max_workers=20) as pool:
        ids = list(pool.map(lambda _:svc.create_purchase_invoice(purchase,1)["invoice_id"],range(20)))
    after = counts()
    require(len(set(ids))==1 and [after[i]-before[i] for i in (0,1,2,3,5,6)]==[1]*6,"duplicate posting")
    from decimal import Decimal
    with state.store._connect() as conn:
        rows=conn.cursor().execute("""
            SELECT i.NetTotalBase,h.TotalDebitBase,h.TotalCreditBase,
                   SUM(l.DebitBase),SUM(l.CreditBase),COUNT(*)
            FROM dbo.PurchaseInvoices i JOIN dbo.JournalHeaders h ON h.JournalId=i.JournalId
            JOIN dbo.JournalLines l ON l.JournalId=h.JournalId
            WHERE i.InvoiceId=? AND h.Status=N'POSTED'
            GROUP BY i.NetTotalBase,h.TotalDebitBase,h.TotalCreditBase
        """,(ids[0],)).fetchall()
        require(len(rows)==1 and list(rows[0])[:5]==[Decimal("1200.0000")]*5 and rows[0][5]==2,"independent credit purchase ledger")
    print("PASS SQL oracle: 10 x 120 = 1200; header, debit, credit and two lines",flush=True)
    second=dict(purchase,request_id=str(uuid4()),lines=[dict(purchase["lines"][0],unit_price_foreign=180)])
    inv=svc.create_purchase_invoice(second,1)
    svc.cancel_purchase_invoice(inv["invoice_id"],today,"اختبار الإلغاء",1)
    c=svc.get_item_cost(iid)
    require((c["carrying_value_base"],c["avg_cost_base"],c["total_qty_on_hand"])==(1200,120,10),"WAC")
    rep=state.fin_svc.get_aging_report("SUPPLIERS",today)
    require(next(r["total"] for r in rep["rows"] if r["party_id"]==supplier)==1200,"AP aging")
    with state.store._connect() as conn:
        cur=conn.cursor()
        cur.execute("SELECT COUNT(*) FROM dbo.JournalLines GROUP BY JournalId HAVING SUM(DebitBase)<>SUM(CreditBase);")
        require(not cur.fetchall(),"independent journal line balance")
    print("PASS rollback, 20 replays, WAC, aging and independent journal balance on",name,flush=True)

    # Distinct authenticated sessions (same lab administrator; no claim of distinct roles).
    # Sequential login isolates financial concurrency from authentication rate limits.
    clients=[]
    try:
        for _ in range(20):
            client=TestClient(app)
            clients.append(client)
            require(client.post('/api/auth/login',json={'username':'admin','password':password}).status_code==200,'independent session login')
        require(len({c.cookies.get(cfg.cookie_name) for c in clients})==20,'20 distinct authenticated sessions')
        before_distinct=counts()
        barrier=Barrier(20,timeout=30)
        def post_distinct(client):
            payload=dict(purchase,request_id=str(uuid4()),lines=[dict(purchase['lines'][0],quantity=1)])
            barrier.wait()
            start=perf_counter()
            response=client.post('/api/purchasing/invoices',json=payload)
            elapsed=perf_counter()-start
            require(response.status_code==200,'concurrent posting: '+response.text)
            return response.json()['invoice']['invoice_id'],elapsed
        start=perf_counter()
        with ThreadPoolExecutor(max_workers=20) as pool:
            posted=list(pool.map(post_distinct,clients))
        wall=perf_counter()-start
        require(len({x[0] for x in posted})==20,'20 distinct posted invoices')
        after_distinct=counts()
        require([after_distinct[i]-before_distinct[i] for i in (0,1,2,3,6)]==[20]*5,'one document, movement, journal and request per independent session')
        c=svc.get_item_cost(iid)
        require((c['carrying_value_base'],c['avg_cost_base'],c['total_qty_on_hand'])==(3600,120,30),'independent expected quantity/value after concurrent invoices')
        aging=state.fin_svc.get_aging_report('SUPPLIERS',today)
        require(next(r['total'] for r in aging['rows'] if r['party_id']==supplier)==3600,'independent expected AP after concurrent invoices')
        with state.store._connect() as conn:
            require(not conn.cursor().execute('SELECT JournalId FROM dbo.JournalLines GROUP BY JournalId HAVING SUM(DebitBase)<>SUM(CreditBase)').fetchall(),'all SQL journals balanced after concurrent postings')
        times=sorted(x[1] for x in posted)
        print(f'PASS 20 distinct authenticated sessions, 20 invoices, 20 journals; P50={median(times):.3f}s P95={times[18]:.3f}s throughput={20/wall:.3f}/s (single scenario, no baseline)',flush=True)
        # Phase 3 preliminary mixed-role workloads: same isolated financial DB.
        # This intentionally does not claim representative 1k/10k/100k datasets
        # or a production soak. Each writer posts once and all sessions read.
        from decimal import Decimal
        readers=[]
        metrics=[]
        try:
            reader_password=secrets.token_urlsafe(24)
            with TestClient(app) as owner:
                require(owner.post('/api/auth/login',json={'username':'admin','password':password}).status_code==200,'owner login')
                user=owner.post('/api/master/users',json={'username':'mixed_reader','full_name':'Mixed read-only','is_active':True,'password':reader_password})
                require(user.status_code==200,'reader fixture')
                rid=user.json()['item']['user_id']
                perm=owner.put(f'/api/master/users/{rid}/permissions',json={'permissions':[
                    {'screen_name':screen,'can_view':True} for screen in ('Items','PurchaseInvoices','FinancialStatements','Transactions')]})
                require(perm.status_code==200,'reader permissions')
            for _ in range(10):
                rc=TestClient(app)
                readers.append(rc)
                require(rc.post('/api/auth/login',json={'username':'mixed_reader','password':reader_password}).status_code==200,'read-only login')
            require(len({c.cookies.get(cfg.cookie_name) for c in readers})==10,'10 distinct reader sessions')
            rejected=readers[0].post('/api/purchasing/invoices',json=dict(purchase,request_id=str(uuid4())))
            require(rejected.status_code==403,'mixed reader write denied')
            # Separate the first binding / cold plan from steady-state samples.
            for path in ("/api/master/items?page=1&page_size=25","/api/purchasing/invoices"):
                require(clients[0].get(path).status_code==200,"warm GET "+path)
            total_writes=0
            for workers in (1,5,10,20):
                before_wave=counts()
                sync=Barrier(workers,timeout=30)
                # A single observation is not a tail measurement. Preserve the
                # whole mixed sequence, including the first wave, on both builds.
                waves = {1:60, 5:16, 10:9, 20:5}[workers] if comparison else 1
                expected_writes=((workers+1)//2)*waves
                def workload(i):
                    writer=i%2==0
                    c=clients[i] if writer else readers[i//2]
                    samples=[]
                    sync.wait()
                    def call(label,method,path,**kwargs):
                        started=perf_counter()
                        response=c.request(method,path,**kwargs)
                        elapsed=perf_counter()-started
                        require(response.status_code==200,f'{label}: HTTP {response.status_code} {response.text[:250]}')
                        samples.append((label,elapsed))
                        return response.json()
                    # Read/write operations deliberately interleave across sessions.
                    call('items','GET','/api/master/items',params={'page':1,'page_size':25})
                    invoice_id=None
                    if writer:
                        payload=dict(purchase,request_id=str(uuid4()),lines=[dict(purchase['lines'][0],quantity=1)])
                        invoice_id=call('posting','POST','/api/purchasing/invoices',json=payload)['invoice']['invoice_id']
                    call('invoice_list','GET','/api/purchasing/invoices',params={'page':1,'page_size':25})
                    call('trial_balance','GET','/api/fin-reports/trial-balance',params={'date_from':today,'date_to':today})
                    return invoice_id,samples
                started=perf_counter()
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    results=[]
                    for _ in range(waves):
                        results.extend(pool.map(workload,range(workers)))
                elapsed=perf_counter()-started
                ids=[inv for inv,_ in results if inv is not None]
                require(len(ids)==len(set(ids))==expected_writes,'mixed unique invoices')
                after_wave=counts()
                require([after_wave[i]-before_wave[i] for i in (0,1,2,3,6)]==[expected_writes]*5,'mixed independent document, movement, journal and replay ledger')
                total_writes+=expected_writes
                item=svc.get_item_cost(iid)
                expected_qty=30+total_writes
                require((item['total_qty_on_hand'],item['carrying_value_base'],item['avg_cost_base'])==(expected_qty,expected_qty*120,120),'mixed WAC exact')
                with state.store._connect() as conn:
                    cur=conn.cursor()
                    require(not cur.execute('SELECT JournalId FROM dbo.JournalLines GROUP BY JournalId HAVING SUM(DebitBase)<>SUM(CreditBase)').fetchall(),'mixed journals balanced')
                aging=state.fin_svc.get_aging_report('SUPPLIERS',today)
                require(next(r['total'] for r in aging['rows'] if r['party_id']==supplier)==expected_qty*120,'mixed AP exact')
                grouped={}
                for _,samples in results:
                    for label,latency in samples:
                        grouped.setdefault(label,[]).append(latency)
                op_metrics={}
                for label,values in grouped.items():
                    v=sorted(values)
                    op_metrics[label]={'samples':len(v),
                        'wave_order_ms':[1000*t for t in values],'latency_ms':[1000*t for t in v],'p50_ms':round(1000*median(v),3),
                        'p95_ms':round(1000*v[math.ceil(len(v)*.95)-1],3),'max_ms':round(1000*v[-1],3)}
                count=sum(len(v) for v in grouped.values())
                row={'sessions':workers,'writers':(workers+1)//2,'readers':workers//2,'waves':waves,
                     'requests':count,'wall_seconds':round(elapsed,3),'throughput_rps':round(count/elapsed,3),
                     'operations':op_metrics,'invoice_count':after_wave[0],'status':'PASS'}
                metrics.append(row)
                print('PASS mixed workload',json.dumps(row,ensure_ascii=False),flush=True)
            if evidence:
                Path(evidence).write_text(json.dumps({'scope':'small synthetic populated SQL lab; not production scale or soak',
                    'engine_kind':__import__('os').environ.get('MOIT_SQL_LAB_KIND'),'mixed_workloads':metrics,
                    'post20':{'latency_ms':[v*1000 for v in times], 'p95_ms':times[18]*1000, 'rps':20/wall, 'session_count':20},
                    'database':name},indent=2),encoding='utf-8')
            if comparison:
                # Use the same existing token. A removed permission must take
                # effect on the next request, including on a warmed list route.
                path='/api/master/items?page=1&page_size=25'
                require(readers[0].get(path).status_code==200,'items before revoke')
                with state.store._connect() as conn:
                    cur=conn.cursor()
                    cur.execute("UPDATE dbo.UserPermissions SET CanView=0 WHERE UserId=? AND ScreenName=N'Items'", (rid,))
                    conn.commit()
                require(readers[0].get(path).status_code==403,'live SQL grant revocation')
                with state.store._connect() as conn:
                    cur=conn.cursor()
                    cur.execute("UPDATE dbo.Users SET IsActive=0 WHERE UserId=?", (rid,))
                    conn.commit()
                require(readers[0].get(path).status_code==401,'live SQL user deactivation')
                print('PASS existing reader token: HTTP 200, 403 after revoke, 401 after deactivate',flush=True)
        finally:
            for rc in readers: rc.close()
    finally:
        for client in clients:
            client.close()

    if comparison:
        # Run last in each isolated comparison DB. Do not perturb the mixed
        # fixture or the regular backup/restore assertions.
        items=[store.create_item(f"مادة اختبار {i}",category,uid,1)["item_id"] for i in range(100)]
        sizes=(list(range(1,11))+list(range(10,0,-1)))*4+[100]*8
        timings=[]
        with TestClient(app) as c:
            require(c.post('/api/auth/login',json={'username':'admin','password':password}).status_code==200,'size fixture login')
            for size in sizes:
                body=dict(purchase,request_id=str(uuid4()),lines=[
                    dict(item_id=key,unit_id=uid,quantity=1,unit_price_foreign=120) for key in items[:size]])
                start=perf_counter()
                res=c.post('/api/purchasing/invoices',json=body)
                duration=1000*(perf_counter()-start)
                require(res.status_code==200,'posting by size '+str(size)+' '+res.text[:160])
                posted=res.json()['invoice']
                require(len(posted['lines'])==size and posted['net_total_base']==120*size,'size fixture line and amount parity')
                timings.append(dict(lines=size,ms=duration))
            # Diagnostics after all timed samples: separate ODBC checkouts from
            # statement counts. No SQL text, parameters or tokens in the log.
            from app.db import _AutoCloseConn
            original_connect,original_cursor=pyodbc.connect,_AutoCloseConn.cursor
            profiles={}
            def measured_connect(*args,**kwargs):
                stats["connect"]+=1
                start=perf_counter()
                conn=original_connect(*args,**kwargs)
                stats["connect_ms"]+=1000*(perf_counter()-start)
                return conn
            class MeasuredCursor:
                def __init__(self,conn):
                    self.inner=original_cursor(conn)
                def __getattr__(self,key):
                    return getattr(self.inner,key)
                def __iter__(self):
                    return iter(self.inner)
                def fetchone(self):
                    return self._read(self.inner.fetchone)
                def fetchall(self):
                    return self._read(self.inner.fetchall)
                def _read(self,method):
                    start=perf_counter()
                    rows=method()
                    stats["fetch_ms"]+=1000*(perf_counter()-start)
                    return rows
                def execute(self,*args,**kwargs):
                    stats["execute"]+=1
                    start=perf_counter()
                    self.inner.execute(*args,**kwargs)
                    stats["execute_ms"]+=1000*(perf_counter()-start)
                    return self
            with patch.object(pyodbc,'connect',measured_connect), patch.object(_AutoCloseConn,'cursor',lambda conn:MeasuredCursor(conn)):
                for size in (0,1,5,10,100):
                    stats=dict(connect=0,execute=0,connect_ms=0.,execute_ms=0.,fetch_ms=0.)
                    if size:
                        body=dict(purchase,request_id=str(uuid4()),lines=[
                            dict(item_id=key,unit_id=uid,quantity=1,unit_price_foreign=120) for key in items[:size]])
                        res=c.post('/api/purchasing/invoices',json=body)
                    else:
                        res=c.get('/api/master/items?page=1&page_size=25')
                    require(res.status_code==200 and stats['execute']>0,'ODBC profile '+str(size)+' '+res.text[:180])
                    if size:
                        require(res.json()['invoice']['net_total_base']==120*size,'profile totals')
                    profiles['posting'+str(size) if size else 'items']=stats
        with state.store._connect() as conn:
            require(not conn.cursor().execute('SELECT JournalId FROM dbo.JournalLines GROUP BY JournalId HAVING SUM(DebitBase)<>SUM(CreditBase)').fetchall(),'size journal balance')
        if evidence:
            saved=json.loads(Path(evidence).read_text(encoding='utf-8'))
            saved["invoice_sizes"]=timings
            saved["odbc_diagnostics"]=profiles
            # Candidate-only correctness check after timing. The pinned reference
            # uses this runner too, but has no bounded line writer.
            if hasattr(svc, "_insert_purchase_lines"):
                from app.posting_transaction import BorrowedConnection
                from acceptance.sql_business_lab import BusinessCycle
                from types import SimpleNamespace
                def digest():
                    return BusinessCycle.business_digest(SimpleNamespace(store=state.store))
                checks = []
                before_batch = digest()
                original = BorrowedConnection.cursor
                class BatchInterrupted(Exception):
                    pass
                class BatchCursor:
                    def __init__(self, cursor):
                        self.cursor = cursor
                    def __getattr__(self, name):
                        return getattr(self.cursor, name)
                    def execute(self, sql, *args, **kwargs):
                        result = self.cursor.execute(sql, *args, **kwargs)
                        if "INSERT INTO dbo.PurchaseInvoiceLines" in sql:
                            sizes_seen.append(sql.count("?") // 21)
                            if len(sizes_seen) == stop:
                                self.cursor.close()
                                raise BatchInterrupted()
                        return self if result is self.cursor else result
                sample = dict(purchase, request_id=str(uuid4()), lines=[
                    dict(item_id=key, unit_id=uid, quantity=i+1, unit_price_foreign=101+i)
                    for i,key in enumerate(items[:41])])
                for stop in (2, 3):
                    sizes_seen = []
                    try:
                        with patch.object(BorrowedConnection, 'cursor',
                                          lambda db: BatchCursor(original(db))):
                            svc.create_purchase_invoice(sample, 1)
                    except BatchInterrupted:
                        pass
                    else:
                        raise AssertionError("missing purchase batch interruption")
                    require(sizes_seen == [20, 20, 1][:stop], "line grouping")
                    require(before_batch == digest(), "partial batch committed")
                    checks.append(dict(after=stop, rows=sizes_seen, tables=len(before_batch), unchanged=True))
                replay = svc.create_purchase_invoice(sample, 1)
                actual = sorted(replay['lines'], key=lambda row: row['line_no'])
                require(len(actual)==41 and all(
                    row['item_id']==items[i] and row['unit_id']==uid and row['quantity']==i+1
                    and row['unit_price_foreign']==101+i and row['line_total_foreign']==(101+i)*(i+1)
                    for i,row in enumerate(actual)), "purchase batch line readback")
                require(replay['net_total_base']==sum((101+i)*(i+1) for i in range(41)), "batch total")
                saved["purchase_batch_recovery"] = dict(checks=checks, rows_verified=len(actual), status="PASS")

            Path(evidence).write_text(json.dumps(saved,indent=2),encoding='utf-8')
        return

    # Compare every output field against the historical grouping on the same
    # immutable fixture, including inactive and zero-balance accounts.
    from datetime import timedelta
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    with state.store._connect() as db:
        actual_branch = db.cursor().execute("SELECT BranchId FROM dbo.PurchaseInvoices WHERE InvoiceId=?",
                                            ids[0]).fetchone()[0]
    fin = state.fin_svc
    for start in (today, tomorrow):
        for branch_filter, centre_filter in ((None,None), (actual_branch,None),
                                             (2147483647,None), (None,2147483647)):
            for hide_zero in (True, False):
                args = (start,start,branch_filter,centre_filter,hide_zero)
                with patch.object(fin, "_trial_data", side_effect=fin._trial_lines):
                    prior_trial = fin.get_trial_balance(*args)
                require(fin.get_trial_balance(*args)==prior_trial, "trial balance aggregation drift "+str(args))
    print("PASS 16 exact trial balance comparisons: opening, movement, branch, cost centre and hide_zero",flush=True)

    # Independent SQL rollback and late-audit tests. Only the generated lab
    # database is reachable, and the normal workload has already finished.
    with state.store._connect() as connection:
        prior = connection.cursor().execute("SELECT COUNT(*) FROM dbo.Suppliers").fetchone()[0]
    with patch.object(state.store, "write_audit_log", side_effect=RuntimeError("audit-injected")):
        try:
            svc.create_supplier(dict(supplier_name="محاولة مرفوضة"),1)
        except RuntimeError as exc:
            require(str(exc)=="audit-injected","unexpected supplier failure")
        else:
            raise AssertionError("missing audit failure")
    with state.store._connect() as connection:
        require(connection.cursor().execute("SELECT COUNT(*) FROM dbo.Suppliers").fetchone()[0]==prior,"supplier rollback")
    with patch.object(store,"list_items",side_effect=AssertionError("catalogue scan")), \
         patch.object(svc,"list_suppliers",side_effect=AssertionError("all supplier balances")):
        detail=svc.get_purchase_invoice(ids[0])
    require(detail['supplier_name']=="مورد مختبر" and detail['lines'][0]['item_name']=="صنف مختبر"
            and detail['lines'][0]['unit_name']=="وحدة مختبر","targeted invoice labels")
    print("PASS SQL atomic party audit and targeted invoice labels",flush=True)

    with patch.object(svc,"list_suppliers",side_effect=AssertionError("supplier scan")):
        listing=svc.list_purchase_invoices(supplier_id=supplier,page_size=3)
        require(len(listing["items"])==3,"purchase page length")
        for row in listing["items"]:
            full=svc.get_purchase_invoice(row["invoice_id"])
            require(all(full[k]==row[k] for k in ("supplier_code","supplier_name","store_name",
                    "currency_code","invoice_no","net_total_base")),"scoped purchase page matches document")
        require(not svc.list_purchase_invoices(allowed_stores=())["items"],"no cross-store listing")
    expected=store.list_items()
    with patch.object(state.store,"write_audit_log",side_effect=RuntimeError("catalogue audit")):
        try:
            store.create_item("محاولة مرفوضة",category,uid,1)
        except RuntimeError as exc:
            require(str(exc)=="catalogue audit","audit error propagated")
        else:
            raise AssertionError("missing catalogue rollback")
    require(expected==store.list_items(),"item + unit rollback")
    options=(store.preview_next_item_code(),store.list_categories(),store.list_units())
    with patch.object(store,"list_items",side_effect=AssertionError("full catalogue")):
        for page in (1,2,10**13):
            data=store.list_items_paged(page=page,page_size=2,with_options=True)
            start=(min(page,max(1,(len(expected)+1)//2))-1)*2
            require(data["items"]==expected[start:start+2] and data["total_count"]==len(expected),
                    "page preserves all item fields and order")
            require((data["next_code"],data["categories"],data["units"])==options,"item option parity")
        require(store.list_items_paged(search="XYZ-missing-99")["total_count"]==0,"empty page")
    for kwargs in [dict(include_inactive=False), dict(category_id=category), dict(search="مختبر"), dict(search="not-there-000")]:
        page_data=store.list_items_paged(with_options=True,**kwargs)
        reference_items=store.list_items(**kwargs)
        require(page_data["items"]==reference_items[:25] and page_data["total_count"]==len(reference_items),"filtered page parity")
        require((page_data["next_code"],page_data["categories"],page_data["units"])==options,"filtered option parity")
    print("PASS bounded page controls, scoping, SQL catalogue audit rollback",flush=True)

    # Phase 3 preliminary populated backup/restore (actual engine, generated lab DB only).
    from app.backup_store import BackupRestoreService
    from decimal import Decimal
    attachment_bytes=b"V191 synthetic attachment: exact bytes after populated restore"
    with TestClient(app) as c:
        require(c.post('/api/auth/login',json={'username':'admin','password':password}).status_code==200,'restore fixture login')
        with state.store._connect() as conn:
            trans_id=int(conn.cursor().execute('SELECT TOP(1) TransId FROM dbo.Transactions ORDER BY TransId').fetchone()[0])
        upload=c.post(f'/api/ops/transactions/{trans_id}/attachments',json={
            'file_name':'v191-restore.txt','content_base64':base64.b64encode(attachment_bytes).decode('ascii')})
        require(upload.status_code==200,'restore attachment fixture')
        attachment_id=upload.json()['attachment']['attachment_id']
        require(c.get(f'/api/ops/attachments/{attachment_id}').content==attachment_bytes,'fixture bytes before backup')
    def snapshot(source=None, extra=()):
        # Compare ordered complete rows of the critical tables for this small fixture.
        # Do not include audit rows: backup/restore intentionally append audit events.
        tables=('ItemPrices','PurchaseInvoices','PurchaseInvoiceLines','Transactions','TransactionLines',
                'JournalHeaders','JournalLines','ItemCosts','StockBalances','PostingRequests','TransactionAttachments',
                'SalesInvoices','SalesInvoiceLines','PosUnitBarcodes','PosDrafts','PosShifts','PosInvoicePayments','PosShiftInvoices')
        result={}
        with (source or state.store)._connect() as db:
            cur=db.cursor()
            for table in tables + extra:
                cur.execute('SELECT * FROM dbo.'+table)
                rows=[repr(tuple(bytes(v) if isinstance(v,bytearray) else v for v in row)) for row in cur.fetchall()]
                result[table]={'row_hashes':sorted(hashlib.sha256(r.encode('utf8')).hexdigest() for r in rows),'rows':len(rows),'sha256':hashlib.sha256('\n'.join(sorted(rows)).encode('utf-8')).hexdigest()}
        return result
    # Compare all 18 table digests plus the audit count after *each* write
    # boundary in the actual posting service. No injected failure can commit.
    from app.posting_transaction import BorrowedConnection, transaction, PostingConflict
    import re
    before_restore=snapshot()
    original_counts=counts()
    try:
        svc.create_purchase_invoice(purchase,rid)
    except PostingConflict:
        pass
    else:
        raise AssertionError("cross-user receipt accepted")
    require(counts()==original_counts and snapshot()==before_restore,"cross-user post mutated data")
    original_cursor=BorrowedConnection.cursor
    class Injected(Exception):
        pass
    class Traced:
        def __init__(self, real):
            self.real=real
        def __getattr__(self,attr):
            return getattr(self.real,attr)
        def execute(self, statement, *args):
            self.real.execute(statement, *args)
            found=re.search(r"(?i)\b(INSERT(?:\s+INTO)?|UPDATE|MERGE|DELETE(?:\s+FROM)?)\s+([.A-Za-z_0-9]+)",statement)
            if found:
                writes.append(found.group(0))
                if len(writes)==point:
                    self.real.close()
                    raise Injected()
            return self
    fault_request=dict(purchase,request_id=str(uuid4()))
    boundaries=[]
    for point in range(0,128):
        writes=[]
        try:
            with transaction(state.store):
                with patch.object(BorrowedConnection,"cursor",lambda unit:Traced(original_cursor(unit))):
                    svc.create_purchase_invoice(fault_request,1)
                    require(point==0,"write boundary not reached")
                    raise Injected()
        except Injected:
            pass
        if point==0:
            boundaries=writes
            require(len(boundaries)>=5,"DML trace incomplete")
        else:
            require(writes==boundaries[:point],"different DML sequence")
        require(counts()==original_counts and snapshot()==before_restore,"partial post at "+str(point))
        if point==len(boundaries):
            break
    require(point==len(boundaries),"fault enumeration incomplete")
    print("PASS actor conflict and rollback after each purchase DML",json.dumps(boundaries),flush=True)
    # Exercise the real service boundary without an enclosing test transaction.
    # A failure AFTER the audit procedure must undo the linked GL account,
    # branch assignments, binary content, and audit row together.
    extra=('Branches','BranchStores','CostCenters','ChartOfAccounts','CashBoxes',
           'BankAccounts','AuditLog','AnnualInventorySessions','AnnualInventoryLines',
           'Currencies','ExchangeRates','FiscalYears','FiscalPeriods','PostingWindowSettings')
    foreign=next(c for c in state.acct_svc.list_currencies() if c["currency_code"]=="USD")
    related_before=snapshot(extra=extra)
    real_audit=state.store.write_audit_log
    recovered={}
    for entity,operation in (
        ('Currencies',lambda:state.acct_svc.save_currency(dict(currency_code='XRB',currency_name='Rollback'),1)),
        ('ExchangeRates',lambda:state.acct_svc.add_exchange_rate(foreign['currency_id'],'2097-01-01',1500,'Rollback',1,force_override=True)),
        ('FiscalYears',lambda:state.acct_svc.create_fiscal_year('RB2097','Rollback','2097-01-01','2097-12-31',1)),
        ('PostingWindowSettings',lambda:state.acct_svc.save_posting_window(17,3,1)),
        ('Branches',lambda:state.acct_svc.save_branch(dict(branch_name='Rollback branch',branch_code='RB11',store_ids=[sid]),1)),
        ('CostCenters',lambda:state.acct_svc.save_cost_center(dict(center_name='Rollback center',center_code='RB11'),1)),
        ('CashBoxes',lambda:state.treasury_svc.create_cash_box(dict(box_name='Rollback cash',box_code='RB11'),1)),
        ('BankAccounts',lambda:state.treasury_svc.create_bank_account(dict(bank_name='Rollback bank',bank_code='RB11'),1)),
        ('TransactionAttachments',lambda:state.ops_svc.add_attachment(trans_id,'rollback.txt',b'rollback',1)),
    ):
        observed=[]
        def abort_audit(name,*args,**kwargs):
            real_audit(name,*args,**kwargs)
            observed.append(name)
            if name==entity:
                raise Injected()
        with patch.object(state.store,'write_audit_log',side_effect=abort_audit):
            try:
                operation()
            except Injected:
                pass
            else:
                raise AssertionError('audit boundary missed '+entity)
        require(observed[-1]==entity and snapshot(extra=extra)==related_before,'partial related write '+entity)
        recovered[entity]=dict(status='PASS',audited=observed,full_row_tables=len(related_before))
    print('PASS SQL related writes after audit',json.dumps(recovered),flush=True)
    if evidence:
        audit_path=Path(evidence)
        audit_data=json.loads(audit_path.read_text(encoding="utf-8"))
        audit_data["related_rollback"]=recovered
        audit_data["purchase_rollback"]={"boundaries":boundaries,"full_row_tables":len(before_restore),
            "audit_count":original_counts[-1],"precommit":"PASS","different_actor":"PASS"}
        audit_path.write_text(json.dumps(audit_data,indent=2),encoding="utf-8")
    backup_service=BackupRestoreService(cfg,state.store)
    backup_start=perf_counter()
    backup=backup_service.create_backup(1)
    backup_seconds=perf_counter()-backup_start
    target=backup_service.backup_dir/backup['file_name']
    require(backup['verified'] and target.is_file() and target.stat().st_size>0,'populated physical backup')
    from app.backup_store import verify_backup_manifest, backup_digest
    verify_backup_manifest(target,cfg.sql.database)
    require(backup["sha256"]==backup_digest(target),"actual populated backup SHA-256")
    require(backup["restore_tested"] is False,"VERIFYONLY not misrepresented as restore proof")

    # Restore the synthetic backup to a new UUID database without REPLACE.
    # SQL chooses its own default directory, including on Windows.
    from app.db import SqlServerDataStore
    isolated=lab_config(server,"ERP_P23_LAB_"+uuid4().hex[:12])
    with closing(pyodbc.connect(replace(cfg.sql,database="master").build_connection_string(),autocommit=True)) as db:
        cur=db.cursor()
        dest=isolated.sql.database
        require(cur.execute("SELECT DB_ID(?)",(dest,)).fetchone()[0] is None,"new destination required")
        files=cur.execute("RESTORE FILELISTONLY FROM DISK=?",(str(target),)).fetchall()
        while cur.nextset(): pass
        paths=cur.execute("SELECT CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS nvarchar(4000)),CAST(SERVERPROPERTY('InstanceDefaultLogPath') AS nvarchar(4000))").fetchone()
        require(all(paths) and sorted(row[2] for row in files)==["D","L"],"synthetic data and log paths required")
        moves=[]
        for row in files:
            log=row[2]=="L"
            name=str(row[0]).replace("'","''")
            path=str(Path(paths[int(log)])/(dest+(".ldf" if log else ".mdf"))).replace("'","''")
            moves.append("MOVE N'"+name+"' TO N'"+path+"'")
        cur.execute("RESTORE DATABASE ["+dest+"] FROM DISK=? WITH CHECKSUM,RECOVERY,"+",".join(moves),(str(target),))
        while cur.nextset(): pass
    separate=SqlServerDataStore(isolated)
    ensure_database_initialized(isolated)
    require(snapshot(separate)==before_restore,"independent restored row hashes differ")
    with separate._connect() as db:
        cur=db.cursor()
        verify_engine(db,database=True)
        for check in ("DBCC CHECKDB WITH NO_INFOMSGS, ALL_ERRORMSGS, TABLERESULTS", "DBCC CHECKCONSTRAINTS WITH ALL_CONSTRAINTS, ALL_ERRORMSGS"):
            cur.execute(check)
            while True:
                if cur.description:
                    require(not cur.fetchall(), "isolated restore integrity failure: "+check)
                if not cur.nextset(): break
        require(not cur.execute("""SELECT h.JournalId FROM dbo.JournalHeaders h
            LEFT JOIN dbo.JournalLines l ON h.JournalId=l.JournalId
            WHERE h.Status IN (N'POSTED',N'REVERSED')
            GROUP BY h.JournalId,h.TotalDebitBase,h.TotalCreditBase
            HAVING COUNT(l.LineId)<2 OR SUM(l.DebitBase)<>SUM(l.CreditBase)
                OR SUM(l.DebitBase)<>h.TotalDebitBase OR SUM(l.CreditBase)<>h.TotalCreditBase""").fetchall(),"header/line discrepancy")
        for catalog in ("foreign_keys","check_constraints"):
            rejected=cur.execute("SELECT name FROM sys."+catalog+" WHERE is_disabled=1 OR is_not_trusted=1").fetchall()
            print("constraint review",catalog,len(rejected),flush=True)
        print("PASS independent restore: row hashes, attachments, CHECKDB, CHECKCONSTRAINTS and journal cross-check",flush=True)
    from io import BytesIO
    from openpyxl import Workbook
    # Exercise a financial write on the independent restored database only.
    restored=create_app(settings=isolated)
    require(restored.state.schema_ready,"restored SQL application readiness")
    importer=restored.state.import_svc
    book=Workbook()
    book.active.append(["voucher_ref","journal_date","description","account_code","debit","credit"])
    for ref in ("0001","0002"):
        book.active.append([ref,today,"دفعة اختبار","1105","15.0001",0])
        book.active.append([ref,today,"دفعة اختبار","3101",0,"15.0001"])
    stream=BytesIO()
    book.save(stream)
    book.close()
    batch=stream.getvalue()
    original_create=importer.gl.create_journal
    def fail_second(**kwargs):
        result=original_create(**kwargs)
        if "0002" in kwargs["description"]:
            raise RuntimeError("injected second import journal")
        return result
    with patch.object(importer.gl,"create_journal",side_effect=fail_second):
        try:
            importer.commit_import("journals",batch,"skip",1)
        except RuntimeError as exc:
            require(str(exc)=="injected second import journal","unexpected batch failure")
        else:
            raise RuntimeError("batch fault not injected")
    require(snapshot(separate)==before_restore,"SQL batch rollback left partial writes")
    with ThreadPoolExecutor(5) as workers:
        receipts=list(workers.map(lambda _:importer.commit_import("journals",batch,"skip",1),range(5)))
    require(all(r==receipts[0] and r['inserted']==2 for r in receipts),"inconsistent SQL receipts")
    with separate._connect() as db:
        cur=db.cursor()
        imported=cur.execute("SELECT TotalDebitBase,TotalCreditBase FROM dbo.JournalHeaders WHERE SourceModule=N'IMPORT' AND Status=N'POSTED'").fetchall()
        require(len(imported)==2 and all(tuple(r)==(Decimal('15.0001'),)*2 for r in imported),"exact imported amounts and count")
        print("PASS restored SQL: 2nd journal fault, full rollback, 5 identical concurrent imports, exactly 2 balanced journals",flush=True)
        keys=cur.execute("""
            SELECT QUOTENAME(SCHEMA_NAME(t.schema_id))+'.'+QUOTENAME(t.name),
                   i.name, i.filter_definition, QUOTENAME(c.name)
            FROM sys.tables t JOIN sys.indexes i ON i.object_id=t.object_id
            JOIN sys.index_columns k ON k.object_id=i.object_id AND k.index_id=i.index_id
            JOIN sys.columns c ON c.object_id=k.object_id AND c.column_id=k.column_id
            WHERE t.is_ms_shipped=0 AND i.is_unique=1 AND k.key_ordinal>0
            ORDER BY 1,2,k.key_ordinal""").fetchall()
        groups={}
        for tbl,idx,predicate,col in keys:
            groups.setdefault((tbl,idx,predicate),[]).append(col)
        require(groups,"unique key inventory empty")
        # Metadata comes only from the generated fixture. Retain filtered uniqueness.
        for (tbl,idx,predicate),cols in groups.items():
            where=" WHERE "+predicate if predicate else ""
            query="SELECT TOP (1) 1 FROM "+tbl+where+" GROUP BY "+",".join(cols)+" HAVING COUNT_BIG(*)>1"
            require(cur.execute(query).fetchone() is None,"duplicate "+tbl+" "+idx)
        print("PASS duplicate group scan",len(groups),"unique keys",flush=True)
        catalog={}
        for key,sql in {
              "columns":"SELECT SCHEMA_NAME(t.schema_id),t.name,c.name,TYPE_NAME(c.user_type_id),c.max_length,c.precision,c.scale,c.is_nullable,c.is_identity,c.is_computed,d.definition FROM sys.tables t JOIN sys.columns c ON t.object_id=c.object_id LEFT JOIN sys.default_constraints d ON d.object_id=c.default_object_id WHERE t.is_ms_shipped=0 ORDER BY t.name,c.column_id",
              "indexes":"SELECT OBJECT_NAME(i.object_id),i.name,i.is_unique,i.is_primary_key,i.is_disabled,c.name,k.key_ordinal,k.is_included_column FROM sys.indexes i JOIN sys.index_columns k ON k.object_id=i.object_id AND k.index_id=i.index_id JOIN sys.columns c ON c.object_id=k.object_id AND c.column_id=k.column_id JOIN sys.tables t ON t.object_id=i.object_id WHERE t.is_ms_shipped=0 ORDER BY 1,2,7",
              "foreign_keys":"SELECT f.name,OBJECT_NAME(f.parent_object_id),COL_NAME(f.parent_object_id,k.parent_column_id),OBJECT_NAME(f.referenced_object_id),COL_NAME(f.referenced_object_id,k.referenced_column_id),f.is_disabled,f.is_not_trusted FROM sys.foreign_keys f JOIN sys.foreign_key_columns k ON k.constraint_object_id=f.object_id ORDER BY 1",
              "checks":"SELECT OBJECT_NAME(parent_object_id),name,definition,is_disabled,is_not_trusted FROM sys.check_constraints ORDER BY 1,2",
              "objects":"SELECT SCHEMA_NAME(schema_id),name,type_desc FROM sys.objects WHERE is_ms_shipped=0 ORDER BY 1,2",
              "tables":"SELECT t.name,SUM(p.rows) FROM sys.tables t JOIN sys.partitions p ON p.object_id=t.object_id WHERE t.is_ms_shipped=0 AND p.index_id IN (0,1) GROUP BY t.name ORDER BY 1"
        }.items():
            catalog[key]=[list(row) for row in cur.execute(sql).fetchall()]
        if evidence:
            Path(evidence).with_name("SQL_CATALOG.json").write_text(json.dumps(catalog,ensure_ascii=False),encoding="utf8")
        print("SQL CATALOG",json.dumps({k:len(v) for k,v in catalog.items()}),flush=True)
    mutation=dict(purchase,request_id=str(uuid4()),lines=[dict(purchase['lines'][0],quantity=1)])
    svc.create_purchase_invoice(mutation,1)
    require(snapshot()!=before_restore,'post-backup mutation exists')
    restore_start=perf_counter()
    backup_service.restore_backup(str(target),'RESTORE',1)
    restore_seconds=perf_counter()-restore_start
    require(snapshot()==before_restore,'restored financial rows and attachments differ')
    with state.store._connect() as db:
        cur=db.cursor()
        verify_engine(db,database=True)
        cur.execute('DBCC CHECKDB WITH NO_INFOMSGS, ALL_ERRORMSGS, TABLERESULTS;')
        errors=[]
        while True:
            if cur.description: errors.extend(cur.fetchall())
            if not cur.nextset(): break
        require(not errors,'DBCC CHECKDB errors: '+str(errors[:3]))
        require(cur.execute("SELECT user_access_desc FROM sys.databases WHERE name=DB_NAME()").fetchone()[0]=='MULTI_USER','restored MULTI_USER')
    ensure_database_initialized(cfg)
    with TestClient(app) as c:
        require(c.post('/api/auth/login',json={'username':'admin','password':password}).status_code==200,'login after restore')
        require(c.get(f'/api/ops/attachments/{attachment_id}').content==attachment_bytes,'exact attachment after restore')
        require(c.get('/api/fin-reports/trial-balance',params={'date_from':today,'date_to':today}).status_code==200,'financial report after restore')
    result={'status':'PASS','backup_seconds':round(backup_seconds,3),'restore_seconds':round(restore_seconds,3),
            'backup_bytes':target.stat().st_size,'backup_sha256':backup['sha256'],'table_digests':before_restore,'checkdb_errors':0,
            'scope':'isolated populated synthetic lab, full backup; no PITR or production RPO/RTO certification'}
    print('PASS populated financial restore',json.dumps(result),flush=True)
    if evidence:
        evidence_path=Path(evidence)
        saved=json.loads(evidence_path.read_text(encoding='utf-8'))
        saved['populated_restore']=result
        evidence_path.write_text(json.dumps(saved,indent=2),encoding='utf-8')

    # Independent synthetic READ-scale population. These direct fixture inserts
    # are explicitly NOT financially posted documents. Run after populated restore
    # so no fixture is counted as proof of financial reconciliation.
    scale_store=store.create_store("V191 isolated scale report store",None,1)["store_id"]
    scale_item=store.create_item("V191 isolated scale report item",category,uid,1)["item_id"]
    scale_prefix="V191-SCALE-"+uuid4().hex[:8]
    scale_metrics=[]
    existing=0
    with TestClient(app) as scale_client:
        require(scale_client.post('/api/auth/login',json={'username':'admin','password':password}).status_code==200,'scale login')
        # Use real endpoint calls and one connection for each request via app.
        for size in (1000,10000,100000):
            delta=size-existing
            with state.store._connect() as conn:
                cur=conn.cursor()
                cur.execute(""";WITH n AS (SELECT TOP (?) ROW_NUMBER() OVER(ORDER BY (SELECT NULL)) AS v
                    FROM sys.all_objects a CROSS JOIN sys.all_objects b CROSS JOIN sys.all_objects c)
                    INSERT dbo.Transactions(TransNo,TransType,ToStoreId,TransDate,CreatedBy)
                    SELECT ?+N'-'+CONVERT(nvarchar(12),v+?),N'IN',?,?,1 FROM n;""",(delta,scale_prefix,existing,scale_store,today))
                cur.execute("""INSERT dbo.TransactionLines(TransId,ItemId,Quantity,UnitId,ConversionFactor,BaseQuantity)
                    SELECT T.TransId,?,1,?,1,1 FROM dbo.Transactions T WHERE T.ToStoreId=?
                    AND NOT EXISTS (SELECT 1 FROM dbo.TransactionLines L WHERE L.TransId=T.TransId AND L.ItemId=?);""",
                    (scale_item,uid,scale_store,scale_item))
                conn.commit()
            existing=size
            with state.store._connect() as conn:
                cur=conn.cursor()
                require(cur.execute('SELECT COUNT(*) FROM dbo.Transactions WHERE ToStoreId=?',scale_store).fetchone()[0]==size,'scale header count')
                require(cur.execute('SELECT COUNT(*) FROM dbo.TransactionLines WHERE ItemId=?',scale_item).fetchone()[0]==size,'scale line count')
            params={'date_from':today,'date_to':today,'store_id':scale_store,'page':1,'page_size':25}
            cases=(('summary','/api/reports/transactions-summary',params),
                   ('movement','/api/reports/item-movement',{**params,'item_id':scale_item}))
            for label,path,arguments in cases:
                # 5 samples and nearest-rank P95 are exploratory only.
                samples=[]
                for attempt in range(5):
                    start=perf_counter()
                    response=scale_client.get(path,params=arguments)
                    samples.append((perf_counter()-start)*1000)
                    require(response.status_code==200,f'scale {label} {size} HTTP {response.status_code}')
                    data=response.json()
                    require(data['total_count']==size and len(data['rows'])==25,'scale exact count and page')
                    if label=='movement':
                        require(data['opening_balance']==0 and data['closing_balance']==size,'scale exact opening and closing')
                    else:
                        require(data['total_lines']==size,'scale exact total lines')
                ordered=sorted(samples)
                row={'rows':size,'operation':label,'samples':len(samples),'first_ms':round(samples[0],3),
                     'p50_ms':round(median(samples),3),'p95_ms':round(ordered[math.ceil(len(samples)*.95)-1],3),
                     'max_ms':round(max(samples),3),'p95_confidence':'LOW_SAMPLE','status':'PASS'}
                scale_metrics.append(row)
                print('PASS V191 scoped report scale',json.dumps(row),flush=True)
            if evidence:
                evidence_path=Path(evidence)
                saved=json.loads(evidence_path.read_text(encoding='utf-8'))
                saved['read_scale']={'scope':'direct synthetic report-only fixtures; not financially posted or mixed load',
                    'cases':scale_metrics}
                evidence_path.write_text(json.dumps(saved,indent=2),encoding='utf-8')

    # Compare original stored procedure with optimized page path on identical
    # database, same runner, alternating execution order, after scale fixture.
    report=state.reports_svc
    reference_args=(scale_item,today,today,scale_store,1,25)
    original=report.report_item_movement(*reference_args,_reference=True)
    optimized=report.report_item_movement(*reference_args)
    require(original==optimized,'100k optimized page differs from stored procedure')
    before_times=[]; after_times=[]
    for attempt in range(30):
        for use_reference in ((True,False) if attempt%2==0 else (False,True)):
            begin=perf_counter()
            result=report.report_item_movement(*reference_args,_reference=use_reference)
            elapsed=(perf_counter()-begin)*1000
            require(result==original,'100k exact rows/totals changed during paired comparison')
            (before_times if use_reference else after_times).append(elapsed)
    before_median=median(before_times); after_median=median(after_times)
    comparison={'rows':100000,'page_size':25,'paired_samples':len(before_times),'before_ms':before_times,'after_ms':after_times,
                'before_p50_ms':round(before_median,3),'after_p50_ms':round(after_median,3),
                'before_p95_ms':round(sorted(before_times)[math.ceil(len(before_times)*.95)-1],3),
                'after_p95_ms':round(sorted(after_times)[math.ceil(len(after_times)*.95)-1],3),
                'improvement_pct':round((1-after_median/before_median)*100,2),
                'scope':'same-run stored procedure vs optimized service, not HTTP or production SLA'}
    print('V191 movement paired comparison',json.dumps(comparison),flush=True)
    if evidence:
        evidence_path=Path(evidence)
        saved=json.loads(evidence_path.read_text(encoding='utf-8'))
        saved['movement_paired_comparison']=comparison
        evidence_path.write_text(json.dumps(saved,indent=2),encoding='utf-8')
    require(after_median<=before_median*.8,'100k page median must improve by at least 20% in paired lab')
    print('PASS V191 movement paired performance gate',flush=True)

    # Independent fractional/multi-line/same-day/multi-store fixture.
    # Direct report-only inserts, not posted financial records.
    from datetime import timedelta
    previous=(date.fromisoformat(today)-timedelta(days=1)).isoformat()
    future=(date.fromisoformat(today)+timedelta(days=1)).isoformat()
    second_store=store.create_store("V191 movement parity destination",None,1)["store_id"]
    parity_item=store.create_item("V191 movement parity item",category,uid,1)["item_id"]
    empty_item=store.create_item("V191 movement empty item",category,uid,1)["item_id"]
    fixture_prefix="V191-PAR-"+uuid4().hex[:8]
    def fixture(cur,number,typ,from_id,to_id,when,quantities,cancelled=False,note=None):
        trans_no=fixture_prefix+"-"+str(number)
        # Existing Transactions trigger forbids OUTPUT without INTO.
        cur.execute("""INSERT dbo.Transactions(TransNo,TransType,FromStoreId,ToStoreId,TransDate,CreatedBy,IsCancelled,Notes)
            VALUES (?,?,?,?,?,1,?,?);""",
            (trans_no,typ,from_id,to_id,when,int(cancelled),note))
        identity=cur.execute("SELECT TransId FROM dbo.Transactions WHERE TransNo=?",trans_no).fetchone()[0]
        for qty in quantities:
            cur.execute("""INSERT dbo.TransactionLines(TransId,ItemId,Quantity,UnitId,ConversionFactor,BaseQuantity)
                VALUES (?,?,?,?,1,?);""",(identity,parity_item,qty,uid,qty))
    with state.store._connect() as db:
        cur=db.cursor()
        fixture(cur,1,"IN",None,scale_store,previous,[Decimal("10.125")])
        fixture(cur,2,"IN",None,second_store,previous,[Decimal("3.500")])
        fixture(cur,3,"TRANSFER",scale_store,second_store,previous,[Decimal("1.125")])
        fixture(cur,4,"IN",None,scale_store,today,[Decimal("2.125"),Decimal("0.375")],note="two lines")
        fixture(cur,5,"OUT",scale_store,None,today,[Decimal("0.625")])
        fixture(cur,6,"TRANSFER",scale_store,second_store,today,[Decimal("1.250")])
        fixture(cur,7,"TRANSFER",second_store,scale_store,today,[Decimal("0.500")])
        fixture(cur,8,"IN",None,scale_store,today,[Decimal("99.999")],cancelled=True)
        fixture(cur,9,"IN",None,scale_store,future,[Decimal("88.888")])
        db.commit()
    scenarios=0
    for scope,opening_expected,closing_expected,count_expected in (
        (None,Decimal("13.625"),Decimal("15.500"),5),
        (0,Decimal("13.625"),Decimal("15.500"),5),
        (scale_store,Decimal("9.000"),Decimal("10.125"),5),
        (second_store,Decimal("4.625"),Decimal("5.375"),2)):
        for latest in (False,True):
            for page_no in (1,2,3,99):
                args=(parity_item,today,today,scope,page_no,2,latest)
                original=report.report_item_movement(*args,_reference=True)
                optimized=report.report_item_movement(*args)
                require(original==optimized,'fractional transfer page differs: '+str(args))
                require(Decimal(str(optimized['opening_balance']))==opening_expected,'independent opening')
                require(Decimal(str(optimized['closing_balance']))==closing_expected,'independent closing')
                require(optimized['total_count']==count_expected,'independent count')
                scenarios+=1
        for item,df,dt in ((empty_item,today,today),(parity_item,previous,previous),(parity_item,future,future)):
            args=(item,df,dt,scope,1,25)
            require(report.report_item_movement(*args)==report.report_item_movement(*args,_reference=True),'empty/date boundary parity')
            scenarios+=1
    print(f'PASS V191 movement exact stored-procedure parity: {scenarios} fractional/transfer/cancelled/empty/date/paging cases',flush=True)
    if evidence:
        saved=json.loads(evidence_path.read_text(encoding='utf-8'))
        saved['movement_parity']={'status':'PASS','cases':scenarios}
        evidence_path.write_text(json.dumps(saved,indent=2),encoding='utf-8')


    # C02: actual bounded POS HTTP lookup against 100,000 synthetic items.
    # Isolated DB only, same server and fixture, exact expected identities.
    prefix="POSUAT"+uuid4().hex[:8]
    with state.store._connect() as db:
        cur=db.cursor()
        cur.execute(""";WITH n AS (
           SELECT TOP (100000) ROW_NUMBER() OVER(ORDER BY (SELECT NULL)) AS v
           FROM sys.all_objects a CROSS JOIN sys.all_objects b CROSS JOIN sys.all_objects c)
           INSERT dbo.Items(ItemCode,ItemName,CategoryId,UnitId,IsActive)
           SELECT ?+RIGHT('000000'+CONVERT(varchar(6),v),6),
                  N'صنف اختبار '+?+N' '+RIGHT('000000'+CONVERT(varchar(6),v),6),?,?,1 FROM n""",
                    (prefix,prefix,category,uid))
        db.commit()
        count=cur.execute("SELECT COUNT_BIG(*) FROM dbo.Items WHERE ItemCode LIKE ?",(prefix+"%",)).fetchone()[0]
        require(count==100000,'C02 exact fixture size')
        index=cur.execute("SELECT COUNT(*) FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.Items') AND name=N'IX_Items_PosActiveName' AND is_disabled=0").fetchone()[0]
        require(index==1,'C02 index enabled')
    samples=[]
    with TestClient(app) as lookup_client:
        require(lookup_client.post('/api/auth/login',json={'username':'admin','password':password}).status_code==200,'C02 login')
        def lookup(q,contains=False):
            t=perf_counter()
            resp=lookup_client.get('/api/sales/pos-search',params={'search':q,'contains':str(contains).lower(),'limit':40})
            elapsed=(perf_counter()-t)*1000
            require(resp.status_code==200,'C02 HTTP '+str(resp.status_code))
            rows=resp.json()['items']
            require(len(rows)<=40,'C02 bounded response')
            return rows,elapsed,len(resp.content)
        for code in (1,100000,50000):
            rows,_,_=lookup(prefix+str(code).zfill(6))
            require(len(rows)==1 and rows[0]['item_code']==prefix+str(code).zfill(6),'C02 warmup exact identity')
        for i in range(30):
            code=1+(i*3571)%100000
            expected=prefix+str(code).zfill(6)
            q=expected if i%2==0 else "صنف اختبار "+prefix+" "+str(code).zfill(6)
            rows,elapsed,size=lookup(q)
            require(len(rows)==1 and rows[0]['item_code']==expected,'C02 exact code/name search')
            samples.append({"ms":elapsed,"bytes":size,"mode":"CODE" if i%2==0 else "NAME"})
        rows,_,_=lookup(prefix)
        require(len(rows)==40,'C02 common-prefix bounded results')
        rows,_,_=lookup(prefix+"NO_MATCH")
        require(not rows,'C02 missing result')
        rows,_,_=lookup(prefix+"%")
        require(not rows,'C02 wildcard literal')
        rows,contains_ms,_=lookup(prefix+" 100000",True)
        require(len(rows)==1 and rows[0]['item_code']==prefix+"100000",'C02 substring fallback')
    times=sorted(x["ms"] for x in samples)
    lookup_evidence={"fixture_items":int(count),"samples":samples,"p50_ms":median(times),
        "p95_ms":times[math.ceil(len(times)*.95)-1],"max_ms":max(times),
        "contains_sample_ms":contains_ms,"index_present":True,
        "scope":"isolated SQL HTTP TestClient warm, sequential indexed prefix requests",
        "threshold_p95_ms":500}
    print("C02 POS lookup",json.dumps(lookup_evidence),flush=True)
    if evidence:
        saved=json.loads(Path(evidence).read_text(encoding='utf-8'))
        saved["pos_search_100k"]=lookup_evidence
        Path(evidence).write_text(json.dumps(saved,indent=2),encoding='utf-8')
    require(lookup_evidence["p95_ms"]<=500,"C02 POS 100k prefix P95 exceeds 500ms")
    print("PASS C02 100k bounded indexed POS search",flush=True)
    filtered=store.list_items(search=prefix+"000")
    for requested in (1, 2, 4000, 10000000):
        page_result=store.list_items_paged(search=prefix+"000",page=requested,page_size=25)
        start=25*(min(requested,max(1,(len(filtered)+24)//25))-1)
        require(page_result["items"]==filtered[start:start+25] and page_result["total_count"]==len(filtered),
                "SQL 100k filtered page parity")
    print("PASS 100k catalogue page parity",len(filtered),flush=True)
    # Matched same-process SQL measurement of the old N+1 path against
    # the batched path. Both use the same actual catalogue filter, rows and
    # numeric fields; no synthetic timing or comparison against another host.
    cost_search=prefix+"000"
    def old_costs():
        items=state.master_svc.list_items(search=cost_search)
        out=[]
        for it in items:
            row=svc.get_item_cost(it["item_id"])
            out.append({"item_id":it["item_id"],"item_code":it.get("item_code",""),
                "item_name":it.get("item_name",""),"base_unit_name":it.get("base_unit_name",""),
                "avg_cost_base":row["avg_cost_base"],"last_purchase_cost_base":row["last_purchase_cost_base"],
                "total_qty_on_hand":row["total_qty_on_hand"],"total_value_base":row["carrying_value_base"]})
        return out
    def new_costs():return svc.list_item_costs(cost_search)
    reference=old_costs()
    require(len(reference)==999,"matched cost benchmark exact catalogue fixture")
    require(new_costs()==reference,"matched cost benchmark warm parity")
    cost_samples={"old":[],"batch":[]}
    for iteration in range(5):
        order=(("old",old_costs),("batch",new_costs)) if iteration%2==0 else (("batch",new_costs),("old",old_costs))
        for name,fn in order:
            started=perf_counter();actual=fn();elapsed=(perf_counter()-started)*1000
            require(actual==reference,"matched cost benchmark exact values "+name)
            cost_samples[name].append(elapsed)
    cost_metrics={"status":"PASS","catalogue_items":100000,"matched_items":len(reference),
        "samples_ms":cost_samples,"old_p50_ms":median(cost_samples["old"]),"batch_p50_ms":median(cost_samples["batch"]),
        "old_queries_for_costs":len(reference),"batch_queries_for_costs":1,
        "scope":"real isolated SQL; same filter and data, warmup plus five interleaved runs; sparse item costs, not production load"}
    cost_metrics["speedup"]=cost_metrics["old_p50_ms"]/max(cost_metrics["batch_p50_ms"],0.001)
    if cost_metrics["batch_p50_ms"]>cost_metrics["old_p50_ms"]*.80:cost_metrics["status"]="FAIL"
    if evidence:
        saved=json.loads(Path(evidence).read_text(encoding="utf8"))
        saved["matched_item_cost_batch"]=cost_metrics
        Path(evidence).write_text(json.dumps(saved,indent=2),encoding="utf8")
    print("Matched cost lookup",json.dumps(cost_metrics),flush=True)
    require(cost_metrics["status"]=="PASS","matched cost batch median not at least 20% faster")

    # G3 portfolio scaling: existing 100k-item catalogue plus actual posted
    # documents in the isolated lab store. Do not invent financial movements.
    # This measures sparse activity, not a fully populated 100k-SKU sales history.
    portfolio_results={}
    with TestClient(app) as portfolio_client:
        require(portfolio_client.post('/api/auth/login',json={'username':'admin','password':password}).status_code==200,'G3 portfolio login')
        # Real financial activity on the same store, with independent expected values.
        # Retain an unsold positive item and create two sold items with distinct profit.
        branch=next(b for b in state.acct_svc.list_branches() if b.get("is_main"))["branch_id"]
        cc=state.acct_svc.list_cost_centers(include_inactive=False)
        if cc:
            ccid=cc[0]["cost_center_id"]
        else:
            r=portfolio_client.post("/api/accounting/cost-centers",json=dict(center_name="G3 portfolio lab",center_code="G3PORT",branch_id=branch))
            require(r.status_code==200,"G3 cost center "+r.text[:300])
            ccid=r.json()["item"]["cost_center_id"]
        r=portfolio_client.post("/api/sales/customers",json=dict(customer_name="G3 portfolio lab customer"))
        require(r.status_code==200,"G3 customer "+r.text[:300])
        customer=r.json()["item"]["customer_id"]
        expected={}
        for n,qty,price in ((1,2,15),(2,1,14)):
            product=store.create_item("G3 active portfolio "+str(n),category,uid,1)["item_id"]
            r=portfolio_client.post("/api/purchasing/invoices",json=dict(request_id=str(uuid4()),supplier_id=supplier,
                store_id=sid,invoice_date=today,payment_type="CREDIT",
                lines=[dict(item_id=product,unit_id=uid,quantity=5,unit_price_foreign=10)]))
            require(r.status_code==200,"G3 receipt "+r.text[:300])
            r=portfolio_client.post("/api/sales/invoices",json=dict(request_id=str(uuid4()),customer_id=customer,branch_id=branch,
                store_id=sid,cost_center_id=ccid,invoice_date=today,payment_type="CREDIT",
                lines=[dict(item_id=product,unit_id=uid,quantity=qty,unit_price_foreign=price)]))
            require(r.status_code==200,"G3 sale "+r.text[:300])
            expected[product]=Decimal(qty*(price-10))
        for mode in ('profit','fast','idle'):
            observations=[]
            baseline=None
            for iteration in range(33):
                start=perf_counter()
                resp=portfolio_client.get('/api/kpi/inventory-insight/portfolio',params={
                    'store_id':sid,'date_from':today,'date_to':today,'mode':mode,'limit':50})
                elapsed=(perf_counter()-start)*1000
                require(resp.status_code==200,'G3 portfolio HTTP '+mode+' '+str(resp.status_code))
                data=resp.json()
                require(data['store_id']==sid and data['mode']==mode and len(data['items'])<=50,
                        'G3 portfolio scope or cap')
                require(data['posting'] is False and data['historical_coverage_verified'] is False,
                        'G3 portfolio not an audited historical statement')
                if baseline is None:baseline=data
                require(data==baseline,'G3 portfolio stable repeated result '+mode)
                if mode=='profit':
                    require(all(r['gross_profit'] is not None for r in data['items']),'G3 missing cost evidence')
                    values=[Decimal(r['gross_profit']) for r in data['items']]
                    require(values==sorted(values,reverse=True),'G3 profit ordering')
                    require({r['item_id']:Decimal(r['gross_profit']) for r in data['items'] if r['item_id'] in expected}==expected,'G3 actual posted profit evidence')
                elif mode=='fast':
                    values=[r['sale_lines'] for r in data['items']]
                    require(all(v>0 for v in values) and values==sorted(values,reverse=True),'G3 activity ordering')
                    require(set(expected)<=set(r['item_id'] for r in data['items']),'G3 active items returned')
                else:
                    require(all(r['stock_quantity'] is not None and Decimal(r['stock_quantity'])>0 and r['sale_lines']==0
                                for r in data['items']),'G3 idle recorded positive stock only')
                    require(iid in {r['item_id'] for r in data['items']},'G3 idle fixture returned')
                if iteration>=3:observations.append({"ms":elapsed,"bytes":len(resp.content)})
            times=sorted(r['ms'] for r in observations)
            result={"samples":observations,"p50_ms":median(times),"p95_ms":times[math.ceil(len(times)*.95)-1],
                    "max_ms":max(times),"returned_rows":len(baseline['items']),"threshold_p95_ms":1000}
            portfolio_results[mode]=result
            require(result['p95_ms']<=1000,'G3 portfolio 100k P95 > 1000ms '+mode)
    portfolio_evidence={"fixture_items":int(count),"store_id":sid,"modes":portfolio_results,
        "scope":"isolated SQL HTTP TestClient, 100k additional catalogue items, existing sparse posted activity, 3 warmup + 30 sequential per mode"}
    if evidence:
        saved=json.loads(Path(evidence).read_text(encoding='utf-8'))
        saved["g3_portfolio_100k"]=portfolio_evidence
        Path(evidence).write_text(json.dumps(saved,indent=2),encoding='utf-8')
    print("PASS G3 portfolio 100k",json.dumps(portfolio_evidence),flush=True)



    # Capacity test only. Roll back the entire synthetic volume. The previous
    # fixture is a posted one-line credit purchase of 1 x 120. Copy its account
    # sides and currency, scaling them to ten stock lines on each new document.
    before_volume=counts()
    tag="CAP"+uuid4().hex[:8]+"-"
    started=perf_counter()
    with state.store._connect() as db:
        try:
            cur=db.cursor()
            cur.execute(""";WITH N AS (SELECT TOP (100000) ROW_NUMBER() OVER(ORDER BY (SELECT NULL)) AS v
                FROM sys.all_objects a CROSS JOIN sys.all_objects b CROSS JOIN sys.all_objects c)
                INSERT dbo.Transactions(TransNo,TransType,ToStoreId,TransDate,CreatedBy)
                SELECT ?+CONVERT(nvarchar(10),v),N'IN',?,?,1 FROM N""",tag,sid,today)
            pattern=tag+"%"
            digits=" CROSS JOIN (VALUES (1),(2),(3),(4),(5),(6),(7),(8),(9),(10)) AS D(n) "
            cur.execute("""INSERT dbo.TransactionLines(TransId,ItemId,Quantity,UnitId,ConversionFactor,BaseQuantity)
                SELECT T.TransId,?,1,?,1,1 FROM dbo.Transactions T """+digits+"WHERE T.TransNo LIKE ?",iid,uid,pattern)
            cur.execute("""INSERT dbo.JournalHeaders(JournalNo,JournalDate,FiscalYearId,PeriodId,BranchId,
                SourceModule,TotalDebitBase,TotalCreditBase,CreatedBy)
                SELECT T.TransNo,J.JournalDate,J.FiscalYearId,J.PeriodId,J.BranchId,J.SourceModule,1200,1200,1
                FROM dbo.Transactions T CROSS JOIN dbo.PurchaseInvoices P
                JOIN dbo.JournalHeaders J ON J.JournalId=P.JournalId WHERE P.InvoiceId=? AND T.TransNo LIKE ?""",ids[0],pattern)
            cur.execute("""INSERT dbo.JournalLines(JournalId,[LineNo],AccountId,CurrencyId,ExchangeRate,DebitForeign,
                CreditForeign,DebitBase,CreditBase)
                SELECT H.JournalId,L.[LineNo],L.AccountId,L.CurrencyId,L.ExchangeRate,L.DebitForeign*10,
                L.CreditForeign*10,L.DebitBase*10,L.CreditBase*10 FROM dbo.JournalHeaders H
                CROSS JOIN dbo.PurchaseInvoices P JOIN dbo.JournalLines L ON P.JournalId=L.JournalId
                WHERE P.InvoiceId=? AND H.JournalNo LIKE ?""",ids[0],pattern)
            cur.execute("""INSERT dbo.PurchaseInvoices(InvoiceNo,InvoiceDate,SupplierId,BranchId,StoreId,CurrencyId,
                ExchangeRate,PaymentType,SubtotalForeign,NetTotalForeign,NetTotalBase,StockTransId,JournalId,CreatedBy)
                SELECT T.TransNo,P.InvoiceDate,P.SupplierId,P.BranchId,P.StoreId,P.CurrencyId,P.ExchangeRate,
                P.PaymentType,1200,1200,1200,T.TransId,H.JournalId,1 FROM dbo.Transactions T
                JOIN dbo.JournalHeaders H ON H.JournalNo=T.TransNo CROSS JOIN dbo.PurchaseInvoices P
                WHERE P.InvoiceId=? AND T.TransNo LIKE ?""",ids[0],pattern)
            cur.execute("""INSERT dbo.PurchaseInvoiceLines(InvoiceId,[LineNo],ItemId,UnitId,Quantity,BaseQuantity,
                UnitPriceForeign,LineTotalForeign,LineTotalBase,EffectiveUnitCostBase)
                SELECT P.InvoiceId,D.n,?,?,1,1,120,120,120,120 FROM dbo.PurchaseInvoices P """
                +digits+"WHERE P.InvoiceNo LIKE ?",iid,uid,pattern)
            checks={}
            for label,query,expected_value in (
                ("invoices","SELECT COUNT(*) FROM dbo.PurchaseInvoices WHERE InvoiceNo LIKE ?",100000),
                ("invoice_lines","SELECT COUNT(*) FROM dbo.PurchaseInvoices P JOIN dbo.PurchaseInvoiceLines L ON L.InvoiceId=P.InvoiceId WHERE InvoiceNo LIKE ?",1000000),
                ("movements","SELECT COUNT(*) FROM dbo.Transactions T JOIN dbo.TransactionLines L ON T.TransId=L.TransId WHERE T.TransNo LIKE ?",1000000),
                ("balanced","""SELECT COUNT(*) FROM (SELECT H.JournalId FROM dbo.JournalHeaders H JOIN dbo.JournalLines L
                    ON H.JournalId=L.JournalId WHERE H.JournalNo LIKE ? GROUP BY H.JournalId
                    HAVING SUM(L.DebitBase)=1200 AND SUM(L.CreditBase)=1200) A""",100000),
                ("total","SELECT SUM(NetTotalBase) FROM dbo.PurchaseInvoices WHERE InvoiceNo LIKE ?",120000000)):
                value=cur.execute(query,pattern).fetchone()[0]
                require(value==expected_value,"volume "+label+" "+str(value))
                checks[label]=int(value)
        finally:
            db.rollback()
    require(counts()==before_volume,"volume rollback")
    checks.update(seconds=round(perf_counter()-started,3),rollback="PASS",scope="capacity only, set-based SQL, not service throughput")
    print("PASS C06",json.dumps(checks),flush=True)
    if evidence:
        saved=json.loads(Path(evidence).read_text(encoding='utf-8'))
        saved["capacity"]=checks
        Path(evidence).write_text(json.dumps(saved,indent=2),encoding='utf-8')


    # Use an independent leaf store to avoid changing the existing sparse
    # benchmark. Real receipt and sale documents, deterministic ties.
    with TestClient(app) as dense:
        require(dense.post('/api/auth/login',json={'username':'admin','password':password}).status_code==200,'dense login')
        def send(path, data):
            r=dense.post(path,json=data)
            require(r.status_code==200,'dense '+path+' '+r.text[:170])
            return r.json()
        group=send('/api/master/stores',{'store_name':'Dense portfolio lab'})['item']['store_id']
        with state.store._connect() as db:
            products=[int(r[0]) for r in db.cursor().execute(
                "SELECT TOP (206) ItemId FROM dbo.Items WHERE ItemCode LIKE ? ORDER BY ItemId",(prefix+"%",)).fetchall()]
        require(len(products)==206,"dense test items")
        def doc(kind, lines):
            data=dict(request_id=str(uuid4()),store_id=group,invoice_date=today,payment_type="CREDIT",lines=lines)
            if kind=='purchasing':
                data.update(supplier_id=supplier)
            else:
                data.update(customer_id=customer,branch_id=branch,cost_center_id=ccid)
            send('/api/'+kind+'/invoices',data)
        def itemline(p,price):
            return dict(item_id=p,unit_id=uid,quantity=1,unit_price_foreign=price)
        # The lookup-only catalog deliberately lacks ItemUnits. Confirm the
        # service rejects the missing link before supplying proper test data.
        before_missing = counts()
        bad = dense.post('/api/purchasing/invoices',json=dict(request_id=str(uuid4()),
            store_id=group,invoice_date=today,payment_type="CREDIT",supplier_id=supplier,
            lines=[itemline(products[0],10)]))
        require(bad.status_code==400 and 'رابط نشط' in bad.text and counts()==before_missing,
                'missing sale unit link must reject before posting')
        with state.store._connect() as db:
            cur=db.cursor()
            cur.execute("""INSERT INTO dbo.ItemUnits(ItemId,UnitId,ConversionFactor,IsDefault,IsActive)
                SELECT TOP (206) ItemId,UnitId,1,1,1 FROM dbo.Items
                WHERE ItemCode LIKE ? ORDER BY ItemId""",(prefix+'%',))
            require(cur.rowcount==206,'explicit portfolio unit links')
            db.commit()
        for n in range(0,len(products),50):
            doc('purchasing',[dict(itemline(i,10),quantity=5) for i in products[n:n+50]])
        active_products=products[:103]
        expected_profit={p:1+(n%13) for n,p in enumerate(active_products)}
        for n in range(0,len(active_products),50):
            doc('sales',[itemline(i,10+expected_profit[i]) for i in active_products[n:n+50]])
        orders={'profit':sorted(active_products,key=lambda p:(-expected_profit[p],p)),
                'fast':sorted(active_products),'idle':sorted(products[103:])}
        dense_evidence={'missing_link_rejected_without_writes':True,'linked_items':206}
        for mode,ids in orders.items():
            for limit in (1,50,100):
                res=dense.get('/api/kpi/inventory-insight/portfolio',params=dict(store_id=group,date_from=today,date_to=today,mode=mode,limit=limit))
                require(res.status_code==200,'dense portfolio HTTP '+mode)
                payload=res.json()
                require(payload['truncated'] is True and [v['item_id'] for v in payload['items']]==ids[:limit],'dense portfolio ranking '+mode)
                for v in payload['items']:
                    require(v['sale_lines']==int(mode!='idle') and Decimal(v['gross_profit'])==expected_profit.get(v['item_id'],0),'dense gross profit '+mode)
                dense_evidence[mode+str(limit)]={'count':len(payload['items']),'first':ids[0],'last':ids[limit-1],'truncated':True}
        print("PASS dense portfolio independent top N",json.dumps(dense_evidence),flush=True)

    if evidence:
        saved=json.loads(Path(evidence).read_text(encoding='utf-8'))
        saved["dense_portfolio"]=dense_evidence
        Path(evidence).write_text(json.dumps(saved,indent=2),encoding='utf-8')

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--server",required=True,help="Isolated SQL Server instance using Windows authentication")
    parser.add_argument("--evidence",help="Optional JSON evidence path")
    args=parser.parse_args()
    run(args.server,args.evidence)
