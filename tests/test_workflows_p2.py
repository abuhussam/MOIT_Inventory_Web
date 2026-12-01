"""Smart Workflows & 360° Views Phase 2 Tests (v7.5):
Verifies /api/master/items/{id}/summary360, /api/ops/transactions/{id}/archive-to-dms,
Duplicate Voucher wiring, and Archive Cards + Drag-and-Drop wiring.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class SmartWorkflowsPhase2Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore()
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)

    def test_item_summary360_endpoint(self) -> None:
        r = self.client.get("/api/master/items/1/summary360")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["item"]["item_id"], 1)
        self.assertIn("store_balances", d)
        self.assertIn("units", d)
        self.assertIn("recent_movements", d)
        self.assertGreaterEqual(d["total_balance"], 0)

    def test_archive_transaction_to_dms_one_click(self) -> None:
        before = len(self.client.get("/api/archive/documents").json()["items"])
        tx_id = self.app.state.ops_svc.list_transactions()[0]["trans_id"]
        r = self.client.post(f"/api/ops/transactions/{tx_id}/archive-to-dms")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertIn("document", d)
        after = len(self.client.get("/api/archive/documents").json()["items"])
        self.assertEqual(after, before + 1)

    def test_phase2_frontend_wiring(self) -> None:
        base = Path(__file__).resolve().parent.parent
        idx = (base / "static/index.html").read_text(encoding="utf-8")
        self.assertIn("item-drawer.js?v=", idx)

        ops_js = (base / "static/js/ops.js").read_text(encoding="utf-8")
        self.assertIn("dup-tx", ops_js)
        self.assertIn("detArchiveBtn", ops_js)
        self.assertIn("ItemDrawer360.open", ops_js)

        arc_js = (base / "static/js/archive.js").read_text(encoding="utf-8")
        self.assertIn("arcToggleViewBtn", arc_js)
        self.assertIn("is-drop-target", arc_js)


if __name__ == "__main__":
    unittest.main()
