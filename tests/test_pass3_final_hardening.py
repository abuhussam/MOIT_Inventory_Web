"""Pass 3 Final Production Hardening Tests (v6.4 Gold Production).
Verifies:
  1. Cancelling an IN transaction that would produce negative stock is strictly blocked (400).
  2. Attachment filename path-traversal characters are sanitized.
  3. Duplicate vehicle unique_no is rejected (400).
  4. Global unhandledrejection error toast shield exists in static/js/app.js.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class Pass3FinalHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore()
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)

    def test_cancel_in_transaction_blocked_if_would_create_negative_stock(self) -> None:
        # Pick a store & item, record current balance, add +10 IN, then issue (bal + 5) OUT -> remaining = 5.
        # Cancelling the +10 IN would push balance to -5 -> MUST be blocked with 400!
        (store_id, item_id), bal = next(iter(self.store.stock_balances.items()))
        item_obj = next(i for i in self.app.state.master_svc.list_items() if i["item_id"] == item_id)

        r_in = self.client.post(
            "/api/ops/transactions",
            json={
                "trans_type": "IN",
                "trans_date": "2026-11-28",
                "to_store_id": store_id,
                "lines": [{"item_id": item_id, "unit_id": item_obj["unit_id"], "quantity": 10.0}],
            },
        )
        self.assertEqual(r_in.status_code, 200, r_in.text)
        rj = r_in.json(); in_tx_id = rj.get("trans_id") or (rj.get("item") or {}).get("trans_id") or (rj.get("data") or {}).get("trans_id")

        r_out = self.client.post(
            "/api/ops/transactions",
            json={
                "trans_type": "OUT",
                "trans_date": "2026-11-28",
                "from_store_id": store_id,
                "lines": [{"item_id": item_id, "unit_id": item_obj["unit_id"], "quantity": float(bal) + 5.0}],
            },
        )
        self.assertEqual(r_out.status_code, 200, r_out.text)

        # Now try to cancel the IN (+10) when only 5 remain -> MUST fail with 400
        r_cancel = self.client.post(
            f"/api/ops/transactions/{in_tx_id}/cancel",
            json={"reason": "محاولة إلغاء تؤدي لرصيد سالب"},
        )
        self.assertEqual(r_cancel.status_code, 400)

    def test_attachment_filename_sanitized(self) -> None:
        tx_id = self.app.state.ops_svc.list_transactions()[0]["trans_id"]
        att = self.app.state.ops_svc.add_attachment(tx_id, "../../etc/secret\\invoice.pdf", b"%PDF-1.4 test", 1)
        self.assertEqual(att["file_name"], "invoice.pdf")

    def test_duplicate_vehicle_unique_no_blocked(self) -> None:
        existing_no = self.store.vehicles[0]["unique_no"]
        r = self.client.post(
            "/api/master/vehicles",
            json={"unique_no": existing_no, "vehicle_type": "اختبار تكرار", "model": "2026"},
        )
        self.assertEqual(r.status_code, 400)

    def test_global_unhandledrejection_toast_shield_present(self) -> None:
        base = Path(__file__).resolve().parent.parent
        app_js = (base / "static/js/app.js").read_text(encoding="utf-8")
        self.assertIn("unhandledrejection", app_js)


if __name__ == "__main__":
    unittest.main()
