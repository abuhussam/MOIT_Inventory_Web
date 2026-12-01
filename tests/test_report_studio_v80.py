"""Tests for v8.0 Sovereign Executive Report Studio (Live Columns, Font Size, Orientation, Header Preview)."""

from __future__ import annotations

import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


ROOT = Path(__file__).resolve().parent.parent


class TestReportStudioV80(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        r = cls.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        assert r.status_code == 200, r.text
        tok = r.json().get("token") or ""
        cls.headers = {"Authorization": f"Bearer {tok}"} if tok else {}

    def test_report_studio_ui_controls_and_css_present(self):
        rep_js = (ROOT / "static" / "js" / "reports.js").read_text(encoding="utf-8")
        for token in (
            "STUDIO_PREFS_KEY",
            "mountReportStudioBar",
            "rep-font-range",
            "rep-orient-sel",
            "rep-dens-sel",
            "rep-hdr-sel",
            "rep-cols-drawer",
            "psLivePreview",
            "psClearLogo",
            "rfStudio",
            "tsStudio",
            "imStudio",
            "oilStudio",
            "rep-rownum-chk",
            "rep-zebra-chk",
        ):
            self.assertIn(token, rep_js, f"Missing Report Studio token: {token}")

        css = (ROOT / "static" / "css" / "theme.css").read_text(encoding="utf-8")
        for cls_name in (".tabs-bar", ".rep-studio-bar", ".rep-cols-drawer", ".rep-studio-table", ".rep-hdr-mock"):
            self.assertIn(cls_name, css, f"Missing Report Studio CSS: {cls_name}")

        idx = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("?v=__ASSET_VERSION__", idx)
        sw = (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("inv-sys-__ASSET_VERSION__", sw)

    def test_column_customization_persists_and_applies_to_excel(self):
        # Hide one column and verify /api/reports/print-settings reflects it and Excel still exports 200
        r_save = self.client.put(
            "/api/reports/column-settings",
            json={"report_name": "StockBalances", "columns": {"store_path": True, "item_code": True, "item_name": True, "quantity": True, "unit_name": False}},
            headers=self.headers,
        )
        self.assertEqual(r_save.status_code, 200, r_save.text)

        r_ps = self.client.get("/api/reports/print-settings", headers=self.headers)
        self.assertEqual(r_ps.status_code, 200, r_ps.text)
        self.assertIs(r_ps.json()["user_columns"]["StockBalances"]["unit_name"], False)

        r_xlsx = self.client.get("/api/reports/export-excel/StockBalances?balance_filter=ALL", headers=self.headers)
        self.assertEqual(r_xlsx.status_code, 200)
        self.assertGreater(len(r_xlsx.content), 1000)

        # Restore default visibility
        self.client.put(
            "/api/reports/column-settings",
            json={"report_name": "StockBalances", "columns": {"store_path": True, "item_code": True, "item_name": True, "quantity": True, "unit_name": True}},
            headers=self.headers,
        )


if __name__ == "__main__":
    unittest.main()
