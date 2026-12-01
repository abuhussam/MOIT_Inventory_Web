"""Pagination Phase 2 Tests (v7.0): Async Paged F2 Picker, Annual Inventory Lines Pagination,
and PagerPro across all 4 Reports tabs with full-dataset Excel export.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class PaginationPhase2Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore()
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)

    def test_f2_async_item_picker_endpoint_pagination(self) -> None:
        r = self.client.get(
            "/api/master/items",
            params={"search": "", "include_inactive": "false", "page": 1, "page_size": 2},
        )
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(len(d["items"]), 2)
        self.assertGreaterEqual(d["total_count"], 3)
        self.assertGreaterEqual(d["total_pages"], 2)

    def test_reports_transactions_summary_and_item_movement_server_pagination(self) -> None:
        r_ts = self.client.get(
            "/api/reports/transactions-summary",
            params={"date_from": "2026-01-01", "date_to": "2026-12-31", "trans_type": "ALL", "page": 1, "page_size": 1},
        )
        self.assertEqual(r_ts.status_code, 200)
        dts = r_ts.json()
        self.assertEqual(len(dts["rows"]), 1)
        self.assertGreaterEqual(dts["total_count"], 2)

        r_im = self.client.get(
            "/api/reports/item-movement",
            params={"item_id": 1, "date_from": "2026-01-01", "date_to": "2026-12-31", "page": 1, "page_size": 1},
        )
        self.assertEqual(r_im.status_code, 200)
        self.assertIn("rows", r_im.json())

    def test_ops_and_reports_js_phase2_pagination_wiring(self) -> None:
        base = Path(__file__).resolve().parent.parent
        ops_js = (base / "static/js/ops.js").read_text(encoding="utf-8")
        self.assertIn("id=\"ilPager\"", ops_js)
        self.assertIn("id=\"invLinesPager\"", ops_js)
        self.assertIn("id=\"invLineFilter\"", ops_js)
        self.assertGreaterEqual(ops_js.count("window.PagerPro.render"), 3)

        rep_js = (base / "static/js/reports.js").read_text(encoding="utf-8")
        for pid in ("rfPager", "tsPager", "imPager", "oilPager"):
            self.assertIn(pid, rep_js)
        self.assertEqual(rep_js.count("window.PagerPro.render"), 4)


if __name__ == "__main__":
    unittest.main()
