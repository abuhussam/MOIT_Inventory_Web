"""Regression tests for ERP UI/UX Upgrade Phase 2 (v15.3):
Smart Input Precision (ErpInputPro), Arabic-Indic digit normalization, Inline Validation,
Arabic Tafqeet, Keyboard Shortcuts (Alt+N, F2, Ctrl+Enter, POS Barcode Enter), and Pre-Flight Checklist.
"""
import os
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS_DIR = os.path.join(BASE, "static", "js")
CSS_PATH = os.path.join(BASE, "static", "css", "theme.css")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class TestUiPhase2InputPro(unittest.TestCase):
    def test_erp_input_pro_exports(self):
        src = _read(os.path.join(JS_DIR, "erp-ui-pro.js"))
        for sym in (
            "window.ErpInputPro",
            "normalizeDigits",
            "attachDigitNormalizer",
            "setFieldError",
            "clearFieldError",
            "setFieldWarn",
            "bindShortcuts",
            "kbdBarHtml",
            "numberToArabicWords",
        ):
            self.assertIn(sym, src, f"Missing {sym} in erp-ui-pro.js")

    def test_gl_inline_validation_and_shortcuts(self):
        src = _read(os.path.join(JS_DIR, "gl.js"))
        for tok in ("ErpInputPro.kbdBarHtml", "ErpInputPro.bindShortcuts", "ErpInputPro.setFieldError", "ErpInputPro.setFieldWarn", "onAltN", "onF2"):
            self.assertIn(tok, src, f"Missing {tok} in gl.js")

    def test_treasury_tafqeet_and_cheque_validation(self):
        src = _read(os.path.join(JS_DIR, "treasury.js"))
        for tok in ("vchTafqeetBox", "numberToArabicWords", "ErpInputPro.setFieldError", "تاريخ استحقاق الشيك إلزامي"):
            self.assertIn(tok, src, f"Missing {tok} in treasury.js")

    def test_purchasing_inline_validation_and_shortcuts(self):
        src = _read(os.path.join(JS_DIR, "purchasing.js"))
        for tok in ("ErpInputPro.kbdBarHtml", "ErpInputPro.bindShortcuts", "ErpInputPro.setFieldError", "تكلفة التوريد تتطلب اختيار الحساب الدائن"):
            self.assertIn(tok, src, f"Missing {tok} in purchasing.js")

    def test_sales_and_pos_barcode_enter_and_shortcuts(self):
        src = _read(os.path.join(JS_DIR, "sales.js"))
        for tok in ("ErpInputPro.kbdBarHtml", "ErpInputPro.bindShortcuts", "ErpInputPro.setFieldError", "e.key !== 'Enter'", "onF2"):
            self.assertIn(tok, src, f"Missing {tok} in sales.js")

    def test_closing_preflight_checklist(self):
        src = _read(os.path.join(JS_DIR, "closing.js"))
        self.assertIn("erp-preflight-list", src)
        self.assertIn("لا يمكن الإقفال السنوي قبل تسوية فرق ميزان المراجعة", src)

    def test_theme_css_phase2_styles(self):
        css = _read(CSS_PATH)
        for tok in (".erp-field-invalid", ".erp-field-warn", ".erp-field-err", ".erp-kbd-bar", ".erp-tafqeet-box", ".erp-preflight-list"):
            self.assertIn(tok, css, f"Missing CSS rule {tok} in theme.css")


if __name__ == "__main__":
    unittest.main()
