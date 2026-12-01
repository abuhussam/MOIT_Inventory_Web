"""Integration & static contract tests for Phase 4 C# 1:1 Parity (v8.2)."""

from __future__ import annotations

import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


ROOT = Path(__file__).resolve().parent.parent


class TestPhase4ParityV82(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        r = cls.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        assert r.status_code == 200, r.text
        tok = r.json().get("token") or ""
        cls.headers = {"Authorization": f"Bearer {tok}"} if tok else {}

    def test_vehicles_return_live_last_meter_and_last_oil_change_date(self):
        r = self.client.get("/api/master/vehicles", headers=self.headers)
        self.assertEqual(r.status_code, 200, r.text)
        items = r.json().get("items") or []
        self.assertTrue(len(items) > 0)
        for v in items:
            self.assertIn("last_meter", v)
            self.assertIn("last_oil_change_date", v)

    def test_delete_unused_item_allowed_and_used_item_blocked(self):
        # Create a brand new unused item and delete it -> 200 OK
        rc = self.client.post(
            "/api/master/items",
            json={"item_name": "صنف_مؤقت_للحذف_V82", "category_id": 1, "unit_id": 1, "is_active": True},
            headers=self.headers,
        )
        self.assertEqual(rc.status_code, 200, rc.text)
        new_id = rc.json()["item"]["item_id"]

        rd = self.client.delete(f"/api/master/items/{new_id}", headers=self.headers)
        self.assertEqual(rd.status_code, 200, rd.text)

        # Deleting an existing item that has stock/transactions (item_id=1) must be blocked with 400
        rd_used = self.client.delete("/api/master/items/1", headers=self.headers)
        self.assertEqual(rd_used.status_code, 400, rd_used.text)
        self.assertIn("لا يمكن حذف", rd_used.text)

    def test_frontend_parity_controls_present_in_master_and_ops(self):
        m_js = (ROOT / "static" / "js" / "master.js").read_text(encoding="utf-8")
        self.assertIn("last_meter", m_js)
        self.assertIn("last_oil_change_date", m_js)
        self.assertIn("del-item", m_js)
        self.assertIn("موقوفة", m_js)

        o_js = (ROOT / "static" / "js" / "ops.js").read_text(encoding="utf-8")
        self.assertIn("الموجّه بأمر", o_js)
        self.assertIn("حفظ ومعاينة", o_js)
        self.assertIn("إجمالي الأساسية", o_js)
        self.assertIn("تم دمج الكمية", o_js)
        self.assertIn("txCompTabs", o_js)
        self.assertIn("txPreAttFiles", o_js)
        self.assertIn("qaVehBtn", o_js)
        self.assertIn("tx-type-switcher", o_js)
        self.assertIn("openDetail(savedId)", o_js)

        idx = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("?v=__ASSET_VERSION__", idx)
        sw = (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("inv-sys-__ASSET_VERSION__", sw)


if __name__ == "__main__":
    unittest.main()
