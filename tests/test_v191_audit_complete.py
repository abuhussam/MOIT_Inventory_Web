"""Complete audit export must use the entire filtered result, not one page."""
import io
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app

class AuditCompleteTests(unittest.TestCase):
    def test_full_report_and_permission(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = DemoDataStore()
            app = create_app(AppSettings(mode="demo"),store,SecurityStateStore(Path(tmp)/"state.json"))
            for i in range(501):
                store.write_audit_log("V191AuditFixture",i+1,"ADD","Synthetic audit output",1)
            store.write_audit_log("OtherFixture",1,"EDIT","Not included",1)
            query = {"entity_name":"V191AuditFixture"}
            with TestClient(app) as c:
                self.assertEqual(c.post("/api/auth/login",json={"username":"admin","password":"Admin@2026"}).status_code,200)
                first = c.get("/api/audit/logs",params={**query,"page_size":500}).json()
                second = c.get("/api/audit/logs",params={**query,"page_size":500,"page":2}).json()
                full = c.get("/api/audit/logs",params={**query,"complete":True})
                self.assertEqual(full.status_code,200,full.text[:200])
                data = full.json()
                self.assertEqual(data["total_count"],501)
                self.assertEqual(data["rows"],first["rows"]+second["rows"])
                self.assertEqual(len({row["audit_id"] for row in data["rows"]}),501)
                self.assertEqual(data["kpis"]["creates"],501)
                res=c.get("/api/audit/export/excel",params=query)
                self.assertEqual(res.status_code,200)
                wb=load_workbook(io.BytesIO(res.content),read_only=True)
                try:
                    self.assertEqual([row[0] for row in list(wb.active.values)[3:]], [row["audit_id"] for row in data["rows"]])
                finally:
                    wb.close()
            store.permissions[2]["AuditLog"]={"can_view":True,"can_print":False}
            with TestClient(app) as c:
                self.assertEqual(c.post("/api/auth/login",json={"username":"store_clerk","password":"Clerk@2026"}).status_code,200)
                self.assertEqual(c.get("/api/audit/logs",params=query).status_code,200)
                self.assertEqual(c.get("/api/audit/logs",params={**query,"complete":True}).status_code,403)
                self.assertEqual(c.get("/api/audit/export/excel",params=query).status_code,403)
