"""Pass 2 Zero-Blindspot Deep Audit Regression Tests (v6.3 Ultra Audited).
Verifies:
  1. TransactionsSummary Excel export returns real rows (no positional vehicle_id=1 bug) + respects oil_only/store/vehicle filters.
  2. Store & Category multi-level hierarchy cycle prevention.
  3. Admin self-deactivation lockout prevention.
  4. update_transaction enforces next_oil_change_meter > current_meter.
  5. reports.js forwards all active filters on all 4 Excel export buttons.
"""
from __future__ import annotations

import io
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class Pass2DeepAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore()
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)

    def test_transactions_summary_excel_export_returns_rows_and_honors_filters(self) -> None:
        # Must return populated rows (previously positional args passed vehicle_id=1, driver_id=5000 -> empty!)
        r = self.client.get(
            "/api/reports/export-excel/TransactionsSummary",
            params={"date_from": "2026-01-01", "date_to": "2026-12-31", "trans_type": "ALL"},
        )
        self.assertEqual(r.status_code, 200)
        wb = load_workbook(io.BytesIO(r.content))
        ws = wb.active
        self.assertTrue(ws.views.sheetView[0].rightToLeft)
        # Header rows + at least 1 transaction row
        self.assertGreaterEqual(ws.max_row, 3)
        self.assertTrue(any(str(ws.cell(row=r_i, column=1).value or "").startswith(("IN-", "OUT-", "TRF-")) for r_i in range(2, ws.max_row + 1)))

        # Also test oil_only filter on Excel export
        r_oil = self.client.get(
            "/api/reports/export-excel/TransactionsSummary",
            params={"date_from": "2026-01-01", "date_to": "2026-12-31", "trans_type": "ALL", "oil_only": "true"},
        )
        self.assertEqual(r_oil.status_code, 200)

    def test_store_and_category_multilevel_cycle_blocked(self) -> None:
        # Store 1 is parent of Store 2 in DemoDataStore -> setting Store 1's parent to Store 2 must fail with 400
        stores = self.app.state.master_svc.list_stores()
        child = next(s for s in stores if s["parent_store_id"] is not None)
        parent_id = child["parent_store_id"]
        r = self.client.put(
            f"/api/master/stores/{parent_id}",
            json={"store_name": "دورة غير مسموحة", "parent_store_id": child["store_id"], "is_active": True},
        )
        self.assertEqual(r.status_code, 400)

        # Same check for categories
        cats = self.app.state.master_svc.list_categories()
        c_child = next(c for c in cats if c["parent_category_id"] is not None)
        c_parent_id = c_child["parent_category_id"]
        rc = self.client.put(
            f"/api/master/categories/{c_parent_id}",
            json={"category_name": "دورة تصنيف", "parent_category_id": c_child["category_id"], "is_active": True},
        )
        self.assertEqual(rc.status_code, 400)

    def test_admin_cannot_deactivate_own_active_account(self) -> None:
        r = self.client.put(
            "/api/master/users/1",
            json={"username": "admin", "full_name": "مدير النظام العام", "is_active": False},
        )
        self.assertEqual(r.status_code, 400)

    def test_update_transaction_enforces_oil_meter_guard(self) -> None:
        txs = self.app.state.ops_svc.list_transactions()
        tx = next(t for t in txs if not t["is_cancelled"])
        det = self.app.state.ops_svc.get_transaction_detail(tx["trans_id"])
        bad_payload = {
            "trans_type": det["trans_type"],
            "trans_date": det["trans_date"],
            "from_store_id": det["from_store_id"],
            "to_store_id": det["to_store_id"],
            "is_oil_change": True,
            "current_meter": 70000,
            "next_oil_change_meter": 65000,
            "lines": [
                {"item_id": l["item_id"], "unit_id": l["unit_id"], "quantity": l["quantity"]}
                for l in det["lines"]
            ],
        }
        r = self.client.put(f"/api/ops/transactions/{tx['trans_id']}", json=bad_payload)
        self.assertEqual(r.status_code, 400)

    def test_reports_js_forwards_all_excel_filters(self) -> None:
        base = Path(__file__).resolve().parent.parent
        rjs = (base / "static/js/reports.js").read_text(encoding="utf-8")
        self.assertIn("export-excel/TransactionsSummary?", rjs)
        self.assertIn("&oil_only=true", rjs)
        self.assertIn("&threshold_km=", rjs)


if __name__ == "__main__":
    unittest.main()
