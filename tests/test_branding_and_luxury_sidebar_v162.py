"""Regression tests for v16.2 Executive ERP Branding & Luxury Collapsible Accordion Sidebar."""
import os
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(BASE, rel), encoding="utf-8") as fh:
        return fh.read()


class TestBrandingAndLuxurySidebarV162(unittest.TestCase):
    def test_executive_erp_branding_updated(self):
        idx = _read("static/index.html")
        sov = _read("static/js/fx-sovereign.js")
        self.assertIn("الحسابات والمخازن والأرشفة", idx)
        self.assertIn("40 شاشة", idx)
        self.assertIn("المنظومة الموحدة للحسابات والمخازن والأرشفة", sov)
        self.assertIn("40 شاشة", sov)
        self.assertNotIn("21 شاشة متكاملة", sov)

    def test_luxury_accordion_and_domain_switcher_present(self):
        app_js = _read("static/js/app.js")
        css = _read("static/css/theme.css")
        for tok in ("nav-domain-bar", "nav-domain-pill", "navQuickFilter", "nav-acc-group", "nav-acc-head", "SCREEN_ICONS", "SCREEN_TITLE_POLISH"):
            self.assertIn(tok, app_js, f"Missing {tok} in app.js")
        for tok in (".nav-domain-bar", ".nav-domain-pill.active", ".nav-acc-group.open", ".nav-quick-filter"):
            self.assertIn(tok, css, f"Missing {tok} in theme.css")


if __name__ == "__main__":
    unittest.main()
