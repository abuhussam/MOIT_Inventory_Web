"""Automated verification suite for MOIT Inventory Web — Phase 3 (Transactions & Annual Inventory)."""
from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class TestPhase3OperationsAndAnnualInventory(unittest.TestCase):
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

    def test_in_out_transfer_stock_balance_and_cancel_reversal(self) -> None:
        bal_before = self.admin.get("/api/ops/stock-balance?store_id=2&item_id=1").json()["balance"]

        # 1. IN transaction using Gallon (unit_id=2, factor=4) -> +20 liters
        in_res = self.admin.post("/api/ops/transactions", json={
            "trans_type": "IN",
            "to_store_id": 2,
            "ordered_by": "توريد اختباري",
            "lines": [{"item_id": 1, "unit_id": 2, "quantity": 5}],
        })
        self.assertEqual(in_res.status_code, 200)
        bal_after_in = self.admin.get("/api/ops/stock-balance?store_id=2&item_id=1").json()["balance"]
        self.assertAlmostEqual(bal_after_in, bal_before + 20.0)

        # 2. OUT transaction with IsOilChange + vehicle meter
        out_res = self.admin.post("/api/ops/transactions", json={
            "trans_type": "OUT",
            "from_store_id": 2,
            "vehicle_id": 1,
            "is_oil_change": True,
            "current_meter": 50250,
            "next_oil_change_meter": 55250,
            "lines": [{"item_id": 1, "unit_id": 1, "quantity": 8}],
        })
        self.assertEqual(out_res.status_code, 200)
        out_id = out_res.json()["item"]["trans_id"]
        self.assertAlmostEqual(self.admin.get("/api/ops/stock-balance?store_id=2&item_id=1").json()["balance"], bal_after_in - 8.0)

        # 3. Cancel OUT -> stock balance reverses back to bal_after_in
        self.assertEqual(self.admin.post(f"/api/ops/transactions/{out_id}/cancel", json={"reason": "خطأ في الكمية"}).status_code, 200)
        self.assertAlmostEqual(self.admin.get("/api/ops/stock-balance?store_id=2&item_id=1").json()["balance"], bal_after_in)

        # 4. Over-issuing beyond available balance must return 400
        bad_out = self.admin.post("/api/ops/transactions", json={
            "trans_type": "OUT",
            "from_store_id": 2,
            "lines": [{"item_id": 1, "unit_id": 1, "quantity": 99999}],
        })
        self.assertEqual(bad_out.status_code, 400)

    def test_transaction_attachment_upload_and_streaming(self) -> None:
        raw = b"%PDF-1.4 demo invoice bytes"
        up = self.admin.post("/api/ops/transactions/1/attachments", json={
            "file_name": "invoice_001.pdf",
            "content_base64": base64.b64encode(raw).decode("ascii"),
        })
        self.assertEqual(up.status_code, 200)
        att_id = up.json()["attachment"]["attachment_id"]

        stream = self.admin.get(f"/api/ops/attachments/{att_id}")
        self.assertEqual(stream.status_code, 200)
        self.assertEqual(stream.content, raw)
        self.assertIn("ETag", stream.headers)

    def test_annual_inventory_full_lifecycle_and_auto_adjustments(self) -> None:
        # Start annual inventory for Store 2 (has item 1 = 120, item 2 = 85)
        ses_res = self.admin.post("/api/ops/annual-inventory", json={
            "inventory_year": 2026,
            "store_id": 2,
            "inventory_date": "2026-11-28",
            "notes": "جرد نهاية العام",
        })
        self.assertEqual(ses_res.status_code, 200)
        ses = ses_res.json()["item"]
        inv_id = ses["inventory_id"]
        self.assertGreaterEqual(len(ses["lines"]), 2)

        # Line 1: surplus (+5), Line 2: shortage (-3)
        ln1, ln2 = ses["lines"][0], ses["lines"][1]
        self.assertEqual(self.admin.put(f"/api/ops/annual-inventory/lines/{ln1['inventory_line_id']}", json={"counted_quantity": ln1["system_quantity"] + 5}).status_code, 200)
        self.assertEqual(self.admin.put(f"/api/ops/annual-inventory/lines/{ln2['inventory_line_id']}", json={"counted_quantity": ln2["system_quantity"] - 3}).status_code, 200)

        # Send to review -> Approve and close
        self.assertEqual(self.admin.post(f"/api/ops/annual-inventory/{inv_id}/review", json={"notes": "جاهز"}).status_code, 200)
        app_res = self.admin.post(f"/api/ops/annual-inventory/{inv_id}/approve", json={"notes": "معتمد"})
        self.assertEqual(app_res.status_code, 200)
        closed = app_res.json()["item"]
        self.assertEqual(closed["status"], "APPROVED")
        self.assertIsNotNone(closed["adjustment_in_trans_id"])
        self.assertIsNotNone(closed["adjustment_out_trans_id"])

        # Verify actual StockBalances updated to match counted quantities
        b1 = self.admin.get(f"/api/ops/stock-balance?store_id=2&item_id={ln1['item_id']}").json()["balance"]
        b2 = self.admin.get(f"/api/ops/stock-balance?store_id=2&item_id={ln2['item_id']}").json()["balance"]
        self.assertAlmostEqual(b1, ln1["system_quantity"] + 5)
        self.assertAlmostEqual(b2, ln2["system_quantity"] - 3)


if __name__ == "__main__":
    unittest.main()
