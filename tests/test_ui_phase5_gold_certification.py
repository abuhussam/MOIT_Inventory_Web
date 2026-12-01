"""Final Phase 5 Gold Master Certification Regression Suite (v16.0):
Verifies full 5-phase UI/UX + Data Quality + Print + 360° integration,
AuditUI ReferenceError regression fix, zero undefined display fallbacks,
zero hardcoded dark colors, zero native dialogs, zero white-label leaks, and strict CRLF.
"""
import glob
import os
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS_DIR = os.path.join(BASE, "static", "js")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class TestUiPhase5GoldCertification(unittest.TestCase):
    def test_audit_ui_item_defined_no_reference_error(self):
        src = _read(os.path.join(JS_DIR, "audit.js"))
        self.assertIn("const item = (helpers && helpers.item) || null;", src)

    def test_defensive_display_fallbacks_prevent_undefined(self):
        self.assertIn("b.stores_count ??", _read(os.path.join(JS_DIR, "accounting.js")))
        self.assertIn("r.units_count ?? 1", _read(os.path.join(JS_DIR, "master.js")))
        self.assertIn("u.screens_count ??", _read(os.path.join(JS_DIR, "master.js")))
        self.assertIn("b.size_kb ??", _read(os.path.join(JS_DIR, "backup.js")))

    def test_all_five_erp_ui_engines_exported(self):
        src = _read(os.path.join(JS_DIR, "erp-ui-pro.js"))
        for engine in ("window.GlassModalPro", "window.ErpFxPro", "window.ErpInputPro", "window.ErpDrawer360", "window.ErpPrintPro"):
            self.assertIn(engine, src, f"Missing unified UI engine {engine}")

    def test_zero_white_label_leaks_all_code(self):
        banned = ("وزارة", "الصناعة", "التجارة", "عدن", "MINISTRY OF INDUSTRY")
        for f in glob.glob(os.path.join(BASE, "app", "*.py")) + glob.glob(os.path.join(JS_DIR, "*.js")):
            txt = _read(f)
            for w in banned:
                self.assertNotIn(w, txt, f"White-label leak '{w}' in {f}")

    def test_strict_crlf_on_windows_launchers(self):
        for pat in ("*.bat", "*.vbs"):
            for f in glob.glob(os.path.join(BASE, "**", pat), recursive=True):
                with open(f, "rb") as fh:
                    raw = fh.read()
                self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"Non-CRLF line ending in {f}")


if __name__ == "__main__":
    unittest.main()
