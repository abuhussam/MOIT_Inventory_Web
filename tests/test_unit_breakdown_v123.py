"""Comprehensive v12.3 Multi-Unit Balance Breakdown & Inventory Calculator Tests."""
from __future__ import annotations

import io
import os
import unittest

from fastapi.testclient import TestClient
from openpyxl import load_workbook

os.environ["MOIT_INV_MODE"] = "demo"

from app.main import create_app
from app.unit_utils import format_unit_breakdown


class TestUnitBreakdownV123(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200, resp.text)
        csrf = self.client.cookies.get("csrf_token", "")
        self.headers = {"X-CSRF-Token": csrf} if csrf else {}

    def tearDown(self) -> None:
        self.client.close()

    def test_01_format_unit_breakdown_all_edge_cases(self) -> None:
        units = [
            {"unit_name": "حبة", "conversion_factor": 1.0, "is_default": True},
            {"unit_name": "شريط", "conversion_factor": 10.0, "is_default": False},
            {"unit_name": "باكت", "conversion_factor": 50.0, "is_default": False},
        ]
        self.assertEqual(format_unit_breakdown(65, units), "1 باكت + 1 شريط + 5 حبة")
        self.assertEqual(format_unit_breakdown(387, units), "7 باكت + 3 شريط + 7 حبة")
        self.assertEqual(format_unit_breakdown(100, units), "2 باكت")
        self.assertEqual(format_unit_breakdown(0, units), "0 حبة")
        self.assertEqual(format_unit_breakdown(12.5, units), "1 شريط + 2.5 حبة")
        self.assertEqual(format_unit_breakdown(-65, units), "- (1 باكت + 1 شريط + 5 حبة)")
        # Single-unit item
        single = [{"unit_name": "قطعة", "conversion_factor": 1.0, "is_default": True}]
        self.assertEqual(format_unit_breakdown(15, single), "15 قطعة")

    def test_02_stock_balances_api_and_excel_include_unit_breakdown(self) -> None:
        r = self.client.get("/api/reports/stock-balances")
        self.assertEqual(r.status_code, 200, r.text)
        rows = r.json().get("rows", [])
        self.assertGreater(len(rows), 0)
        for row in rows:
            self.assertIn("unit_breakdown", row)
            self.assertTrue(len(str(row["unit_breakdown"])) > 0)

        # Verify Excel export includes "التفصيل بالوحدات" column and RTL
        ex = self.client.get("/api/reports/export-excel/StockBalances")
        self.assertEqual(ex.status_code, 200, ex.text)
        wb = load_workbook(io.BytesIO(ex.content))
        try:
            ws = wb.active
            self.assertTrue(ws.views.sheetView[0].rightToLeft)
            headers = [str(ws.cell(row=1, column=c).value or "") for c in range(1, ws.max_column + 1)]
            self.assertIn("التفصيل بالوحدات", headers)
        finally:
            wb.close()

    def test_03_item_summary360_and_annual_inventory_include_breakdowns_and_units(self) -> None:
        # Item 1 in Demo has لتر (1) and جالون (4 لتر) (4)
        s360 = self.client.get("/api/master/items/1/summary360")
        self.assertEqual(s360.status_code, 200, s360.text)
        sj = s360.json()
        self.assertIn("total_breakdown", sj)
        self.assertTrue(len(sj["total_breakdown"]) > 0)
        for sb in sj.get("store_balances", []):
            self.assertIn("unit_breakdown", sb)

        # Item movement includes opening_breakdown & closing_breakdown
        mov = self.client.get("/api/reports/item-movement?item_id=1&date_from=2020-01-01&date_to=2030-01-01")
        self.assertEqual(mov.status_code, 200, mov.text)
        mj = mov.json()
        self.assertIn("opening_breakdown", mj)
        self.assertIn("closing_breakdown", mj)

        # Annual inventory session lines include units & system_breakdown
        sessions = self.client.get("/api/ops/annual-inventory").json().get("items", [])
        if sessions:
            sid = sessions[0]["inventory_id"]
            det = self.client.get(f"/api/ops/annual-inventory/{sid}")
            self.assertEqual(det.status_code, 200, det.text)
            lines = det.json().get("lines", [])
            self.assertGreater(len(lines), 0)
            for ln in lines:
                self.assertIn("system_breakdown", ln)
                self.assertIn("units", ln)


if __name__ == "__main__":
    unittest.main()
