"""Regression tests for v16.1 Universal Light & Dark Theme Parity across ALL modals, drawers & popovers."""
import os
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSS_PATH = os.path.join(BASE, "static", "css", "theme.css")
JS_DIR = os.path.join(BASE, "static", "js")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class TestUniversalThemeParityV161(unittest.TestCase):
    def test_light_mode_covers_all_modals_drawers_and_popovers(self):
        css = _read(CSS_PATH)
        for token in (
            "v16.1 UNIVERSAL LIGHT & DARK THEME PARITY",
            '[data-theme="light"] .modal-box',
            '[data-theme="light"] .bip-dialog',
            '[data-theme="light"] .alerts-popover',
            '[data-theme="light"] .item-drawer-panel',
            '[data-theme="light"] .modal-box .input',
            ':root:not([data-theme="light"]) .modal-box',
        ):
            self.assertIn(token, css, f"Missing theme parity rule: {token}")

    def test_ops_archive_barcode_no_hardcoded_dark_modals(self):
        self.assertNotIn("rgba(10,26,36,0.97)", _read(os.path.join(JS_DIR, "ops.js")))
        self.assertNotIn("background:#0B1220;", _read(os.path.join(JS_DIR, "archive.js")))
        self.assertNotIn("background:rgba(15,23,42,0.55);", _read(os.path.join(JS_DIR, "barcode-pro.js")))


if __name__ == "__main__":
    unittest.main()
