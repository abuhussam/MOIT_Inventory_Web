"""V191 report export authorization must match filtered report read."""
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app

class ReportExportPermissionsTests(unittest.TestCase):
    def test_advanced_filters_cannot_bypass_read_permission_via_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=DemoDataStore()
            app=create_app(AppSettings(mode="demo"),store,SecurityStateStore(Path(tmp)/"state.json"))
            store.permissions[2]["Reports"]={"can_view":True,"can_print":True}
            store.permissions[2]["TransactionReportsAdvanced"]={"can_view":False}
            with TestClient(app) as client:
                self.assertEqual(client.post("/api/auth/login",json={"username":"store_clerk","password":"Clerk@2026"}).status_code,200)
                read="/api/reports/transactions-summary"
                export="/api/reports/export-excel/TransactionsSummary"
                for key,val in (("oil_only","true"),("vehicle_id","1"),("driver_id","1"),("sector_id","1"),("director_id","1"),("entity_id","1")):
                    self.assertEqual(client.get(read,params={key:val}).status_code,403,key)
                    self.assertEqual(client.get(export,params={key:val}).status_code,403,key)
                self.assertEqual(client.get(export).status_code,200)
                store.permissions[2]["TransactionReportsAdvanced"]={"can_view":True}
                self.assertEqual(client.get(read,params={"oil_only":"true"}).status_code,200)
                self.assertEqual(client.get(export,params={"oil_only":"true"}).status_code,200)
