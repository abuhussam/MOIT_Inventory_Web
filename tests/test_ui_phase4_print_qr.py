"""Regression tests for ERP UI/UX Upgrade Phase 4 (v15.5):
Official RTL A4 Printouts + Offline QR (qr-offline.js) + Arabic Tafqeet + 80mm POS Thermal Receipt.
"""
import os
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS_DIR = os.path.join(BASE, "static", "js")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class TestUiPhase4PrintQr(unittest.TestCase):
    def test_erp_print_pro_exports(self):
        src = _read(os.path.join(JS_DIR, "erp-ui-pro.js"))
        for sym in (
            "window.ErpPrintPro",
            "buildA4Html",
            "buildPos80Html",
            "printJournal",
            "printVoucher",
            "printPurchaseInvoice",
            "printSalesInvoice",
            "printLedger",
            "printFinancialReport",
            "printPosReceipt80mm",
            "OfflineQR",
            "size: A4 portrait",
            "size: 80mm auto",
        ):
            self.assertIn(sym, src, f"Missing {sym} in erp-ui-pro.js")

    def test_print_buttons_wired_across_all_5_financial_modules(self):
        checks = [
            ("gl.js", ("glPrintJvBtn", "ErpPrintPro.printJournal", "ldgPrintBtn", "ErpPrintPro.printLedger")),
            ("treasury.js", ("vch-print-btn", "ErpPrintPro.printVoucher")),
            ("purchasing.js", ("piPrintBtn", "ErpPrintPro.printPurchaseInvoice")),
            ("sales.js", ("siPrintBtn", "ErpPrintPro.printSalesInvoice", "posPrint80Btn", "ErpPrintPro.printPosReceipt80mm")),
            ("fin-reports.js", ("fsPrintBtn", "agPrintBtn", "ErpPrintPro.printFinancialReport")),
        ]
        for fname, tokens in checks:
            src = _read(os.path.join(JS_DIR, fname))
            for tok in tokens:
                self.assertIn(tok, src, f"Missing {tok} in {fname}")


if __name__ == "__main__":
    unittest.main()
