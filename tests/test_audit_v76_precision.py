"""Regression tests for v7.6 Comprehensive UI, Tabs, and DB Read/Write Precision Audit."""

from __future__ import annotations

import base64
import math
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.validators import validate_date_range, validate_finite_number, validate_iso_date, validate_username


ROOT = Path(__file__).resolve().parent.parent


class TestAuditV76Precision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        resp = cls.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        assert resp.status_code == 200, resp.text
        tok = resp.json().get("token") or ""
        cls.headers = {"Authorization": f"Bearer {tok}"} if tok else {}

    def test_unit_validators(self):
        self.assertEqual(validate_iso_date("2026-05-15"), "2026-05-15")
        with self.assertRaises(ValueError):
            validate_iso_date("2026-99-99")
        with self.assertRaises(ValueError):
            validate_iso_date("not-a-date")
        with self.assertRaises(ValueError):
            validate_date_range("2026-12-31", "2026-01-01")
        with self.assertRaises(ValueError):
            validate_finite_number(float("nan"), "الكمية", strictly_positive=True)
        with self.assertRaises(ValueError):
            validate_finite_number(float("inf"), "الكمية", strictly_positive=True)
        with self.assertRaises(ValueError):
            validate_username("bad user")
        self.assertEqual(validate_username("clerk_01.test"), "clerk_01.test")

    def test_reject_invalid_dates_across_write_endpoints(self):
        # 1. Transaction invalid date
        r1 = self.client.post(
            "/api/ops/transactions",
            json={
                "trans_type": "IN",
                "to_store_id": 1,
                "trans_date": "2026-99-99",
                "lines": [{"item_id": 1, "unit_id": 1, "quantity": 1}],
            },
            headers=self.headers,
        )
        self.assertEqual(r1.status_code, 400, r1.text)

        # 2. Annual inventory invalid date
        r2 = self.client.post(
            "/api/ops/annual-inventory",
            json={"inventory_year": 2026, "store_id": 1, "inventory_date": "not-a-date"},
            headers=self.headers,
        )
        self.assertEqual(r2.status_code, 400, r2.text)

        # 3. Archive document invalid date
        b64_ok = base64.b64encode(b"%PDF-1.4\n%%EOF\n").decode()
        r3 = self.client.post(
            "/api/archive/documents",
            json={
                "title": "وثيقة اختبار تاريخ",
                "document_date": "9999-99-99",
                "folder_id": 1,
                "file_name": "test.pdf",
                "content_base64": b64_ok,
            },
            headers=self.headers,
        )
        self.assertEqual(r3.status_code, 400, r3.text)

    def test_reject_inverted_date_ranges_in_reports_and_audit(self):
        for url in [
            "/api/reports/transactions-summary?date_from=2026-12-31&date_to=2026-01-01",
            "/api/reports/item-movement?item_id=1&date_from=2026-12-31&date_to=2026-01-01",
            "/api/audit/logs?date_from=2026-12-31&date_to=2026-01-01",
        ]:
            r = self.client.get(url, headers=self.headers)
            self.assertEqual(r.status_code, 400, f"{url} -> {r.status_code}: {r.text}")
            self.assertIn("تاريخ البداية", r.text)

    def test_reject_negative_oil_meters_and_spaced_username(self):
        r_oil = self.client.post(
            "/api/ops/transactions",
            json={
                "trans_type": "OUT",
                "from_store_id": 1,
                "is_oil_change": True,
                "vehicle_id": 1,
                "current_meter": -10,
                "next_oil_change_meter": 100,
                "lines": [{"item_id": 1, "unit_id": 1, "quantity": 1}],
            },
            headers=self.headers,
        )
        self.assertIn(r_oil.status_code, (400, 422), r_oil.text)

        r_usr = self.client.post(
            "/api/master/users",
            json={"username": "bad user name", "full_name": "مستخدم", "password": "Password@1"},
            headers=self.headers,
        )
        self.assertEqual(r_usr.status_code, 400, r_usr.text)
        self.assertIn("اسم المستخدم", r_usr.text)

    def test_frontend_ui_polish_and_security_contracts(self):
        idx = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("dbo.Items", idx)
        self.assertNotIn("dbo.AuditLog", idx)
        self.assertNotIn("dbo.Transactions", idx)
        self.assertIn("dash-grid-2", idx)
        self.assertIn("?v=__ASSET_VERSION__", idx)
        self.assertNotIn("?v=7.5", idx)

        sw = (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("inv-sys-__ASSET_VERSION__", sw)

        app_js = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("window.withSubmitLock", app_js)

        css = (ROOT / "static" / "css" / "theme.css").read_text(encoding="utf-8")
        self.assertIn("v7.6 AUDIT & UI POLISH", css)
        self.assertIn(".dash-grid-2", css)
        self.assertIn("position: sticky;", css)


if __name__ == "__main__":
    unittest.main()
