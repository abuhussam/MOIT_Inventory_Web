"""Final Gold Master v7.7 integration & static contract tests across all 4 audit axes."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


ROOT = Path(__file__).resolve().parent.parent


class TestAuditV77FinalGold(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        resp = cls.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        assert resp.status_code == 200, resp.text
        tok = resp.json().get("token") or ""
        cls.headers = {"Authorization": f"Bearer {tok}"} if tok else {}

    def test_zero_native_browser_alert_or_prompt_in_all_js(self):
        offenders = []
        for jf in sorted((ROOT / "static" / "js").glob("*.js")):
            txt = jf.read_text(encoding="utf-8")
            hits = re.findall(r"(?<![.\w])(alert|prompt|confirm)\s*\(", txt)
            if hits:
                offenders.append((jf.name, hits))
        self.assertEqual(offenders, [], f"Native browser popups found: {offenders}")

    def test_glass_prompt_and_full_dataset_a4_print_contracts(self):
        app_js = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("window.openGlassPromptModal", app_js)

        arc_js = (ROOT / "static" / "js" / "archive.js").read_text(encoding="utf-8")
        self.assertIn("openGlassPromptModal", arc_js)
        self.assertIn("inputType: 'password'", arc_js)

        ops_js = (ROOT / "static" / "js" / "ops.js").read_text(encoding="utf-8")
        self.assertIn("openGlassPromptModal", ops_js)

        rep_js = (ROOT / "static" / "js" / "reports.js").read_text(encoding="utf-8")
        # A full report is now explicit, not an arbitrary 10,000-row page.
        self.assertGreaterEqual(rep_js.count("complete=true"), 2)
        self.assertIn("res.total_count !== res.rows.length", rep_js)
        self.assertIn("await printComplete", rep_js)
        self.assertIn("validateDateRangeUI", rep_js)

        aud_js = (ROOT / "static" / "js" / "audit.js").read_text(encoding="utf-8")
        self.assertIn("validateDateRangeUI", aud_js)

        idx = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("?v=__ASSET_VERSION__", idx)
        self.assertNotIn("?v=7.6", idx)

        sw = (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("inv-sys-__ASSET_VERSION__", sw)

    def test_turbo_search_invalidates_immediately_after_write(self):
        # Create a brand new item and verify instant search immediately sees it
        unique_name = "صنف_اختبار_تحديث_فوري_V77"
        r_create = self.client.post(
            "/api/master/items",
            json={"item_name": unique_name, "category_id": 1, "unit_id": 1, "is_active": True},
            headers=self.headers,
        )
        self.assertEqual(r_create.status_code, 200, r_create.text)

        r_search = self.client.get(f"/api/search/instant?q={unique_name}", headers=self.headers)
        self.assertEqual(r_search.status_code, 200, r_search.text)
        body = r_search.json()
        flat_text = str(body)
        self.assertIn(unique_name, flat_text)

    def test_reports_opening_closing_and_oil_due_contracts(self):
        r_im = self.client.get(
            "/api/reports/item-movement?item_id=1&date_from=2026-01-01&date_to=2026-12-31&page=1&page_size=10000",
            headers=self.headers,
        )
        self.assertEqual(r_im.status_code, 200, r_im.text)
        im_data = r_im.json()
        self.assertIn("opening_balance", im_data)
        self.assertIn("closing_balance", im_data)

        r_oil = self.client.get(
            "/api/reports/vehicle-oil-due?status_filter=ALL&threshold_km=500",
            headers=self.headers,
        )
        self.assertEqual(r_oil.status_code, 200, r_oil.text)
        for row in r_oil.json().get("rows", []):
            self.assertIn(row.get("status"), ("OVERDUE", "SOON", "OK"))


if __name__ == "__main__":
    unittest.main()
