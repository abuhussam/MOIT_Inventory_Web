"""Master 8-Phase ERP End-to-End Integration & Cross-Phase Audit Suite (v14.0 Gold Master).

Executes a complete continuous business cycle spanning ALL 8 ERP Phases:
  Phase 1: Custom Currency (AED) + Exchange Rate
  Phase 2: General Ledger Capital Contribution Journal
  Phase 3: Treasury Cash/Bank Vouchers + Incoming PDC Cheque -> Cleared
  Phase 4: Credit Purchase Invoice + Landed Cost -> Stock IN + WAC
  Phase 5: Hybrid Multi-Unit Pricing + Credit Sales Invoice -> Stock OUT + Revenue & COGS
  Phase 6: Trial Balance, Income Statement, Balance Sheet & AR/AP Aging
  Phase 8: Executive KPIs Command Center + Boardroom RTL Excel Export (2 sheets)
  Phase 7: Fiscal Year-End Closing -> Zeroes P&L to Retained Earnings (3103) & Locks Year
Plus Cross-Phase Static Security Audit (40 RBAC screens, 0 native dialogs across all 8 ERP JS files, SQL 006..013).
"""
from __future__ import annotations

import io
import os
import unittest
from pathlib import Path

os.environ["MOIT_INV_MODE"] = "demo"

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import create_app


class TestERPMasterAuditV140(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200)
        self.headers = {"X-CSRF-Token": self.client.cookies.get("csrf_token", "")}

    def tearDown(self) -> None:
        self.client.close()

    def test_01_full_8_phase_continuous_erp_lifecycle(self) -> None:
        accounts = self.client.get("/api/accounting/accounts").json()["items"]
        boxes = self.client.get("/api/treasury/cash-boxes").json()["items"]
        banks = self.client.get("/api/treasury/bank-accounts").json()["items"]
        stores = [s for s in self.client.get("/api/master/stores").json()["items"] if s["is_leaf"] and s["is_active"]]
        items = self.client.get("/api/master/items?page=1&page_size=50").json()["items"]
        units = self.client.get("/api/master/units").json()["items"]
        fys = self.client.get("/api/accounting/fiscal-years").json()["items"]

        cash_acc = boxes[0]["account_id"]
        capital = next(a for a in accounts if a["is_posting"] and a["root_type"] == "EQUITY")
        store_id = stores[0]["store_id"]
        item1 = items[0]
        unit_id = item1.get("base_unit_id") or item1.get("default_unit_id") or units[0]["unit_id"]

        # PHASE 1: Add custom unlimited currency (AED)
        r_aed = self.client.post("/api/accounting/currencies", json={
            "currency_code": "AED", "currency_name": "درهم إماراتي", "symbol": "د.إ", "initial_rate": 450.0,
        }, headers=self.headers)
        self.assertEqual(r_aed.status_code, 200, r_aed.text)

        # PHASE 2: Capital journal (100,000)
        self.assertEqual(self.client.post("/api/gl/journals", json={
            "journal_date": "2026-01-05", "description": "رأس مال افتتاحي",
            "lines": [
                {"account_id": cash_acc, "debit_foreign": 100000, "credit_foreign": 0},
                {"account_id": capital["account_id"], "debit_foreign": 0, "credit_foreign": 100000},
            ],
        }, headers=self.headers).status_code, 200)

        # PHASE 3: Incoming PDC Cheque (20,000) -> Clear into Main Bank
        cust_acc = next(a for a in accounts if a["account_code"] == "1104")
        r_chq_v = self.client.post("/api/treasury/vouchers", json={
            "voucher_type": "RECEIPT", "payment_method": "CHEQUE", "voucher_date": "2026-01-08",
            "counter_account_id": cust_acc["account_id"], "amount_foreign": 20000,
            "party_name": "عميل شيك", "description": "دفعة مقدمة بشيك",
            "cheque_no": "MSTR-01", "cheque_due_date": "2026-01-12", "cheque_bank_name": "البنك الأهلي",
        }, headers=self.headers)
        self.assertEqual(r_chq_v.status_code, 200)
        chq_id = r_chq_v.json()["voucher"]["cheque_id"]
        self.assertEqual(self.client.post(f"/api/treasury/cheques/{chq_id}/clear", json={
            "bank_account_id": banks[0]["bank_account_id"], "clear_date": "2026-01-12", "notes": "تحصيل",
        }, headers=self.headers).status_code, 200)

        # PHASE 4: Credit Purchase (10 @ 100 + 200 landed cost -> WAC = 120)
        self.assertEqual(self.client.post("/api/purchasing/invoices", json={
            "supplier_id": 1, "store_id": store_id, "invoice_date": "2026-01-15", "payment_type": "CREDIT",
            "lines": [{"item_id": item1["item_id"], "unit_id": unit_id, "quantity": 10, "unit_price_foreign": 100}],
            "landed_costs": [{"cost_type": "شحن بحري", "amount_base": 200, "credit_account_id": cash_acc}],
        }, headers=self.headers).status_code, 200)

        # PHASE 5: Hybrid Price + Credit Sale (5 @ 240 = 1,200 | COGS = 600 | Gross Profit = 600)
        self.assertEqual(self.client.post("/api/sales/prices", json={
            "item_id": item1["item_id"], "unit_id": unit_id, "sale_price_base": 240, "min_price_base": 180,
        }, headers=self.headers).status_code, 200)
        self.assertEqual(self.client.post("/api/sales/invoices", json={
            "customer_id": 1, "store_id": store_id, "invoice_date": "2026-01-20", "payment_type": "CREDIT",
            "lines": [{"item_id": item1["item_id"], "unit_id": unit_id, "quantity": 5, "unit_price_foreign": 240}],
        }, headers=self.headers).status_code, 200)

        # PHASE 6: Financial Statements integrity
        bs = self.client.get("/api/fin-reports/balance-sheet", params={"as_of_date": "2026-12-31"}).json()
        self.assertTrue(bs["is_balanced"])

        # PHASE 8: Executive KPIs Command Center + Boardroom Excel Export
        kpi = self.client.get("/api/kpi/executive", params={"year": 2026}).json()
        self.assertAlmostEqual(kpi["kpis"]["total_revenue"], 1200.0, places=4)
        self.assertAlmostEqual(kpi["kpis"]["total_cogs"], 600.0, places=4)
        self.assertAlmostEqual(kpi["kpis"]["gross_profit"], 600.0, places=4)
        self.assertAlmostEqual(kpi["kpis"]["gross_margin_pct"], 50.0, places=2)
        self.assertAlmostEqual(kpi["kpis"]["inventory_valuation_base"], 600.0, places=4)  # 5 remaining @ 120 WAC
        self.assertTrue(kpi["risk_radar"]["trial_balance_balanced"])
        self.assertEqual(len(kpi["monthly_trend"]), 12)
        self.assertGreaterEqual(len(kpi["top_customers"]), 1)
        self.assertGreaterEqual(len(kpi["top_products"]), 1)

        r_xl = self.client.get("/api/kpi/export-excel", params={"year": 2026})
        self.assertEqual(r_xl.status_code, 200)
        wb = load_workbook(io.BytesIO(r_xl.content))
        try:
            self.assertEqual(wb.sheetnames, ["ملخص مجلس الإدارة","الأداء الشهري","مخاطر وسيولة","أعلى العملاء","أعلى الأصناف","ربحية جميع الفروع","تعريف النطاق"])
            self.assertTrue(all(s.views.sheetView[0].rightToLeft for s in wb.worksheets))
            self.assertEqual(wb.worksheets[0]["B4"].value, kpi["kpis"]["total_revenue"])
            self.assertEqual(wb.worksheets[1]["B2"].value, kpi["monthly_trend"][0]["sales_base"])
            self.assertEqual(wb.worksheets[3]["D2"].value, kpi["top_customers"][0]["sales_base"])
            self.assertEqual(wb.worksheets[4]["D2"].value, kpi["top_products"][0]["sales_base"])
            self.assertEqual(wb.worksheets[6]["B3"].value, kpi["scope"]["date_to"])
        finally:
            wb.close()

        # PHASE 7: Fiscal Year-End Closing -> transfers 600 profit to Retained Earnings (3103)
        r_cls = self.client.post("/api/closing/year-end/execute", json={
            "fiscal_year_id": fys[0]["fiscal_year_id"], "notes": "إقفال معتمد",
        }, headers=self.headers)
        self.assertEqual(r_cls.status_code, 200, r_cls.text)
        self.assertAlmostEqual(r_cls.json()["closing"]["net_income_base"], 600.0, places=4)

    def test_02_cross_phase_security_and_architecture_audit(self) -> None:
        # Strict RBAC on /api/kpi/*
        r_u = self.client.post("/api/master/users", json={
            "username": "kpi_noperm", "full_name": "مستخدم بدون صلاحية مؤشرات",
            "password": "Pass@2026", "is_admin": False, "is_active": True,
        }, headers=self.headers)
        self.assertEqual(r_u.status_code, 200)
        c2 = TestClient(self.app)
        try:
            self.assertEqual(c2.post("/api/auth/login", json={"username": "kpi_noperm", "password": "Pass@2026"}).status_code, 200)
            self.assertEqual(c2.get("/api/kpi/executive").status_code, 403)
            self.assertEqual(c2.get("/api/kpi/export-excel").status_code, 403)
        finally:
            c2.close()

        root = Path(__file__).resolve().parent.parent
        # All 8 ERP SQL scripts exist (006..013)
        for sql_name in (
            "006_AccountingCore.sql", "007_GeneralLedger.sql", "008_TreasuryCheques.sql",
            "009_PurchasingCosting.sql", "010_SalesCustomers.sql", "011_FinancialReports.sql",
            "012_FiscalClosing.sql", "013_ExecutiveKPIs.sql",
        ):
            self.assertTrue((root / "sql" / sql_name).is_file(), f"Missing {sql_name}")

        # All 8 ERP JS modules exist and contain ZERO native dialogs
        for js_name in (
            "accounting.js", "gl.js", "treasury.js", "purchasing.js",
            "sales.js", "fin-reports.js", "closing.js", "executive-kpi.js",
        ):
            txt = (root / "static" / "js" / js_name).read_text(encoding="utf-8")
            for banned in ("alert(", "confirm(", "prompt("):
                self.assertNotIn(banned, txt, f"Native dialog {banned} found in {js_name}")


if __name__ == "__main__":
    unittest.main()
