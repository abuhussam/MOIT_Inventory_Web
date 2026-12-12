"""Productivity & Navigation Pro Phase 1 Tests (v7.4):
Verifies oil_only & cancelled_only backend filters, WorkspacePro multi-tab bar & shortcuts wiring,
and Transactions quick-filter tabs.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class WorkspaceProPhase1Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore()
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)

    def test_transactions_oil_only_and_cancelled_only_filters(self) -> None:
        r_oil = self.client.get("/api/ops/transactions", params={"page": 1, "page_size": 25, "oil_only": "true"})
        self.assertEqual(r_oil.status_code, 200)
        for tx in r_oil.json()["items"]:
            self.assertTrue(tx["is_oil_change"])

        r_can = self.client.get("/api/ops/transactions", params={"page": 1, "page_size": 25, "cancelled_only": "true"})
        self.assertEqual(r_can.status_code, 200)
        for tx in r_can.json()["items"]:
            self.assertTrue(tx["is_cancelled"])

    def test_workspace_pro_and_quick_tabs_wired(self) -> None:
        base = Path(__file__).resolve().parent.parent
        idx = (base / "static/index.html").read_text(encoding="utf-8")
        self.assertIn("workspace-pro.js?v=", idx)

        app_js = (base / "static/js/app.js").read_text(encoding="utf-8")
        self.assertIn("WorkspacePro.registerOpenTab", app_js)

        ops_js = (base / "static/js/ops.js").read_text(encoding="utf-8")
        self.assertIn("tx-quick-tabs", ops_js)
        # Replace the retired mutable global with the scoped navigation/event contract.
        workspace_js = (base / "static/js/workspace-pro.js").read_text(encoding="utf-8")
        for source in (ops_js, app_js, workspace_js):
            self.assertNotIn("__moitQuickNewTxType", source)
        self.assertIn("quickNewTxType", app_js)
        self.assertIn("ctx.record?.quickNewTxType", ops_js)
        self.assertIn("moit:new-transaction", ops_js)
        self.assertIn("moit:new-transaction", workspace_js)
        self.assertIn("canCreateMovement", workspace_js)
        self.assertIn("item.can_add===true", ops_js)


if __name__ == "__main__":
    unittest.main()
