"""Regression tests for ERP UI/UX Upgrade Phase 3 (v15.4):
Universal PagerPro Pagination on Purchasing/Sales/Suppliers/Customers,
Adaptive Light/Dark 360° Slide-Over Drawers (Account/Customer/Supplier),
and TurboSearch Ctrl+K ERP Indexing.
"""
import os
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS_DIR = os.path.join(BASE, "static", "js")
CSS_PATH = os.path.join(BASE, "static", "css", "theme.css")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class TestUiPhase3DrawerPager(unittest.TestCase):
    def test_erp_drawer_360_exports(self):
        src = _read(os.path.join(JS_DIR, "erp-ui-pro.js"))
        for sym in ("window.ErpDrawer360", "openAccount", "openCustomer", "openSupplier", "searchPaletteItems"):
            self.assertIn(sym, src, f"Missing {sym} in erp-ui-pro.js")

    def test_accounting_account_360_button(self):
        src = _read(os.path.join(JS_DIR, "accounting.js"))
        self.assertIn("ErpDrawer360.openAccount", src)

    def test_purchasing_pager_and_supplier_360(self):
        src = _read(os.path.join(JS_DIR, "purchasing.js"))
        for tok in ("supPagerMount", "piPagerMount", "PagerPro.render", "ErpDrawer360.openSupplier"):
            self.assertIn(tok, src, f"Missing {tok} in purchasing.js")

    def test_sales_pager_and_customer_360(self):
        src = _read(os.path.join(JS_DIR, "sales.js"))
        for tok in ("cusPagerMount", "siPagerMount", "PagerPro.render", "ErpDrawer360.openCustomer"):
            self.assertIn(tok, src, f"Missing {tok} in sales.js")

    def test_app_ctrl_k_palette_erp_indexing(self):
        src = _read(os.path.join(JS_DIR, "app.js"))
        self.assertIn("ErpDrawer360.searchPaletteItems", src)
        self.assertIn("data-d360-type", src)

    def test_theme_css_drawer_styles(self):
        css = _read(CSS_PATH)
        for tok in (".erp-drawer-backdrop", ".erp-drawer-panel", '[data-theme="light"] .erp-drawer-panel'):
            self.assertIn(tok, css, f"Missing CSS rule {tok} in theme.css")


if __name__ == "__main__":
    unittest.main()
