import io
import os
import unittest
from pathlib import Path
import openpyxl
from fastapi.testclient import TestClient

os.environ["MOIT_MODE"] = "demo"
os.environ["MOIT_DEMO_MODE"] = "1"
from app.main import app


class TestApexV90ReportsAndUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        r = cls.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        assert r.status_code == 200
        cls.base = Path(__file__).resolve().parent.parent

    def test_all_four_excel_exports_valid_rtl_openpyxl(self):
        endpoints = [
            "/api/reports/export-excel/StockBalances",
            "/api/reports/export-excel/TransactionsSummary",
            "/api/reports/export-excel/ItemMovement?item_id=1",
            "/api/reports/export-excel/VehicleOilDue",
        ]
        for url in endpoints:
            with self.subTest(url=url):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 200, f"Export failed for {url}: {r.text[:200]}")
                self.assertIn("spreadsheetml", r.headers.get("content-type", ""))
                wb = openpyxl.load_workbook(io.BytesIO(r.content))
                ws = wb.active
                self.assertTrue(ws.sheet_view.rightToLeft, f"Sheet not RTL for {url}")
                self.assertEqual(ws.freeze_panes, "A2", f"Missing freeze_panes A2 for {url}")
                self.assertTrue(bool(ws.auto_filter.ref), f"Missing auto_filter for {url}")
                self.assertGreaterEqual(ws.max_row, 1)
                self.assertGreaterEqual(ws.max_column, 3)

    def test_v90_modal_dark_isolation_and_dynamic_accent_css(self):
        css = (self.base / "static/css/theme.css").read_text(encoding="utf-8")
        for token in [
            "v8.9 MODAL DARK-GLASS ISOLATION",
            '[data-theme="light"] .modal-box',
            '.modal-box[data-accent="in"]::before',
            '.modal-box[data-accent="out"]::before',
            '.modal-box[data-accent="transfer"]::before',
            '.modal-box[data-accent="amber"]::before',
            "--surface:",
            "--surface-2:",
        ]:
            self.assertIn(token, css)

    def test_v90_exact_offset_tab_pill_and_zero_unguarded_storage(self):
        fx2 = (self.base / "static/js/fx-phase2.js").read_text(encoding="utf-8")
        self.assertIn("activeBtn.offsetLeft", fx2)
        self.assertIn("activeBtn.offsetWidth", fx2)
        ops = (self.base / "static/js/ops.js").read_text(encoding="utf-8")
        self.assertIn("closest('.modal-box')", ops)
        self.assertIn("window.fxSyncTabs", ops)
        for fname in ["fx-sovereign.js", "tree-pro.js"]:
            txt = (self.base / "static/js" / fname).read_text(encoding="utf-8")
            self.assertIn("try {", txt)


    def test_v91_nested_modal_zindex_hierarchy(self):
        ops = (self.base / "static/js/ops.js").read_text(encoding="utf-8")
        app_js = (self.base / "static/js/app.js").read_text(encoding="utf-8")
        css = (self.base / "static/css/theme.css").read_text(encoding="utf-8")
        self.assertIn("bd.style.zIndex = '1600'", ops)
        self.assertNotIn("bd.style.zIndex = '90'", ops)
        self.assertIn("vbd.style.zIndex = '1650'", ops)
        self.assertIn("bd.style.zIndex = '1700'", app_js)
        self.assertIn("bd.style.zIndex = '1750'", app_js)
        self.assertIn("#paletteModal { z-index: 1800 !important; }", css)


    def test_v92_archive_date_focus_and_tree(self):
        arch = (self.base / "static/js/archive.js").read_text(encoding="utf-8")
        pp = (self.base / "static/js/pager-pro.js").read_text(encoding="utf-8")
        css = (self.base / "static/css/theme.css").read_text(encoding="utf-8")
        self.assertIn('id="ndDate"', arch)
        self.assertIn("document_date: document.getElementById('ndDate').value", arch)
        self.assertIn("window.captureInputFocus", pp)
        self.assertIn("window.restoreInputFocus", pp)
        self.assertIn("window.restoreInputFocus(_fSnap)", arch)
        self.assertIn("v9.2 FULL TREE FOLDER NAMES", css)
        # Verify backend persists custom document_date
        import base64
        r = self.client.post("/api/archive/documents", json={
            "title": "مذكرة اختبار تاريخ مخصص",
            "document_date": "2025-06-15",
            "document_type": "مذكرة رسمية",
            "folder_id": 1,
            "confidentiality": "عادي",
            "file_name": "test_date.txt",
            "content_base64": base64.b64encode(b"MOIT date test").decode(),
        })
        self.assertEqual(r.status_code, 200, r.text)
        doc_id = r.json()["item"]["document_id"]
        lst = self.client.get("/api/archive/documents?search=اختبار تاريخ مخصص").json()["items"]
        found = [x for x in lst if x["document_id"] == doc_id]
        self.assertTrue(found and found[0]["document_date"] == "2025-06-15")


    def test_v93_audit_dates_and_stock_full_print(self):
        aud = (self.base / "static/js/audit.js").read_text(encoding="utf-8")
        rep = (self.base / "static/js/reports.js").read_text(encoding="utf-8")
        self.assertIn("document.getElementById('afFrom')", aud)
        self.assertIn("document.getElementById('afTo')", aud)
        self.assertNotIn("audFrom", aud)
        self.assertIn("/api/reports/stock-balances?balance_filter=${bf}&search=${encodeURIComponent(q)}${sid ? '&store_id=' + sid : ''}&page=1&page_size=10000", rep)


if __name__ == "__main__":
    unittest.main()
