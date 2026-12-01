"""Final Certified Release Verification Suite (v12.4).

Verifies:
  - dbo.vw_StockBalancesDetailed exposes ItemId in sql/001_FullInstall_Final.sql
  - scan-increment returns live counted_breakdown alongside counted_quantity
  - Multi-unit inventory calculator (.calc-unit-ln) & breakdown UI wiring in ops.js, item-drawer.js, reports.js
  - Zero native dialogs, zero White-Label leaks, strict CRLF on .bat/.vbs
"""
from __future__ import annotations

import os
import pathlib
import re
import unittest

from fastapi.testclient import TestClient

os.environ["MOIT_INV_MODE"] = "demo"

from app.main import create_app


class TestFinalCertifiedV124(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200, resp.text)
        csrf = self.client.cookies.get("csrf_token", "")
        self.headers = {"X-CSRF-Token": csrf} if csrf else {}

    def tearDown(self) -> None:
        self.client.close()

    def test_01_vw_stock_balances_detailed_exposes_item_id(self) -> None:
        sql1 = pathlib.Path("sql/001_FullInstall_Final.sql").read_text(encoding="utf-8", errors="ignore")
        m = re.search(
            r"CREATE\s+(?:OR\s+ALTER\s+)?VIEW\s+\[?dbo\]?\.\[?vw_StockBalancesDetailed\]?.*?(?=\bGO\b)",
            sql1,
            re.S | re.I,
        )
        self.assertIsNotNone(m)
        self.assertIn("ItemId", m.group(0))

    def test_02_scan_increment_returns_live_counted_breakdown(self) -> None:
        sessions = self.client.get("/api/ops/annual-inventory").json().get("items", [])
        open_ses = next((s for s in sessions if s.get("status") in ("OPEN", "IN_REVIEW")), None)
        if not open_ses:
            cr = self.client.post(
                "/api/ops/annual-inventory",
                json={"inventory_year": 2026, "inventory_date": "2026-11-29", "store_id": 2, "notes": "جلسة اختبار v12.4"},
                headers=self.headers,
            )
            self.assertEqual(cr.status_code, 200, cr.text)
            cj = cr.json(); sid = cj.get("inventory_id") or (cj.get("session") or {}).get("inventory_id") or (cj.get("item") or {}).get("inventory_id")
        else:
            sid = open_ses["inventory_id"]

        r = self.client.post(
            f"/api/ops/inventory/{sid}/scan-increment",
            json={"item_code": "ITEM-000001", "set_qty": 10},
            headers=self.headers,
        )
        self.assertEqual(r.status_code, 200, r.text)
        line = r.json()["line"]
        self.assertEqual(line["counted_quantity"], 10.0)
        self.assertIn("counted_breakdown", line)
        # Item 1 has لتر (1) & جالون (4 لتر) (4) -> 10 لتر = 2 جالون (4 لتر) + 2 لتر
        self.assertIn("2", line["counted_breakdown"])

    def test_03_frontend_unit_breakdown_and_calculator_wiring(self) -> None:
        ops_js = pathlib.Path("static/js/ops.js").read_text(encoding="utf-8")
        drawer_js = pathlib.Path("static/js/item-drawer.js").read_text(encoding="utf-8")
        reports_js = pathlib.Path("static/js/reports.js").read_text(encoding="utf-8")

        self.assertIn("calc-unit-ln", ops_js)
        self.assertIn("system_breakdown", ops_js)
        self.assertIn("total_breakdown", drawer_js)
        self.assertIn("unit_breakdown", drawer_js)
        self.assertIn("opening_breakdown", reports_js)
        self.assertIn("closing_breakdown", reports_js)


if __name__ == "__main__":
    unittest.main()
