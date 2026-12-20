"""Focused real browser -> SQL acceptance. Isolated synthetic lab only."""
import argparse
import io
import json
import secrets
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import time
from contextlib import closing
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from acceptance.lab_settings import lab_config, verify_engine
from app.config import SecurityStateStore
from app.db_bootstrap import ensure_database_initialized
from app.provision_admin import provision


def run(server, output):
    import pyodbc
    import uvicorn
    from fastapi.testclient import TestClient
    from playwright.sync_api import sync_playwright, expect
    from app.main import create_app
    cfg=lab_config(server,"ERP_P23_LAB_"+uuid4().hex[:12])
    with closing(pyodbc.connect(replace(cfg.sql,database="master").build_connection_string(),autocommit=True)) as db:
        verify_engine(db)
    ensure_database_initialized(cfg,install=True)
    admin_password=secrets.token_urlsafe(24)
    provision(cfg,admin_password)
    rows=[]
    with tempfile.TemporaryDirectory() as td:
        app=create_app(settings=cfg,security_state=SecurityStateStore(Path(td)/"state.json"))
        assert app.state.schema_ready
        with app.state.store._connect() as db:
            verify_engine(db,database=True)
        def query(sql,*args):
            with app.state.store._connect() as db:
                return [tuple(r) for r in db.cursor().execute(sql,args).fetchall()]
        today=date.today().isoformat()
        credentials={}
        with TestClient(app) as c:
            def call(method,path,**kwargs):
                r=c.request(method,path,**kwargs)
                assert r.status_code==200,(method,path,r.status_code,r.text[:1200])
                return r.json()
            call("POST","/api/auth/login",json={"username":"admin","password":admin_password})
            for role in ("clerk","reader","buyer"):
                name="lab_"+role
                password=secrets.token_urlsafe(24)
                uid=call("POST","/api/master/users",json=dict(username=name,full_name=role,is_active=True,password=password))["item"]["user_id"]
                screens={"Dashboard","Units"}
                if role in ("buyer","reader"):screens.add("PurchaseInvoices")
                if role=="buyer":screens.update(("Suppliers","Stores","Items","Currencies","TreasurySetup","ChartOfAccounts"))
                perms=[dict(screen_name=s,can_view=True,can_add=(role=="clerk" and s=="Units") or (role=="buyer" and s=="PurchaseInvoices"),can_edit=role=="clerk" and s=="Units",can_delete=role=="clerk" and s=="Units",can_print=False) for s in sorted(screens)]
                call("PUT",f"/api/master/users/{uid}/permissions",json={"permissions":perms})
                credentials[role]=(name,password)
            years=call("GET","/api/accounting/fiscal-years")["items"]
            if not any(y["start_date"]<=today<=y["end_date"] for y in years):
                y=today[:4]
                call("POST","/api/accounting/fiscal-years",json=dict(year_code=y,year_name="Browser lab",start_date=y+"-01-01",end_date=y+"-12-31"))
            rev=call("GET","/api/policies/effective")["revision"]
            call("PUT","/api/policies",json={"expected_revision":rev,"values":{"mod_vat":False,"mod_maker_checker":False}})
            master=app.state.master_svc
            sid=master.create_store("Browser lab store",None,1)["store_id"]
            cat=master.create_category("Browser lab category",None,1)["category_id"]
            unit=master.create_unit("Browser lab base unit",1)["unit_id"]
            items={e:master.create_item("Browser lab "+e,cat,unit,1)["item_id"] for e in ("chromium","firefox")}
            branch_id=call("POST","/api/accounting/branches",json=dict(branch_name="Browser lab branch",branch_code="UILAB",store_ids=[sid]))["item"]["branch_id"]
            # Fresh installation does not seed cost centres. Revenue/COGS require one.
            assert query("SELECT COUNT(*) FROM dbo.CostCenters")==[(0,)]
            assert query("SELECT COUNT(*) FROM dbo.ChartOfAccounts WHERE AccountCode IN ('4101','5101') AND RequireCostCenter=1")==[(2,)]
            supplier=call("POST","/api/purchasing/suppliers",json=dict(supplier_name="Browser lab supplier"))["item"]["supplier_id"]
            credentials["admin"]=("admin",admin_password)
            # V191 P0: independent SQL reads after real HTTP writes; synthetic isolated database.
            usd=next(x["currency_id"] for x in call("GET","/api/accounting/currencies")["items"] if x["currency_code"]=="USD")
            call("POST","/api/accounting/exchange-rates",json=dict(currency_id=usd,rate_date=today,exchange_rate=1600,
                 effective_at=today+" 00:00:00",notes="V191 isolated quote"))
            customers={}
            for engine in ("chromium","firefox"):
                customers[engine]=call("POST","/api/sales/customers",json=dict(customer_name="V191 "+engine,
                    email=engine+"@example.invalid",phone="001"))["item"]["customer_id"]
                call("POST","/api/sales/prices",json=dict(item_id=items[engine],unit_id=unit,sale_price_base=3200))
            # Independent concurrent creations exercise the existing locked allocator,
            # without altering account or document-numbering algorithms.
            def create_party(i):
                kind="customers" if i%2==0 else "suppliers"
                prefix="sales" if i%2==0 else "purchasing"
                field="customer_name" if i%2==0 else "supplier_name"
                response=c.post(f"/api/{prefix}/{kind}",json={field:f"V191 concurrency {i}"})
                assert response.status_code==200,(i,response.status_code,response.text[:300])
                return response.json()["item"]
            with ThreadPoolExecutor(max_workers=20) as pool:
                parties=list(pool.map(create_party,range(40)))
            for table,idfield,codefield,namefield in (("Customers","CustomerId","CustomerCode","CustomerName"),("Suppliers","SupplierId","SupplierCode","SupplierName")):
                actual=query(f"SELECT {idfield},{codefield} FROM dbo.{table} WHERE {namefield} LIKE N'V191 concurrency %'")
                assert len(actual)==20 and len({r[0] for r in actual})==20 and len({r[1] for r in actual})==20,(table,actual)
            print("PASS SQL V191-10 concurrent party allocation 20 customers and 20 suppliers",flush=True)
            cid=customers["chromium"]
            call("PUT",f"/api/sales/customers/{cid}",json={"phone":"002"})
            assert query("SELECT Phone,Email FROM dbo.Customers WHERE CustomerId=?",cid)==[("002","chromium@example.invalid")]
            print("PASS SQL V191-03 partial customer update",flush=True)
            call("PUT",f"/api/purchasing/suppliers/{supplier}",json={"email":"supplier@example.invalid"})
            call("PUT",f"/api/purchasing/suppliers/{supplier}",json={"phone":"002"})
            assert query("SELECT Phone,Email FROM dbo.Suppliers WHERE SupplierId=?",supplier)==[("002","supplier@example.invalid")]
            print("PASS SQL V191-03 partial supplier update",flush=True)
            # A separate item prevents this replay fixture from changing the browser purchase WAC assertion.
            replay_item=master.create_item("V191 replay item",cat,unit,1)["item_id"]
            payload=dict(request_id=str(uuid4()),trans_type="IN",to_store_id=sid,trans_date=today,
                         lines=[dict(item_id=replay_item,unit_id=unit,quantity=1)])
            status_url="/api/ops/transaction-requests/"+payload["request_id"]+"?operation=create"
            assert call("GET",status_url)["status"]=="NOT_FOUND"
            initial_count=query("SELECT COUNT(*) FROM dbo.Transactions")[0][0]
            headers={"X-CSRF-Token":c.cookies.get("csrf_token","")}
            # Production-mode routes must reject legacy unkeyed writes, with no side effect.
            unkeyed={key:value for key,value in payload.items() if key!="request_id"}
            assert c.post("/api/ops/transactions",json=unkeyed,headers=headers).status_code==400
            assert query("SELECT COUNT(*) FROM dbo.Transactions")[0][0]==initial_count
            def replay(_):
                return c.post("/api/ops/transactions",json=payload,headers=headers)
            with ThreadPoolExecutor(max_workers=20) as pool:
                replies=list(pool.map(replay,range(20)))
            assert all(r.status_code==200 for r in replies),[r.status_code for r in replies]
            ids={r.json()["item"]["trans_id"] for r in replies}
            assert len(ids)==1
            assert query("SELECT COUNT(*) FROM dbo.Transactions")[0][0]==initial_count+1
            assert query("SELECT Quantity FROM dbo.StockBalances WHERE StoreId=? AND ItemId=?",sid,replay_item)==[(Decimal("1"),)]
            assert call("GET",status_url)=={"status":"COMMITTED","trans_id":next(iter(ids))}
            assert c.post("/api/ops/transactions",json={**payload,"notes":"conflict"},headers=headers).status_code==409
            assert query("SELECT COUNT(*) FROM dbo.Transactions")[0][0]==initial_count+1
            print("PASS SQL V191-02 twenty HTTP replays one document and balance",flush=True)
            # Large read-only-report fixture on a dedicated synthetic store and item.
            # Direct seed is solely for report coverage, never evidence of posting.
            report_sid=master.create_store("V191 report fixture store",None,1)["store_id"]
            report_item=master.create_item("V191 report fixture item",cat,unit,1)["item_id"]
            prior=(date.today()-timedelta(days=1)).isoformat()
            prefix="V191-RPT-"+uuid4().hex[:10]
            admin_id=call("GET","/api/auth/me")["user"]["user_id"]
            with app.state.store._connect() as db:
                cur=db.cursor()
                cur.execute("""INSERT dbo.Transactions(TransNo,TransType,ToStoreId,TransDate,CreatedBy)
                    VALUES (?,N'IN',?,?,?);""",(prefix+"-0",report_sid,prior,admin_id))
                cur.execute(""";WITH n AS (SELECT TOP (10001) ROW_NUMBER() OVER(ORDER BY (SELECT NULL)) AS v
                     FROM sys.all_objects a CROSS JOIN sys.all_objects b)
                    INSERT dbo.Transactions(TransNo,TransType,ToStoreId,TransDate,CreatedBy)
                    SELECT ?+N'-'+CONVERT(nvarchar(12),v),N'IN',?,?,? FROM n;""",(prefix,report_sid,today,admin_id))
                cur.execute("""INSERT dbo.TransactionLines(TransId,ItemId,Quantity,UnitId,ConversionFactor,BaseQuantity)
                    SELECT TransId,?,1,?,1,1 FROM dbo.Transactions WHERE ToStoreId=?;""",(report_item,unit,report_sid))
                db.commit()
            assert query("SELECT COUNT(*) FROM dbo.Transactions WHERE ToStoreId=? AND TransDate=?",report_sid,today)==[(10001,)]
            assert query("SELECT COUNT(*) FROM dbo.TransactionLines WHERE ItemId=?",report_item)==[(10002,)]
            from openpyxl import load_workbook
            for path,kind,extra in (("transactions-summary","TransactionsSummary",{}),("item-movement","ItemMovement",{"item_id":report_item})):
                params={"date_from":today,"date_to":today,"store_id":report_sid,**extra}
                endpoint="/api/reports/"+path
                first=call("GET",endpoint,params={**params,"page":1,"page_size":10000})
                second=call("GET",endpoint,params={**params,"page":2,"page_size":10000})
                full=call("GET",endpoint,params={**params,"complete":True})
                assert first["total_count"]==second["total_count"]==full["total_count"]==10001
                assert len(first["rows"])==10000 and len(second["rows"])==1
                assert full["rows"]==first["rows"]+second["rows"]
                if kind=="ItemMovement":
                    for result in (first,second,full):
                        assert result["opening_balance"]==1 and result["closing_balance"]==10002
                else:
                    assert full["total_lines"]==10001
                excel=c.get("/api/reports/export-excel/"+kind,params=params)
                assert excel.status_code==200,excel.status_code
                book=load_workbook(io.BytesIO(excel.content),read_only=True)
                try:
                    assert sum(1 for _ in book.active.values)==10002
                finally:
                    book.close()
                print("PASS SQL V191-06 10001 records pages and complete Excel",kind,flush=True)
            # Isolated synthetic audit output boundary: 501 matching rows and one excluded.
            audit_entity="V191AuditFixture"
            with app.state.store._connect() as db:
                cur=db.cursor()
                cur.execute(""";WITH n AS (SELECT TOP (501) ROW_NUMBER() OVER(ORDER BY (SELECT NULL)) AS v
                    FROM sys.all_objects a CROSS JOIN sys.all_objects b)
                    INSERT dbo.AuditLog(EntityName,EntityId,ActionType,ActionDescription,PerformedBy)
                    SELECT ?,v,N'ADD',N'Synthetic audit fixture',? FROM n;""",(audit_entity,admin_id))
                cur.execute("INSERT dbo.AuditLog(EntityName,EntityId,ActionType,ActionDescription,PerformedBy) VALUES (N'V191OtherFixture',1,N'EDIT',N'Other fixture',?)",(admin_id,))
                db.commit()
            audit_query={"entity_name":audit_entity}
            audit_expected=[r[0] for r in query("SELECT AuditId FROM dbo.AuditLog WHERE EntityName=? ORDER BY AuditId DESC",audit_entity)]
            assert len(audit_expected)==501
            audit_first=call("GET","/api/audit/logs",params={**audit_query,"page_size":500})
            audit_last=call("GET","/api/audit/logs",params={**audit_query,"page_size":500,"page":2})
            audit_full=call("GET","/api/audit/logs",params={**audit_query,"complete":True})
            assert audit_full["total_count"]==501 and audit_full["kpis"]["creates"]==501
            assert audit_full["rows"]==audit_first["rows"]+audit_last["rows"]
            assert [r["audit_id"] for r in audit_full["rows"]]==audit_expected
            excel=c.get("/api/audit/export/excel",params=audit_query)
            assert excel.status_code==200,excel.status_code
            book=load_workbook(io.BytesIO(excel.content),read_only=True)
            try:
                assert [r[0] for r in list(book.active.values)[3:]]==audit_expected
            finally:
                book.close()
            print("PASS SQL V191 audit 501 records complete Excel and exact independent IDs",flush=True)
            recent=call("GET",f"/api/master/items/{report_item}/summary360")
            expected_recent=query("""SELECT TOP (5) T.TransNo FROM dbo.Transactions T
                JOIN dbo.TransactionLines L ON L.TransId=T.TransId WHERE L.ItemId=? AND T.IsCancelled=0
                ORDER BY T.TransDate DESC,T.TransId DESC,L.LineId DESC""",report_item)
            assert [row["trans_no"] for row in recent["recent_movements"]]==[row[0] for row in expected_recent]
            print("PASS SQL V191 summary360 latest movements exact independent SQL order",flush=True)
            # Verify denied advanced-filter export against a distinct authenticated role.
            reader_name,reader_pass=credentials["reader"]
            reader_uid=query("SELECT UserId FROM dbo.Users WHERE Username=?",reader_name)[0][0]
            reader_perms=[
                dict(screen_name="Reports",can_view=True,can_print=True),
                dict(screen_name="Units",can_view=True),
                dict(screen_name="Dashboard",can_view=True),
                dict(screen_name="AuditLog",can_view=True,can_print=False),
                dict(screen_name="PurchaseInvoices",can_view=True)]
            call("PUT",f"/api/master/users/{reader_uid}/permissions",json={"permissions":reader_perms})
            with TestClient(app) as restricted:
                assert restricted.post("/api/auth/login",json={"username":reader_name,"password":reader_pass}).status_code==200
                for key,value in (("oil_only","true"),("vehicle_id","1"),("driver_id","1"),("sector_id","1"),("director_id","1"),("entity_id","1")):
                    assert restricted.get("/api/reports/transactions-summary",params={key:value}).status_code==403,key
                    assert restricted.get("/api/reports/export-excel/TransactionsSummary",params={key:value}).status_code==403,key
                assert restricted.get("/api/reports/export-excel/TransactionsSummary",params={"date_from":prior,"date_to":prior}).status_code==200
                assert restricted.get("/api/audit/logs",params=audit_query).status_code==200
                assert restricted.get("/api/audit/logs",params={**audit_query,"complete":True}).status_code==403
                assert restricted.get("/api/audit/export/excel",params=audit_query).status_code==403
                # Same UUID must not disclose a different actor's result. Rights
                # are checked on every status lookup, including after revocation.
                assert restricted.get(status_url).status_code==403
                call("PUT",f"/api/master/users/{reader_uid}/permissions",json={"permissions":reader_perms+[
                    dict(screen_name="Transactions",can_view=True,can_add=True)]})
                actor_result=restricted.get(status_url)
                assert actor_result.status_code==200 and actor_result.json()=={"status":"NOT_FOUND"},actor_result.text
                call("PUT",f"/api/master/users/{reader_uid}/permissions",json={"permissions":reader_perms})
                assert restricted.get(status_url).status_code==403
                assert call("GET",status_url)=={"status":"COMMITTED","trans_id":next(iter(ids))}
            print("PASS SQL V191 report ACL, audit print denial and actor-scoped recovery after permission revocation",flush=True)
        base="http://127.0.0.1:8091"
        svc=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=8091,log_level="warning"))
        th=threading.Thread(target=svc.run,daemon=True)
        th.start()
        try:
            for _ in range(60):
                if not th.is_alive():raise RuntimeError("Browser SQL server stopped")
                if svc.started:break
                time.sleep(0.5)
            else:raise RuntimeError("Browser SQL server timeout")
            with urlopen(base+"/api/health",timeout=5) as r:
                assert json.load(r)["database"]["mode"]=="sqlserver"
            with sync_playwright() as p:
                for engine in ("chromium","firefox"):
                    browser=getattr(p,engine).launch()
                    try:
                        def record(screen,control,role,expected,actual):
                            assert expected==actual,(engine,screen,control,expected,actual)
                            rows.append(dict(engine=engine,screen=screen,control_id=control,role=role,expected=str(expected),actual=str(actual),status="PASS",engine_mode="sqlserver"))
                            print("PASS browser SQL",engine,screen,control,flush=True)
                        def login(role):
                            ctx=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")  # deterministic interception; SW covered separately
                            page=ctx.new_page()
                            errors=[]
                            page.on("pageerror",lambda e:errors.append(str(e)))
                            page.goto(base+"/login")
                            name,password=credentials[role]
                            page.locator("#username").fill(name)
                            page.locator("#password").fill(password)
                            page.locator("#submitBtn").click()
                            expect(page.locator("#userHandle")).to_have_text("@"+name)
                            expect(page.locator("#connPill")).to_contain_text("SQL Server")
                            return ctx,page,errors
                        def nav(page,screen):
                            page.locator("#navQuickFilter").fill(screen)
                            page.locator('.sidebar .nav-item[data-screen="'+screen+'"]').click()
                        def click_request(page,locator,method,path,expected_status=200):
                            with page.expect_response(lambda r:r.url.split("?")[0]==base+path and r.request.method==method) as event:
                                locator.click()
                            response=event.value
                            assert response.status==expected_status,(method,path,response.status,response.text()[:1200])
                            return response
                        ctx,page,errors=login("clerk")
                        name="UI "+engine+" "+uuid4().hex[:8]
                        try:
                            nav(page,"Units")
                            page.locator("#addUnitBtn").click()
                            dialog=page.locator("#dynamicModalBackdrop")
                            dialog.locator('input[name="unit_name"]').fill(name)
                            click_request(page,dialog.locator('button[type="submit"]'),"POST","/api/master/units")
                            row=page.locator("tr").filter(has_text=name)
                            expect(row).to_have_count(1)
                            stored=query("SELECT UnitId,UnitName,IsActive FROM dbo.Units WHERE UnitName=?",name)
                            record("Units","addUnitBtn","clerk",[(name,True)],[(r[1],bool(r[2])) for r in stored])
                            uid=stored[0][0]
                            row.locator(".edit-btn").click()
                            edited=name+" edit"
                            dialog.locator('input[name="unit_name"]').fill(edited)
                            click_request(page,dialog.locator('button[type="submit"]'),"PUT",f"/api/master/units/{uid}")
                            row=page.locator("tr").filter(has_text=edited)
                            expect(row).to_have_count(1)
                            record("Units","edit-btn","clerk",[(edited,)],query("SELECT UnitName FROM dbo.Units WHERE UnitId=?",uid))
                            # Independent viewer session, while the record exists.
                            rc,rp,re=login("reader")
                            try:
                                nav(rp,"Units")
                                expect(rp.locator("tr").filter(has_text=edited)).to_be_visible()
                                record("Units","reader mutation controls","reader",0,rp.locator("#addUnitBtn,.edit-btn,.del-btn").count())
                                record("Units","reader errors","reader",[],re)
                            finally:rc.close()
                            row.locator(".del-btn").click()
                            page.locator("#gcNo").click()
                            record("Units","gcNo","clerk",[(edited,)],query("SELECT UnitName FROM dbo.Units WHERE UnitId=?",uid))
                            row.locator(".del-btn").click()
                            click_request(page,page.locator("#gcYes"),"DELETE",f"/api/master/units/{uid}")
                            expect(row).to_have_count(0)
                            record("Units","gcYes","clerk",[],query("SELECT UnitId FROM dbo.Units WHERE UnitId=?",uid))
                            record("Units","page errors","clerk",[],errors)
                        finally:ctx.close()
                        ctx,page,errors=login("buyer")
                        try:
                            nav(page,"PurchaseInvoices")
                            page.locator("#addPiBtn").click()
                            form=page.locator("#newPiForm")
                            form.locator('[name="supplier_id"]').select_option(str(supplier))
                            form.locator('[name="store_id"]').select_option(str(sid))
                            ref="UI-"+engine+"-"+uuid4().hex[:8]
                            form.locator('[name="supplier_invoice_no"]').fill(ref)
                            form.locator('[name="payment_type"]').select_option("CREDIT")
                            form.locator(".pi-it").select_option(str(items[engine]))
                            expect(form.locator(".pi-un")).to_have_value(str(unit))
                            record("PurchaseInvoices","purchase auto unit from SQL master","admin",str(unit),form.locator(".pi-un").input_value())
                            form.locator(".pi-qty").fill("3")
                            form.locator(".pi-pr").fill("12.3456")
                            click_request(page,form.locator('button[type="submit"]'),"POST","/api/purchasing/invoices")
                            expected=Decimal("3")*Decimal("12.3456")
                            inv=query("SELECT InvoiceId,NetTotalBase,StockTransId,JournalId,Status FROM dbo.PurchaseInvoices WHERE SupplierInvoiceNo=?",ref)
                            record("PurchaseInvoices","newPiForm count","buyer",1,len(inv))
                            iid,total,trans,journal,status=inv[0]
                            record("PurchaseInvoices","newPiForm total","buyer",expected,total)
                            record("PurchaseInvoices","posting status","buyer","POSTED",status)
                            assert trans and journal
                            record("PurchaseInvoices","journal balance","buyer",[(expected,expected)],query("SELECT SUM(DebitBase),SUM(CreditBase) FROM dbo.JournalLines WHERE JournalId=?",journal))
                            record("PurchaseInvoices","WAC quantity and carrying value","buyer",[(Decimal("12.3456"),Decimal("3"),expected)],query("SELECT AvgCostBase,TotalQtyOnHand,CarryingValueBase FROM dbo.ItemCosts WHERE ItemId=?",items[engine]))
                            click_request(page,page.locator(f'.pi-view-btn[data-id="{iid}"]'),"GET",f"/api/purchasing/invoices/{iid}")
                            expect(page.locator("#piDetailSupplierRef")).to_have_text(ref)
                            record("PurchaseInvoices","pi-view-btn","buyer",True,True)
                            record("PurchaseInvoices","page errors","buyer",[],errors)
                        finally:ctx.close()
                        ctx,page,errors=login("admin")
                        try:
                            nav(page,"SalesInvoices")
                            page.locator("#addSiBtn").click()
                            form=page.locator("#newSiForm")
                            form.locator('[name="customer_id"]').select_option(str(customers[engine]))
                            form.locator('[name="store_id"]').select_option(str(sid))
                            form.locator('[name="payment_type"]').select_option("CREDIT")
                            form.locator('[name="currency_id"]').select_option(str(usd))
                            expect(form.locator("#siRate")).to_have_value("1600")
                            form.locator(".si-it").select_option(str(items[engine]))
                            form.locator(".si-un").select_option(str(unit))
                            expect(form.locator(".si-pr")).to_have_value("2")
                            # V191-04: delay authentic quote A while selecting B; no
                            # synthetic financial values, only controlled network ordering.
                            held_quotes=[]
                            observed_quotes=[]
                            def hold_quote(route):
                                from urllib.parse import urlparse,parse_qs
                                args=parse_qs(urlparse(route.request.url).query)
                                observed_quotes.append(args.get("item_id"))
                                if args.get("item_id")==[str(items[engine])]:
                                    # Record interception before any nested network call.
                                    held_quotes.append(route)
                                else:
                                    route.continue_()
                            other=items["firefox" if engine=="chromium" else "chromium"]
                            form.locator(".si-it").select_option(str(other))
                            expect(form.locator(".si-pr")).to_have_value("2")
                            page.route("**/api/sales/prices/resolve?**",hold_quote)
                            form.locator(".si-it").select_option(str(items[engine]))
                            expect(form.locator(".si-it")).to_have_value(str(items[engine]))
                            deadline=time.monotonic()+10
                            while not held_quotes and time.monotonic()<deadline:
                                page.wait_for_timeout(50)
                            assert held_quotes,("no matching authentic quote intercepted",engine,observed_quotes,
                                form.locator(".si-pr").get_attribute("data-price-state"))
                            # Obtain genuine SQL response(s), withholding delivery to the browser.
                            captured=[]
                            for held in held_quotes:
                                actual=held.fetch()
                                assert actual.status==200,actual.text()[:300]
                                assert Decimal(str(actual.json()["sale_price_foreign"]))==Decimal("2"),actual.json()
                                captured.append((held,actual))
                            form.locator(".si-pr").fill("2.125")
                            for old_quote,old_response in captured:
                                old_quote.fulfill(response=old_response)
                            expect(form.locator(".si-pr")).to_have_value("2.125")
                            page.wait_for_timeout(350)
                            record("SalesInvoices","V191-04 delayed quote preserves manual input","admin","2.125",form.locator(".si-pr").input_value())
                            page.unroute("**/api/sales/prices/resolve?**",hold_quote)
                            form.locator(".si-it").select_option(str(other))
                            expect(form.locator(".si-pr")).to_have_value("2")
                            form.locator(".si-it").select_option(str(items[engine]))
                            expect(form.locator(".si-pr")).to_have_value("2")
                            # Actual Escape on a dirty form must open only the
                            # discard confirmation; cancellation retains the line.
                            form.locator(".si-qty").fill("2")
                            page.keyboard.press("Escape")
                            discard=page.locator(".erp-glass-backdrop.open").filter(has_text="مدخلات لم تُحفظ")
                            expect(discard).to_be_visible()
                            page.keyboard.press("Escape")
                            expect(discard).to_have_count(0)
                            record("SalesInvoices","V191-05 Escape retains dirty row","admin","2",form.locator(".si-qty").input_value())
                            form.locator(".si-qty").fill("1")
                            if engine=="chromium":
                                # Reproduce the exact missing configuration through the real UI.
                                before=query("SELECT COUNT(*) FROM dbo.Transactions")
                                before_journals=query("SELECT COUNT(*) FROM dbo.JournalHeaders")
                                rejected=click_request(page,form.locator('button[type="submit"]'),"POST","/api/sales/invoices",400)
                                detail=rejected.json().get("detail","")
                                assert "مركز تكلفة" in detail,detail
                                record("SalesInvoices","missing required cost centre rollback","admin",before,query("SELECT COUNT(*) FROM dbo.Transactions"))
                                record("SalesInvoices","missing centre journal rollback","admin",before_journals,query("SELECT COUNT(*) FROM dbo.JournalHeaders"))
                                record("SalesInvoices","missing centre preserves quoted price","admin","2",form.locator(".si-pr").input_value())
                                # Configure only the isolated lab via the existing authenticated API.
                                with TestClient(app) as fixture:
                                    login_response=fixture.post("/api/auth/login",json={"username":"admin","password":admin_password})
                                    assert login_response.status_code==200,login_response.status_code
                                    headers={"X-CSRF-Token":fixture.cookies.get("csrf_token","")}
                                    cc_response=fixture.post("/api/accounting/cost-centers",json=dict(center_name="Browser lab sales",center_code="UILABCC",branch_id=branch_id),headers=headers)
                                    assert cc_response.status_code==200,cc_response.text
                                print("PASS SQL V191-01 missing-centre cause and rollback; configured isolated lab",flush=True)
                            click_request(page,form.locator('button[type="submit"]'),"POST","/api/sales/invoices")
                            invoice=query("SELECT InvoiceId,ExchangeRate,NetTotalForeign,NetTotalBase,JournalId,TotalCogsBase FROM dbo.SalesInvoices WHERE CustomerId=?",customers[engine])
                            record("SalesInvoices","V191-01 document count","admin",1,len(invoice))
                            invoice_id,rate,foreign,net,journal,cogs=invoice[0]
                            record("SalesInvoices","V191-01 currency totals","admin",(Decimal("1600"),Decimal("2"),Decimal("3200")),(rate,foreign,net))
                            record("SalesInvoices","V191-01 line totals","admin",[(Decimal("2"),Decimal("2"),Decimal("3200"))],
                                   query("SELECT UnitPriceForeign,LineTotalForeign,LineTotalBase FROM dbo.SalesInvoiceLines WHERE InvoiceId=?",invoice_id))
                            record("SalesInvoices","V191-01 journal","admin",[(net+cogs,net+cogs)],
                                   query("SELECT SUM(DebitBase),SUM(CreditBase) FROM dbo.JournalLines WHERE JournalId=?",journal))
                            record("SalesInvoices","page errors","admin",[],errors)
                            nav(page,"Customers")
                            row=page.locator(f'.edit-cus-btn[data-id="{customers[engine]}"]')
                            row.click()
                            dialog=page.locator('form').filter(has=page.locator('input[name="email"]'))
                            expect(dialog.locator('input[name="email"]')).to_have_value(engine+"@example.invalid")
                            phone=dialog.locator('input[name="phone"]')
                            phone.fill("003")
                            expect(phone).to_have_value("003")
                            response=click_request(page,dialog.locator('button[type="submit"]'),"PUT",f"/api/sales/customers/{customers[engine]}")
                            sent=response.request.post_data_json
                            assert sent.get("phone")=="003",("browser sent wrong phone",engine,sent)
                            assert "email" not in sent,("unchanged field was sent",engine,sent)
                            saved=response.json()["item"]
                            assert saved["phone"]=="003" and saved["email"]==engine+"@example.invalid",("HTTP returned wrong persisted data",engine,saved["phone"],saved["email"])
                            expect(dialog).to_have_count(0)
                            record("Customers","V191-03 phone edit preserves email","admin",[("003",engine+"@example.invalid")],
                                   query("SELECT Phone,Email FROM dbo.Customers WHERE CustomerId=?",customers[engine]))
                            nav(page,"Reports")
                            page.locator('[data-tab="ItemMovement"]').click()
                            page.locator("#imItem").select_option(str(report_item))
                            page.locator("#imStore").select_option(str(report_sid))
                            page.locator("#imFrom").fill(today)
                            page.locator("#imTo").fill(today)
                            with page.expect_popup() as opened:
                                page.locator("#imPrint").click()
                            popup=opened.value
                            try:
                                expect(popup.locator("tbody tr")).to_have_count(10001,timeout=60000)
                                record("Reports","V191-06 complete printed rows","admin",10001,popup.locator("tbody tr").count())
                            finally:
                                popup.close()
                            nav(page,"AuditLog")
                            expect(page.locator("#afEntity option[value='V191AuditFixture']")).to_have_count(1)
                            page.locator("#afEntity").select_option(audit_entity)
                            page.locator("#afApplyBtn").click()
                            expect(page.locator("#auditTableBody tr")).to_have_count(40)
                            with page.expect_popup() as audit_opened:
                                page.locator("#auditPrintBtn").click()
                            audit_popup=audit_opened.value
                            try:
                                expect(audit_popup.locator("tbody tr")).to_have_count(501,timeout=60000)
                                ids=audit_popup.locator("tbody tr td:first-child").all_text_contents()
                                record("AuditLog","complete printed audit IDs","admin",audit_expected,[int(i) for i in ids])
                            finally:
                                audit_popup.close()
                            # Delay an authentic old filtered response. Newer response wins.
                            held=[]
                            def delay_old(route):
                                from urllib.parse import urlparse,parse_qs
                                args=parse_qs(urlparse(route.request.url).query)
                                if args.get("entity_name")==[audit_entity] and "complete" not in args:
                                    held.append((route,route.fetch()))
                                else:
                                    route.continue_()
                            page.route("**/api/audit/logs?**",delay_old)
                            page.locator("#afApplyBtn").click()
                            for _ in range(40):
                                if held: break
                                page.wait_for_timeout(50)
                            assert len(held)==1,("old audit request not intercepted",engine)
                            page.locator("#afEntity").select_option("V191OtherFixture")
                            page.locator("#afApplyBtn").click()
                            expect(page.locator("#auditTableBody")).to_contain_text("Other fixture")
                            old_route,old_result=held.pop()
                            old_route.fulfill(response=old_result)
                            page.wait_for_timeout(250)
                            record("AuditLog","V191-11 older authentic response ignored","admin",1,page.locator("#auditTableBody tr").count())
                            expect(page.locator("#auditTableBody")).to_contain_text("Other fixture")
                            # A delayed result must also be harmless after navigating away.
                            page.locator("#afEntity").select_option(audit_entity)
                            page.locator("#afApplyBtn").click()
                            for _ in range(40):
                                if held: break
                                page.wait_for_timeout(50)
                            assert len(held)==1
                            nav(page,"Units")
                            expect(page.locator("#addUnitBtn")).to_be_visible()
                            old_route,old_result=held.pop()
                            old_route.fulfill(response=old_result)
                            page.wait_for_timeout(250)
                            expect(page.locator("#addUnitBtn")).to_be_visible()
                            record("AuditLog","V191-11 no JS errors after navigation","admin",[],errors)
                            page.unroute("**/api/audit/logs?**",delay_old)
                            # Actual browser input-event normalization contract:
                            # text and identifiers remain literal; explicit numeric controls normalize.
                            values=page.evaluate("""() => {
                              const test=(tag,type,mode,value)=>{
                                const el=document.createElement(tag);
                                if(tag==='input') el.type=type;
                                if(mode) el.setAttribute('inputmode',mode);
                                document.body.appendChild(el); el.value=value;
                                el.dispatchEvent(new Event('input',{bubbles:true}));
                                const out=el.value; el.remove(); return out;
                              };
                              return [test('input','text','','صنف ١٢٬٣٤'),
                                test('input','text','','٠٠١۲۳'),
                                test('textarea','','','ملاحظة ١٢٬٣٤'),
                                test('input','tel','','٠٠١۲۳'),
                                test('input','text','decimal','١٬٢٣٤٫٥'),
                                test('input','text','decimal','١٢٬٣٤'),
                                test('input','text','numeric','۰۰۱۲۳')];
                            }""")
                            record("ErpInputPro","V191-07 semantic input normalization","admin",
                                   ["صنف ١٢٬٣٤","٠٠١۲۳","ملاحظة ١٢٬٣٤","٠٠١۲۳","1234.5","١٢٬٣٤","00123"],values)
                            # V191-02: the real SQL write commits, but both response and
                            # first status lookup are lost. Reload then recover, without POST.
                            nav(page,"Transactions")
                            page.locator("#newTxBtn").click()
                            tx=page.locator("#txForm")
                            tx.locator("#txTo").select_option(str(sid))
                            tx.locator("#txOrdered").fill("V191-RECOVERY-"+engine)
                            tx.locator('[data-ctab="lines"]').click()
                            tx.locator(".ln-item").select_option(str(replay_item))
                            tx.locator(".ln-unit").select_option(str(unit))
                            tx.locator(".ln-qty").fill("1")
                            before_tx=query("SELECT COUNT(*) FROM dbo.Transactions")[0][0]
                            before_balance=query("SELECT Quantity FROM dbo.StockBalances WHERE StoreId=? AND ItemId=?",sid,replay_item)[0][0]
                            committed=[]
                            def lose_response(route):
                                if route.request.method!="POST":
                                    route.continue_()
                                    return
                                real=route.fetch()
                                assert real.status==200,real.text()[:500]
                                committed.append((route.request.post_data_json["request_id"],real.json()["item"]["trans_id"]))
                                route.abort("failed")
                            def lose_status(route): route.abort("failed")
                            page.route("**/api/ops/transactions",lose_response)
                            page.route("**/api/ops/transaction-requests/**",lose_status)
                            tx.locator('button[type="submit"]').click()
                            expect(page.locator("#opsModalAlert")).to_contain_text("غير مؤكدة",timeout=20000)
                            assert len(committed)==1,committed
                            recovery_id,trans_id=committed[0]
                            record("Transactions","V191-02 committed despite lost response","admin",before_tx+1,query("SELECT COUNT(*) FROM dbo.Transactions")[0][0])
                            pending=page.evaluate("JSON.parse(sessionStorage.getItem('moit.tx.pending.v191.'+String("+str(admin_id)+")))")
                            assert pending=={"request_id":recovery_id,"operation":"create","trans_id":None},pending
                            page.unroute("**/api/ops/transactions",lose_response)
                            page.unroute("**/api/ops/transaction-requests/**",lose_status)
                            page.reload()
                            expect(page.locator("#userHandle")).to_have_text("@admin")
                            nav(page,"Transactions")
                            expect(page.locator("#txRecoverBtn")).to_be_visible()
                            # A new composer cannot bypass the unresolved identity.
                            page.locator("#newTxBtn").click()
                            expect(page.locator("#txForm")).to_have_count(0)
                            click_request(page,page.locator("#txRecoverBtn"),"GET",f"/api/ops/transaction-requests/{recovery_id}")
                            expect(page.locator("#opsModalBackdrop.open h3")).to_contain_text("تفاصيل السند")
                            record("Transactions","V191-02 reload recovery no second write","admin",before_tx+1,query("SELECT COUNT(*) FROM dbo.Transactions")[0][0])
                            record("Transactions","V191-02 exact balance after recovery","admin",before_balance+Decimal("1"),query("SELECT Quantity FROM dbo.StockBalances WHERE StoreId=? AND ItemId=?",sid,replay_item)[0][0])
                            assert page.evaluate("sessionStorage.getItem('moit.tx.pending.v191.'+String("+str(admin_id)+"))") is None
                            page.locator("#opsModalClose").click()
                            # Duplicate is a deliberate new POST, never PUT /null.
                            page.locator(f'.dup-tx[data-id="{trans_id}"]').click()
                            duplicate=page.locator("#txForm")
                            expect(duplicate).to_be_visible()
                            response=click_request(page,duplicate.locator('button[type="submit"]'),"POST","/api/ops/transactions")
                            assert response.json()["item"]["trans_id"]!=trans_id
                            record("Transactions","duplicate creates distinct document","admin",before_tx+2,query("SELECT COUNT(*) FROM dbo.Transactions")[0][0])
                            record("Transactions","duplicate adds one unit","admin",before_balance+Decimal("2"),query("SELECT Quantity FROM dbo.StockBalances WHERE StoreId=? AND ItemId=?",sid,replay_item)[0][0])
                            record("Transactions","recovery page errors","admin",[],errors)
                            # V191-09: check ledger-backed revenue and COGS with independent
                            # SQL rather than comparing two API views of the same service.
                            kpi_query={"year":int(today[:4]),"branch_id":branch_id}
                            kpi=page.request.get(base+"/api/kpi/executive",params=kpi_query)
                            assert kpi.status==200,kpi.text()[:500]
                            dash=kpi.json()
                            scope=dash["scope"]
                            assert scope["branch_id"]==branch_id and scope["position_branch_scope"]=="ALL"
                            assert scope["position_as_of"]==today
                            revenue,cogs=query("""SELECT
                                COALESCE(SUM(CASE WHEN A.AccountCode='4101' THEN L.CreditBase-L.DebitBase ELSE 0 END),0),
                                COALESCE(SUM(CASE WHEN A.AccountCode='5101' THEN L.DebitBase-L.CreditBase ELSE 0 END),0)
                                FROM dbo.JournalLines L JOIN dbo.JournalHeaders H ON H.JournalId=L.JournalId
                                JOIN dbo.ChartOfAccounts A ON A.AccountId=L.AccountId
                                WHERE H.BranchId=? AND H.JournalDate>=? AND H.JournalDate<=?
                                AND H.Status IN ('POSTED','REVERSED')""",branch_id,today[:4]+"-01-01",today[:4]+"-12-31")[0]
                            record("ExecutiveKPIs","V191-09 independent SQL revenue","admin",revenue,Decimal(str(dash["kpis"]["total_revenue"])))
                            record("ExecutiveKPIs","V191-09 independent SQL COGS","admin",cogs,Decimal(str(dash["kpis"]["total_cogs"])))
                            record("ExecutiveKPIs","V191-09 independent SQL gross profit","admin",revenue-cogs,Decimal(str(dash["kpis"]["gross_profit"])))
                            current_all=page.request.get(base+"/api/kpi/executive",params={"year":int(today[:4])}).json()
                            for field in ("total_liquidity_base","inventory_valuation_base","total_ar_base","total_ap_base"):
                                assert current_all["kpis"][field]==dash["kpis"][field],field
                            nav(page,"ExecutiveKPIs")
                            expect(page.locator("#kpiScope")).to_contain_text("جميع الفروع")
                            page.locator("#kpiBrSel").select_option(str(branch_id))
                            page.locator("#kpiRunBtn").click()
                            expect(page.locator("#kpiScope")).to_contain_text("الفرع المحدد")
                            record("ExecutiveKPIs","scope clearly distinguishes current and selected period","admin",True,True)
                            record("ExecutiveKPIs","page errors","admin",[],errors)
                            # G3 real SQL UI, one dedicated item per browser.
                            from unittest.mock import patch
                            import os
                            g3id=master.create_item("G3 browser "+engine,cat,unit,1)["item_id"]
                            g3code=query("SELECT ItemCode FROM dbo.Items WHERE ItemId=?",g3id)[0][0]
                            def g3post(path,payload):
                                r=page.request.post(base+path,data=payload)
                                assert r.status==200,(path,r.status,r.text()[:800])
                                return r.json()
                            g3post("/api/purchasing/invoices",dict(request_id=str(uuid4()),supplier_id=supplier,
                                store_id=sid,invoice_date=today,payment_type="CREDIT",
                                lines=[dict(item_id=g3id,unit_id=unit,quantity=5,unit_price_foreign=10)]))
                            soon=(date.today()+timedelta(days=5)).isoformat()
                            later=(date.today()+timedelta(days=60)).isoformat()
                            lotpath="/api/kpi/inventory-insight/lots"
                            count=g3post(lotpath+"/count",dict(request_id=str(uuid4()),item_code=g3code,store_id=sid,
                                evidence_ref="G3 isolated browser physical count",lines=[
                                dict(batch_code="EARLY",expiry_date=soon,quantity="2"),
                                dict(batch_code="LATER",expiry_date=later,quantity="3")]))
                            with patch.dict(os.environ,{"MOIT_LIVE_LOT_PILOT":"1"}):
                                g3post(lotpath+"/activate",dict(item_code=g3code,store_id=sid,count_id=count["count_id"]))
                            g3post("/api/sales/prices",dict(item_id=g3id,unit_id=unit,sale_price_base=15))
                            page.locator("#kpiInsightOpen").click()
                            form=page.locator("#kpiInsightForm")
                            form.locator('[name="item_code"]').fill(g3code)
                            form.locator('[name="store_id"]').select_option(str(sid))
                            form.locator('[name="date_from"]').fill(today)
                            form.locator('[name="date_to"]').fill(today)
                            click_request(page,form.locator('button[type="submit"]'),"GET","/api/kpi/inventory-insight")
                            expect(page.locator("#kpiInsightResult")).to_contain_text("G3 browser "+engine)
                            # Record the actual inventory controls rather than inferring visibility from markup.
                            for selector in ("#kpiFefoQty","#kpiLotsPreview","#kpiLiveLots","#kpiLotEvidence",
                                             "#kpiCountAdd","#kpiCountSave","#kpiRuleMin","#kpiRuleTarget",
                                             "#kpiRuleEnabled","#kpiRuleSave"):
                                expect(page.locator(selector)).to_be_visible()
                            count_lines=page.locator("#kpiInsightResult input[aria-label='التشغيل']")
                            expect(count_lines).to_have_count(1)
                            page.locator("#kpiCountAdd").click()
                            expect(count_lines).to_have_count(2)
                            added=count_lines.last.locator("xpath=ancestor::tr")
                            expect(added.locator("input")).to_have_count(3)
                            added.locator("button").click()
                            expect(count_lines).to_have_count(1)
                            record("ExecutiveKPIs","inventory rule and count controls, add/remove lot without posting","admin",True,True)
                            click_request(page,page.locator("#kpiLiveLots"),"GET",lotpath+"/live")
                            expect(page.locator("#kpiLotsResult")).to_contain_text("EARLY")
                            expect(page.locator("#kpiLotsResult")).to_contain_text("LATER")
                            click_request(page,page.locator("#kpiExpiryAlerts"),"GET",lotpath+"/expiry-alerts")
                            expect(page.locator("#kpiReorderResult")).to_contain_text("G3 browser "+engine)
                            expect(page.locator("#kpiReorderResult")).to_contain_text("قرب الانتهاء")
                            page.locator("#kpiReorderResult").scroll_into_view_if_needed()
                            page.screenshot(path=str(Path(output).parent/("g3-"+engine+"-expiry.png")),full_page=False)
                            page.locator("#kpiPortfolioMode").select_option("idle")
                            click_request(page,page.locator("#kpiPortfolio"),"GET","/api/kpi/inventory-insight/portfolio")
                            expect(page.locator("#kpiReorderResult")).to_contain_text("G3 browser "+engine)
                            click_request(page,page.locator("#kpiLedgerTurnover"),"GET","/api/kpi/inventory-insight/ledger-turnover")
                            expect(page.locator("#kpiReorderResult")).to_contain_text("دوران المخزون المالي")
                            page.locator("#kpiReorderResult").scroll_into_view_if_needed()
                            page.screenshot(path=str(Path(output).parent/("g3-"+engine+"-turnover.png")),full_page=False)
                            record("ExecutiveKPIs","G3 live lots expiry portfolio turnover UI","admin",True,True)
                            # Real purchase UI writes physical lots, then validate independent SQL.
                            nav(page,"PurchaseInvoices")
                            page.locator("#addPiBtn").click()
                            form=page.locator("#newPiForm")
                            form.locator('[name="supplier_id"]').select_option(str(supplier))
                            form.locator('[name="store_id"]').select_option(str(sid))
                            form.locator(".pi-it").select_option(str(g3id))
                            expect(form.locator(".pi-un")).to_have_value(str(unit))
                            record("PurchaseInvoices","G3 purchase auto unit from SQL master","admin",str(unit),form.locator(".pi-un").input_value())
                            form.locator(".pi-qty").fill("1")
                            form.locator(".pi-pr").fill("10")
                            form.locator("details").filter(has_text="تشغيلات التوريد").locator("summary").click()
                            form.locator("#piLotAdd").click()
                            row=form.locator("#piLotRows tr")
                            row.locator("select").select_option(str(g3id))
                            row.locator('input[aria-label="رمز التشغيل"]').fill("NEW")
                            row.locator('input[aria-label="الصلاحية"]').fill(later)
                            row.locator('input[aria-label="الكمية الأساسية"]').fill("1")
                            row.scroll_into_view_if_needed()
                            box=form.locator("xpath=ancestor::div[contains(concat(' ',normalize-space(@class),' '),' erp-glass-modal ')][1]")
                            assert box.bounding_box()["width"]>=900,("purchase dialog constrained by legacy CSS",box.bounding_box())
                            page.screenshot(path=str(Path(output).parent/("g3-"+engine+"-purchase.png")),full_page=False)
                            click_request(page,form.locator('button[type="submit"]'),"POST","/api/purchasing/invoices")
                            record("PurchaseInvoices","G3 actual physical lot receipt","admin",[(Decimal("1"),)],
                                query("""SELECT B.Quantity FROM dbo.InventoryLotBalances B
                                JOIN dbo.InventoryLiveLots L ON L.LotId=B.LotId
                                WHERE B.StoreId=? AND B.ItemId=? AND L.BatchCode=N'NEW'""",sid,g3id))
                            # Annual template is read-only and actual quantities stay blank.
                            # Only the first browser creates a session because year/store is unique.
                            if engine=="chromium":
                                annual=g3post("/api/ops/annual-inventory",dict(inventory_year=int(today[:4]),
                                    store_id=sid,inventory_date=today))["item"]
                                nav(page,"AnnualInventory")
                                page.locator('.open-inv[data-id="'+str(annual["inventory_id"])+'"]').click()
                                panel=page.locator("#invLotPanel")
                                expect(panel).to_be_visible()
                                expect(panel.locator("#invLotRows")).to_be_visible(timeout=15000)
                                expect(panel.locator("#invLotRows tr")).to_have_count(3)
                                actuals=panel.locator('input[aria-label="الكمية الفعلية"]')
                                record("AnnualInventory","G3 actual quantity not prefilled","admin",["","",""],
                                    [actuals.nth(i).input_value() for i in range(3)])
                                panel.scroll_into_view_if_needed()
                                page.screenshot(path=str(Path(output).parent/"g3-chromium-annual.png"),full_page=False)
                                page.locator("#opsModalClose").click()
                            record("G3","new UI page errors","admin",[],errors)

                            # V191-05: 100 actual rows through the invoice composer.
                            # No posting here; the test exercises intentional discard,
                            # cancellation and exact draft retention.
                            nav(page,"SalesInvoices")
                            page.locator("#addSiBtn").click()
                            long_form=page.locator("#newSiForm")
                            expect(long_form).to_be_visible()
                            for n in range(99):
                                long_form.locator("#siAddLnBtn").click()
                            expect(long_form.locator("#siLinesBody tr")).to_have_count(100)
                            for index,value in ((0,"3"),(49,"17"),(99,"29")):
                                long_form.locator(".si-qty").nth(index).fill(value)
                            page.keyboard.press("Escape")
                            guard=page.locator(".erp-glass-backdrop.open").filter(has_text="مدخلات لم تُحفظ")
                            expect(guard).to_be_visible()
                            page.keyboard.press("Escape")
                            expect(guard).to_have_count(0)
                            record("SalesInvoices","V191-05 100-row draft retained","admin",100,long_form.locator("#siLinesBody tr").count())
                            record("SalesInvoices","V191-05 first middle last quantities retained","admin",["3","17","29"],
                                   [long_form.locator(".si-qty").nth(i).input_value() for i in (0,49,99)])
                            page.keyboard.press("Escape")
                            expect(guard).to_be_visible()
                            guard.get_by_text("تجاهل وإغلاق",exact=True).click()
                            expect(long_form).to_have_count(0)
                            record("SalesInvoices","V191-05 intentional discard closes form","admin",0,long_form.count())
                        finally:ctx.close()
                    finally:browser.close()
        finally:
            svc.should_exit=True
            th.join(timeout=15)
            Path(output).write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8")
        assert {r["engine"] for r in rows}=={"chromium","firefox"}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--server",required=True)
    p.add_argument("--output",required=True)
    a=p.parse_args()
    run(a.server,a.output)
