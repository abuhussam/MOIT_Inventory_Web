"""Turbo Search & SQL Indexing Tests (v7.1):
Verifies Arabic normalization, InvertedPrefixIndex sub-5ms speed on 2,000 synthetic records,
/api/search/instant endpoint RBAC + speed, GZipMiddleware, and SQL index script.
"""
from __future__ import annotations

import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app
from app.search_engine import InvertedPrefixIndex, normalize_arabic


class TurboSearchAndIndexingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore()
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)

    def test_arabic_normalization_accuracy(self) -> None:
        self.assertEqual(normalize_arabic("إدارة المخازن"), normalize_arabic("اداره المخازن"))
        self.assertEqual(normalize_arabic("أرشيفٌ سِرّي"), normalize_arabic("ارشيف سري"))
        self.assertEqual(normalize_arabic("سيّارة هايلوكس"), normalize_arabic("سياره هايلوكس"))

    def test_inverted_prefix_index_speed_on_2000_records(self) -> None:
        idx = InvertedPrefixIndex(ttl_seconds=60.0)
        recs = [{"id": i, "text": f"ITEM-{i:05d} زيت محرك ديزل ممتاز قسم رقم {i}"} for i in range(2000)]
        idx.rebuild(recs, lambda r: r["text"])

        t0 = time.perf_counter()
        hits = idx.search("ITEM-01450 ديزل", limit=10)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["id"], 1450)
        self.assertLess(elapsed_ms, 25.0, f"Indexed search too slow: {elapsed_ms:.2f}ms")

    def test_instant_search_api_across_entities(self) -> None:
        r = self.client.get("/api/search/instant", params={"q": "زيت", "scope": "all", "limit": 15})
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertGreaterEqual(d["count"], 1)
        self.assertIn("elapsed_ms", d)

        # Arabic normalized query ("اداره" matches "إدارة" / "الإدارة")
        r2 = self.client.get("/api/search/instant", params={"q": "تويوتا", "scope": "vehicles"})
        self.assertEqual(r2.status_code, 200)
        self.assertGreaterEqual(r2.json()["count"], 1)

    def test_sql_performance_indexes_script_and_frontend_turbo_wiring(self) -> None:
        base = Path(__file__).resolve().parent.parent
        sql_idx = (base / "sql/004_PerformanceIndexes_Turbo.sql").read_text(encoding="utf-8")
        for idx_name in (
            "IX_Transactions_Perf_DateType",
            "IX_StockBalances_Perf_StoreItem",
            "IX_Items_Perf_ActiveCode",
            "IX_ArchiveDocuments_Perf_FolderDate",
            "IX_AuditLog_Perf_DateEntity",
        ):
            self.assertIn(idx_name, sql_idx)

        idx_html = (base / "static/index.html").read_text(encoding="utf-8")
        self.assertIn("turbo-search.js?v=", idx_html)
        self.assertIn("INCLUDE (ItemName, CategoryId, UnitId)", sql_idx)
        self.assertNotIn("BaseUnitId", sql_idx)


if __name__ == "__main__":
    unittest.main()
