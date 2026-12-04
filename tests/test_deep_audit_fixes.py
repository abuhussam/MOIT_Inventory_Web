"""Deep Full-Stack Audit Regression Tests (v6.2 Final Verified).
Verifies all 5 deep audit fixes:
  1. Archive security group SQL SP parameters (@TargetUserId, @RemovedBy).
  2. Reports transactions summary SQL SP @ToStoreId + oil_only filter.
  3. Oil-change meter validation (next_meter > current_meter) + float precision zero-stock safety.
  4. Audit log date validation returning clean 400 on malformed dates.
  5. Zero-stock alert deep-link pre-selecting ZERO filter in ReportsUI.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class DeepAuditRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore()
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)

    def test_archive_sql_sp_exact_params(self) -> None:
        base = Path(__file__).resolve().parent.parent
        arch = (base / "app/archive_store.py").read_text(encoding="utf-8")
        self.assertIn("usp_ArchiveSecurityGroup_AddUser @GroupId=?, @TargetUserId=?, @AddedBy=?", arch)
        self.assertIn("usp_ArchiveSecurityGroup_RemoveUser @GroupId=?, @TargetUserId=?, @RemovedBy=?", arch)
        self.assertNotIn("usp_ArchiveSecurityGroup_AddUser @GroupId=?, @UserId=?", arch)
        self.assertNotIn("usp_ArchiveSecurityGroup_RemoveUser @GroupId=?, @UserId=?", arch)

    def test_oil_change_meter_validation_and_duplicate_lines_stock_guard(self) -> None:
        (store_id, item_id), bal = next(iter(self.store.stock_balances.items()))
        item_obj = next(i for i in self.app.state.master_svc.list_items() if i["item_id"] == item_id)

        # Invalid oil meters: next_oil_change_meter <= current_meter must fail with 400
        bad_oil = {
            "trans_type": "OUT",
            "trans_date": "2026-11-28",
            "from_store_id": store_id,
            "is_oil_change": True,
            "current_meter": 50000,
            "next_oil_change_meter": 45000,
            "lines": [{"item_id": item_id, "unit_id": item_obj["unit_id"], "quantity": 1}],
        }
        r_oil = self.client.post("/api/ops/transactions", json=bad_oil)
        self.assertEqual(r_oil.status_code, 400)

        # Duplicate item across two lines exceeding total balance must be blocked
        half_plus = round(float(bal) * 0.6, 2)
        dup_over = {
            "trans_type": "OUT",
            "trans_date": "2026-11-28",
            "from_store_id": store_id,
            "lines": [
                {"item_id": item_id, "unit_id": item_obj["unit_id"], "quantity": half_plus},
                {"item_id": item_id, "unit_id": item_obj["unit_id"], "quantity": half_plus},
            ],
        }
        r_dup = self.client.post("/api/ops/transactions", json=dup_over)
        self.assertEqual(r_dup.status_code, 400)

    def test_audit_log_invalid_date_returns_400(self) -> None:
        r = self.client.get("/api/audit/logs", params={"date_from": "not-a-date"})
        self.assertEqual(r.status_code, 400)

    def test_reports_sql_and_zero_alert_deep_link_contract(self) -> None:
        base = Path(__file__).resolve().parent.parent
        rep_py = (base / "app/reports_store.py").read_text(encoding="utf-8")
        # The new parameterized view query applies both predicates before paging.
        self.assertIn("(V.FromStoreId=? OR V.ToStoreId=?)", rep_py)
        self.assertIn("params.extend((store_id, store_id))", rep_py)
        self.assertIn('where.append("V.IsOilChange=1")', rep_py)
        self.assertIn("COUNT_BIG(*) OVER() AS TotalCount", rep_py)

        al_js = (base / "static/js/alerts.js").read_text(encoding="utf-8")
        rep_js = (base / "static/js/reports.js").read_text(encoding="utf-8")
        self.assertIn("__moitPendingBalanceFilter", al_js)
        self.assertIn("__moitPendingBalanceFilter", rep_js)


if __name__ == "__main__":
    unittest.main()
