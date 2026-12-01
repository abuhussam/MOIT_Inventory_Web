"""Create an isolated financial posting lab on SQL Server. Retains the lab for review."""
import argparse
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


def run(server):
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
    finally:
        for client in clients:
            client.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--server",required=True,help="Isolated SQL Server instance using Windows authentication")
    run(parser.parse_args().server)
