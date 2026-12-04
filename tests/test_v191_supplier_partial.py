"""V191-03: omitted fields must not erase the supplier record."""
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app

class SupplierPartialUpdateTests(unittest.TestCase):
    def test_phone_update_preserves_fields_and_explicit_clear(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(settings=AppSettings(mode="demo"), store=DemoDataStore(),
                             security_state=SecurityStateStore(Path(tmp) / "state.json"))
            with TestClient(app) as client:
                self.assertEqual(client.post("/api/auth/login", json={"username":"admin","password":"Admin@2026"}).status_code, 200)
                headers = {"X-CSRF-Token": client.cookies.get("csrf_token", "")}
                created = client.post("/api/purchasing/suppliers", json={"supplier_name":"Phase1 test",
                    "email":"example@example.invalid","phone":"001","address":"Test address","tax_no":"0009"}, headers=headers)
                self.assertEqual(created.status_code, 200, created.text)
                original = created.json()["item"]
                cid = original["supplier_id"]
                url = f"/api/purchasing/suppliers/{cid}"
                changed = client.put(url, json={"phone":"002"}, headers=headers)
                self.assertEqual(changed.status_code, 200, changed.text)
                saved = next(x for x in client.get("/api/purchasing/suppliers").json()["items"] if x["supplier_id"]==cid)
                self.assertEqual(saved["phone"], "002")
                for key in ("supplier_name","email","address","tax_no","account_id","is_active"):
                    self.assertEqual(saved[key], original[key], key)
                cleared = client.put(url, json={"email":""}, headers=headers)
                self.assertEqual(cleared.status_code, 200, cleared.text)
                self.assertEqual(cleared.json()["item"]["email"], "")
                self.assertEqual(cleared.json()["item"]["phone"], "002")
                self.assertEqual(client.put(url, json={"supplier_name":""}, headers=headers).status_code,400)
