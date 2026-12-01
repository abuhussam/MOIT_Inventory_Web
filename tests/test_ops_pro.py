"""Automated verification tests for Transactions Pro (Operational Phase 1)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class TestTransactionsProPhase1(unittest.TestCase):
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

    def test_item_units_map_and_quick_add_lookups(self) -> None:
        lkp = self.admin.get("/api/ops/lookups").json()
        self.assertIn("item_units_map", lkp)
        # Item 1 has 2 units (liter x1 + gallon x4)
        self.assertEqual(len(lkp["item_units_map"]["1"]), 2)

        qa = self.admin.post("/api/ops/quick-add/drivers", json={"name": "سائق سريع اختباري"})
        self.assertEqual(qa.status_code, 200)
        self.assertEqual(qa.json()["item"]["name"], "سائق سريع اختباري")

    def test_edit_existing_transaction_recalculates_stock_and_blocks_negative(self) -> None:
        bal0 = self.admin.get("/api/ops/stock-balance?store_id=2&item_id=1").json()["balance"]
        # Create OUT of 10 liters
        cr = self.admin.post("/api/ops/transactions", json={
            "trans_type": "OUT", "from_store_id": 2, "ordered_by": "أصل",
            "lines": [{"item_id": 1, "unit_id": 1, "quantity": 10}],
        })
        self.assertEqual(cr.status_code, 200)
        tid = cr.json()["item"]["trans_id"]
        self.assertAlmostEqual(self.admin.get("/api/ops/stock-balance?store_id=2&item_id=1").json()["balance"], bal0 - 10.0)

        # Edit OUT to 4 liters -> stock balance should recover +6 liters atomically
        ed = self.admin.put(f"/api/ops/transactions/{tid}", json={
            "trans_type": "OUT", "from_store_id": 2, "ordered_by": "معدّل",
            "lines": [{"item_id": 1, "unit_id": 1, "quantity": 4}],
        })
        self.assertEqual(ed.status_code, 200)
        self.assertAlmostEqual(self.admin.get("/api/ops/stock-balance?store_id=2&item_id=1").json()["balance"], bal0 - 4.0)

        # Attempting to edit OUT beyond available balance must fail with 400 and preserve balance
        bad = self.admin.put(f"/api/ops/transactions/{tid}", json={
            "trans_type": "OUT", "from_store_id": 2,
            "lines": [{"item_id": 1, "unit_id": 1, "quantity": 99999}],
        })
        self.assertEqual(bad.status_code, 400)
        self.assertAlmostEqual(self.admin.get("/api/ops/stock-balance?store_id=2&item_id=1").json()["balance"], bal0 - 4.0)

        # Sequential navigation works
        nav = self.admin.get(f"/api/ops/transactions/{tid}/nav").json()
        self.assertEqual(nav["last_id"], tid)
        self.assertIsNotNone(nav["prev_id"])


if __name__ == "__main__":
    unittest.main()
