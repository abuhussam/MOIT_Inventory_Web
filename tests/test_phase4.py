"""Automated verification suite for MOIT Inventory Web — Phase 4 (Reports, Oil Due & Excel)."""
from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class TestPhase4ReportsAndExcel(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.state = SecurityStateStore(Path(self._tmp.name) / "state.json")
        self.store = DemoDataStore()
        self.cfg = AppSettings(mode="demo")
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.state)
        self.admin = TestClient(self.app)
        self.assertEqual(self.admin.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).status_code, 200)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_four_core_reports_endpoints(self) -> None:
        bal = self.admin.get("/api/reports/stock-balances?balance_filter=POSITIVE")
        self.assertEqual(bal.status_code, 200)
        self.assertGreater(bal.json()["total_count"], 0)

        summ = self.admin.get("/api/reports/transactions-summary?date_from=2026-01-01&date_to=2026-12-31")
        self.assertEqual(summ.status_code, 200)
        self.assertGreaterEqual(summ.json()["total_count"], 2)

        mov = self.admin.get("/api/reports/item-movement?item_id=1&date_from=2026-01-01&date_to=2026-12-31")
        self.assertEqual(mov.status_code, 200)
        self.assertIn("opening_balance", mov.json())
        self.assertGreaterEqual(len(mov.json()["rows"]), 1)

        oil = self.admin.get("/api/reports/vehicle-oil-due?threshold_km=500")
        self.assertEqual(oil.status_code, 200)
        self.assertGreaterEqual(oil.json()["total_count"], 2)

    def test_column_visibility_and_clean_rtl_excel_export(self) -> None:
        # Hide 'category_path' column for StockBalances and verify Excel respects it
        save_cols = self.admin.put("/api/reports/column-settings", json={
            "report_name": "StockBalances",
            "columns": {"store_path": True, "item_name": True, "category_path": False, "unit_name": True, "quantity": True},
        })
        self.assertEqual(save_cols.status_code, 200)

        xlsx_res = self.admin.get("/api/reports/export-excel/StockBalances")
        self.assertEqual(xlsx_res.status_code, 200)
        wb = load_workbook(io.BytesIO(xlsx_res.content))
        ws = wb.active
        self.assertTrue(ws.sheet_view.rightToLeft)
        headers = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
        self.assertIn("اسم الصنف", headers)
        self.assertNotIn("التصنيف", headers)  # Hidden column excluded!
        self.assertGreater(ws.max_row, 1)

    def test_print_header_and_signatories_persistence(self) -> None:
        put_res = self.admin.put("/api/reports/print-settings", json={
            "header": {"company_name": "وزارة الصناعة والتجارة — عدن", "system_name": "المخازن المطور", "address_line": "المعلا", "footer_text": "رسمي"},
            "signatories": [{"title": "المراجع", "person_name": "أ. محمد"}],
        })
        self.assertEqual(put_res.status_code, 200)
        got = self.admin.get("/api/reports/print-settings").json()
        self.assertEqual(got["header"]["company_name"], "وزارة الصناعة والتجارة — عدن")
        self.assertEqual(got["signatories"][0]["title"], "المراجع")


if __name__ == "__main__":
    unittest.main()
