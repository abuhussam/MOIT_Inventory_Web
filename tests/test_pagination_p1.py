"""Pagination Phase 1 Tests (v6.9): Server-side OFFSET/FETCH pagination,
metadata accuracy, backward compatibility, and PagerPro UI integration.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class PaginationPhase1Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore()
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)

    def test_transactions_pagination_and_backward_compat(self) -> None:
        # Backward compat (no page param)
        r_all = self.client.get("/api/ops/transactions")
        self.assertEqual(r_all.status_code, 200)
        total = r_all.json()["total_count"]
        self.assertGreaterEqual(total, 2)

        # Paged request: page_size=1
        r_p1 = self.client.get("/api/ops/transactions", params={"page": 1, "page_size": 1})
        self.assertEqual(r_p1.status_code, 200)
        d1 = r_p1.json()
        self.assertEqual(len(d1["items"]), 1)
        self.assertEqual(d1["total_count"], total)
        self.assertEqual(d1["total_pages"], total)
        self.assertEqual(d1["page"], 1)

        r_p2 = self.client.get("/api/ops/transactions", params={"page": 2, "page_size": 1})
        self.assertEqual(r_p2.status_code, 200)
        d2 = r_p2.json()
        self.assertEqual(len(d2["items"]), 1)
        self.assertNotEqual(d1["items"][0]["trans_id"], d2["items"][0]["trans_id"])

    def test_archive_documents_pagination(self) -> None:
        r_p1 = self.client.get("/api/archive/documents", params={"page": 1, "page_size": 2})
        self.assertEqual(r_p1.status_code, 200)
        d1 = r_p1.json()
        self.assertEqual(len(d1["items"]), 2)
        self.assertGreaterEqual(d1["total_count"], 3)
        self.assertGreaterEqual(d1["total_pages"], 2)

        r_p2 = self.client.get("/api/archive/documents", params={"page": 2, "page_size": 2})
        self.assertEqual(r_p2.status_code, 200)
        self.assertGreaterEqual(len(r_p2.json()["items"]), 1)

    def test_items_and_vehicles_pagination(self) -> None:
        r_i = self.client.get("/api/master/items", params={"page": 1, "page_size": 2})
        self.assertEqual(r_i.status_code, 200)
        di = r_i.json()
        self.assertEqual(len(di["items"]), 2)
        self.assertGreaterEqual(di["total_count"], 3)
        self.assertGreaterEqual(di["total_pages"], 2)

        r_v = self.client.get("/api/master/vehicles", params={"page": 1, "page_size": 1})
        self.assertEqual(r_v.status_code, 200)
        dv = r_v.json()
        self.assertEqual(len(dv["items"]), 1)
        self.assertGreaterEqual(dv["total_count"], 2)

    def test_sql_offset_fetch_and_pager_pro_wired(self) -> None:
        base = Path(__file__).resolve().parent.parent
        ops_py = (base / "app/ops_store.py").read_text(encoding="utf-8")
        self.assertIn("OFFSET ? ROWS FETCH NEXT ? ROWS ONLY", ops_py)

        idx = (base / "static/index.html").read_text(encoding="utf-8")
        self.assertIn("pager-pro.js?v=", idx)
        for js_name in ("ops.js", "archive.js", "master.js", "audit.js"):
            txt = (base / "static/js" / js_name).read_text(encoding="utf-8")
            self.assertIn("window.PagerPro.render", txt, f"PagerPro missing in {js_name}")


if __name__ == "__main__":
    unittest.main()
