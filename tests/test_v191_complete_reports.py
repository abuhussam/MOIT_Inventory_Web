"""V191-06: 10,001 report records, complete output and global totals."""
import datetime as dt
import io
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app

class CompleteReportsTests(unittest.TestCase):
    def test_10001_rows_page_complete_and_excel(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=DemoDataStore()
            app=create_app(AppSettings(mode="demo"),store,SecurityStateStore(Path(tmp)/"state.json"))
            today=dt.date.today().isoformat()
            prior=(dt.date.today()-dt.timedelta(days=1)).isoformat()
            def row(i,day):
                return dict(trans_id=i,trans_no=f"REPORT-{i}",trans_type="IN",trans_date=day,
                            from_store_id=None,to_store_id=2,ordered_by="",notes="",created_by=1,
                            is_cancelled=False,is_oil_change=False,lines=[dict(item_id=1,unit_id=1,
                            quantity=1,base_quantity=1,conversion_factor=1)])
            # Synthetic reporting fixtures, not a test of financial posting.
            store.transactions=[row(1,prior)]+[row(i,today) for i in range(2,10003)]
            params={"date_from":today,"date_to":today,"store_id":2}
            with TestClient(app) as c:
                self.assertEqual(c.post("/api/auth/login",json={"username":"admin","password":"Admin@2026"}).status_code,200)
                for path,kind,extra in (("transactions-summary","TransactionsSummary",{}),
                                        ("item-movement","ItemMovement",{"item_id":1})):
                    query={**params,**extra}
                    first=c.get("/api/reports/"+path,params={**query,"page":1,"page_size":10000})
                    self.assertEqual(first.status_code,200,first.text[:300])
                    self.assertEqual(first.json()["total_count"],10001)
                    self.assertEqual(len(first.json()["rows"]),10000)
                    second=c.get("/api/reports/"+path,params={**query,"page":2,"page_size":10000}).json()
                    self.assertEqual(second["total_count"],10001)
                    self.assertEqual(len(second["rows"]),1)
                    full=c.get("/api/reports/"+path,params={**query,"complete":True})
                    self.assertEqual(full.status_code,200,full.text[:300])
                    self.assertEqual(full.json()["rows"],first.json()["rows"]+second["rows"])
                    if kind=="ItemMovement":
                        for result in (first.json(),second,full.json()):
                            self.assertEqual(result["opening_balance"],1)
                            self.assertEqual(result["closing_balance"],10002)
                    excel=c.get("/api/reports/export-excel/"+kind,params=query)
                    self.assertEqual(excel.status_code,200,excel.text[:100] if excel.status_code!=200 else "")
                    book=load_workbook(io.BytesIO(excel.content),read_only=True)
                    try:
                        self.assertEqual(sum(1 for _ in book.active.values),10002)
                    finally:
                        book.close()

    def test_summary360_exact_item_and_latest_movements(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=DemoDataStore()
            app=create_app(AppSettings(mode="demo"),store,SecurityStateStore(Path(tmp)/"state.json"))
            today=dt.date.today().isoformat()
            first=next(i for i in store.items if i["item_id"]==1)
            store.items.append(dict(first,item_id=999999,item_code="V191-SAME-NAME"))
            store.stock_balances={(2,1):25,(2,999999):999}
            store.transactions=[dict(trans_id=i,trans_no=f"RECENT-{i}",trans_type="IN",
                trans_date=today,from_store_id=None,to_store_id=2,ordered_by="",notes="",created_by=1,
                is_cancelled=False,is_oil_change=False,lines=[dict(item_id=1,unit_id=1,quantity=1,
                base_quantity=1,conversion_factor=1)]) for i in range(1,26)]
            with TestClient(app) as c:
                self.assertEqual(c.post("/api/auth/login",json={"username":"admin","password":"Admin@2026"}).status_code,200)
                res=c.get("/api/master/items/1/summary360")
                self.assertEqual(res.status_code,200,res.text[:200])
                data=res.json()
                self.assertEqual(data["total_balance"],25)
                self.assertEqual([r["trans_no"] for r in data["recent_movements"]],[f"RECENT-{i}" for i in range(25,20,-1)])
