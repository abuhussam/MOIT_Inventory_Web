"""Regression tests for ERP UI/UX Upgrade Phase 1 (v15.2):
Unified Adaptive Light/Dark GlassModalPro, ErpFxPro, Unified Glass Sub-Tabs, and Zero Hardcoded Dark Leaks.
"""
import os
import re
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS_DIR = os.path.join(BASE, "static", "js")
CSS_PATH = os.path.join(BASE, "static", "css", "theme.css")
INDEX_PATH = os.path.join(BASE, "static", "index.html")

ERP_JS_FILES = [
    "erp-ui-pro.js",
    "accounting.js",
    "gl.js",
    "treasury.js",
    "purchasing.js",
    "sales.js",
    "fin-reports.js",
    "closing.js",
    "executive-kpi.js",
]


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class TestUiPhase1Glass(unittest.TestCase):
    def test_erp_ui_pro_loaded_before_accounting(self):
        html = _read(INDEX_PATH)
        pos_ui = html.find("/static/js/erp-ui-pro.js")
        pos_acct = html.find("/static/js/accounting.js")
        self.assertGreater(pos_ui, 0, "erp-ui-pro.js must be included in index.html")
        self.assertGreater(pos_acct, pos_ui, "erp-ui-pro.js must load before accounting.js")

    def test_erp_ui_pro_exports(self):
        src = _read(os.path.join(JS_DIR, "erp-ui-pro.js"))
        for sym in ("window.GlassModalPro", "window.ErpFxPro", "window.arErr", "askConfirm", "animateCounters", "stampSeal", "enhanceCards"):
            self.assertIn(sym, src, f"Missing {sym} in erp-ui-pro.js")

    def test_zero_hardcoded_dark_modal_colors_in_erp_js(self):
        bad_pat = re.compile(
            r"rgba\(\s*10\s*,\s*26\s*,\s*36"
            r"|rgba\(\s*7\s*,\s*19\s*,\s*28"
            r"|rgba\(\s*3\s*,\s*12\s*,\s*18"
            r"|#E6F4F1|#F0FDFA"
            r"|rgba\(\s*255\s*,\s*255\s*,\s*255\s*,\s*0\.03\)",
            re.I,
        )
        for fname in ERP_JS_FILES:
            src = _read(os.path.join(JS_DIR, fname))
            m = bad_pat.search(src)
            self.assertIsNone(m, f"Hardcoded dark color found in {fname}: {m.group(0) if m else ''}")

    def test_all_erp_modals_delegate_to_glass_modal_pro(self):
        for fname in ("accounting.js", "gl.js", "treasury.js", "purchasing.js", "sales.js", "closing.js"):
            src = _read(os.path.join(JS_DIR, fname))
            self.assertIn("window.GlassModalPro.", src, f"{fname} must delegate modals to GlassModalPro")

    def test_unified_glass_subtabs_present(self):
        for fname in ("accounting.js", "treasury.js", "purchasing.js", "sales.js", "fin-reports.js", "closing.js"):
            src = _read(os.path.join(JS_DIR, fname))
            self.assertIn("erp-subtabs", src, f"{fname} must use unified erp-subtabs")
            self.assertIn("erp-subtab", src, f"{fname} must use unified erp-subtab")

    def test_theme_css_has_adaptive_light_and_dark_rules(self):
        css = _read(CSS_PATH)
        for token in (
            ".erp-glass-backdrop",
            '[data-theme="light"] .erp-glass-backdrop',
            ".erp-glass-modal",
            '[data-theme="light"] .erp-glass-modal',
            ".erp-subtabs",
            ".erp-subtab.active",
            ".erp-luminous-kpi",
        ):
            self.assertIn(token, css, f"Missing CSS rule {token} in theme.css")

    def test_digital_seal_and_kpi_fx_wired(self):
        for fname in ("gl.js", "treasury.js", "purchasing.js", "sales.js", "closing.js"):
            src = _read(os.path.join(JS_DIR, fname))
            self.assertIn("ErpFxPro.stampSeal", src, f"{fname} must trigger ErpFxPro.stampSeal on posting")
        for fname in ("gl.js", "treasury.js", "fin-reports.js", "closing.js", "executive-kpi.js"):
            src = _read(os.path.join(JS_DIR, fname))
            self.assertIn("ErpFxPro.enhanceCards", src, f"{fname} must trigger ErpFxPro.enhanceCards on KPI grids")


if __name__ == "__main__":
    unittest.main()
