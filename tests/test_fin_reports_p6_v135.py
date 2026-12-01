"""Comprehensive ERP Phase 6 (v13.5) Financial Statements & AR/AP Aging Tests.

Verifies exact IFRS accounting identities across an end-to-end cycle:
  1. Capital (50,000) + Credit Purchase (1,000) + Credit Sale (800, COGS 400) + Operating Expense (100)
  2. Trial Balance: is_balanced == True, Closing Debit == Closing Credit
  3. Income Statement: Revenue=800, COGS=400, GrossProfit=400, OpEx=100, NetIncome=300
  4. Balance Sheet: Assets == Liabilities + Equity (including Unclosed NetIncome=300)
  5. AR & AP Aging: exact 5-bucket overdue classification
  6. RTL Excel export for all 4 report types + strict RBAC (403) + SQL/UI contracts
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


class TestERPPhase6FinancialReports(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200)
        self.headers = {"X-CSRF-Token": self.client.cookies.get("csrf_token", "")}

        self.accounts = self.client.get("/api/accounting/accounts").json()["items"]
        self.boxes = self.client.get("/api/treasury/cash-boxes").json()["items"]
        self.stores = [s for s in self.client.get("/api/master/stores").json()["items"] if s["is_leaf"] and s["is_active"]]
        self.items = self.client.get("/api/master/items?page=1&page_size=50").json()["items"]
        self.units = self.client.get("/api/master/units").json()["items"]
        self.cost_centers = self.client.get("/api/accounting/cost-centers").json()["items"]

    def tearDown(self) -> None:
        self.client.close()

    def test_01_full_cycle_trial_balance_income_balance_sheet_aging_excel(self) -> None:
        cash_acc = self.boxes[0]["account_id"]
        capital = next(a for a in self.accounts if a["is_posting"] and a["root_type"] == "EQUITY")
        opex = next(a for a in self.accounts if a["is_posting"] and a["root_type"] == "EXPENSE" and a["account_code"] != "5101")
        store_id = self.stores[0]["store_id"]
        item1 = self.items[0]
        unit_id = item1.get("base_unit_id") or item1.get("default_unit_id") or self.units[0]["unit_id"]

        # 1. Capital injection: 50,000
        r_cap = self.client.post("/api/gl/journals", json={
            "journal_date": "2026-01-05", "description": "إيداع رأس المال",
            "lines": [
                {"account_id": cash_acc, "debit_foreign": 50000, "credit_foreign": 0},
                {"account_id": capital["account_id"], "debit_foreign": 0, "credit_foreign": 50000},
            ],
        }, headers=self.headers)
        self.assertEqual(r_cap.status_code, 200)

        # 2. Credit Purchase: 10 units @ 100 = 1,000 (due 2026-01-10)
        r_pi = self.client.post("/api/purchasing/invoices", json={
            "supplier_id": 1, "store_id": store_id, "invoice_date": "2026-01-10", "due_date": "2026-01-10",
            "payment_type": "CREDIT",
            "lines": [{"item_id": item1["item_id"], "unit_id": unit_id, "quantity": 10, "unit_price_foreign": 100}],
        }, headers=self.headers)
        self.assertEqual(r_pi.status_code, 200)

        # 3. Credit Sale: 4 units @ 200 = 800, COGS = 400 (due 2026-01-15)
        r_si = self.client.post("/api/sales/invoices", json={
            "customer_id": 1, "store_id": store_id, "invoice_date": "2026-01-15", "due_date": "2026-01-15",
            "payment_type": "CREDIT",
            "lines": [{"item_id": item1["item_id"], "unit_id": unit_id, "quantity": 4, "unit_price_foreign": 200}],
        }, headers=self.headers)
        self.assertEqual(r_si.status_code, 200)

        # 4. Operating Expense Cash Payment: 100
        r_exp = self.client.post("/api/treasury/vouchers", json={
            "voucher_type": "PAYMENT", "payment_method": "CASH", "voucher_date": "2026-01-20",
            "cash_box_id": self.boxes[0]["cash_box_id"], "counter_account_id": opex["account_id"],
            "cost_center_id": self.cost_centers[0]["cost_center_id"],
            "amount_foreign": 100, "description": "مصروف كهرباء",
        }, headers=self.headers)
        self.assertEqual(r_exp.status_code, 200)

        # Verify 1: Trial Balance
        tb = self.client.get("/api/fin-reports/trial-balance", params={"date_from": "2026-01-01", "date_to": "2026-01-31"}).json()
        self.assertTrue(tb["is_balanced"])
        self.assertAlmostEqual(tb["totals"]["closing_debit"], tb["totals"]["closing_credit"], places=4)

        # Verify 2: Income Statement
        inc = self.client.get("/api/fin-reports/income-statement", params={"date_from": "2026-01-01", "date_to": "2026-01-31"}).json()
        self.assertAlmostEqual(inc["total_revenue"], 800.0, places=4)
        self.assertAlmostEqual(inc["total_cogs"], 400.0, places=4)
        self.assertAlmostEqual(inc["gross_profit"], 400.0, places=4)
        self.assertAlmostEqual(inc["total_operating_expenses"], 100.0, places=4)
        self.assertAlmostEqual(inc["net_income"], 300.0, places=4)

        # Verify 3: Balance Sheet (Assets == Liabilities + Equity)
        bs = self.client.get("/api/fin-reports/balance-sheet", params={"as_of_date": "2026-01-31"}).json()
        self.assertTrue(bs["is_balanced"])
        self.assertAlmostEqual(bs["unclosed_net_income"], 300.0, places=4)
        self.assertAlmostEqual(bs["total_assets"], bs["total_liabilities_and_equity"], places=4)
        # Assets = Cash(49,900) + Inventory(600) + AR(800) = 51,300
        self.assertAlmostEqual(bs["total_assets"], 51300.0, places=4)

        # Verify 4: AR & AP Aging as of 2026-03-01 (45 days & 50 days overdue -> d31_60 bucket!)
        ar = self.client.get("/api/fin-reports/aging", params={"party_type": "CUSTOMERS", "as_of_date": "2026-03-01"}).json()
        self.assertAlmostEqual(ar["totals"]["d31_60"], 800.0, places=4)
        ap = self.client.get("/api/fin-reports/aging", params={"party_type": "SUPPLIERS", "as_of_date": "2026-03-01"}).json()
        self.assertAlmostEqual(ap["totals"]["d31_60"], 1000.0, places=4)

        # Verify 5: RTL Excel Export for all 4 report types
        for rt in ("trial_balance", "income_statement", "balance_sheet", "aging"):
            r_xl = self.client.get("/api/fin-reports/export-excel", params={
                "report_type": rt, "date_from": "2026-01-01", "date_to": "2026-01-31", "as_of_date": "2026-03-01",
            })
            self.assertEqual(r_xl.status_code, 200, f"Excel export failed for {rt}")
            wb = load_workbook(io.BytesIO(r_xl.content))
            try:
                self.assertTrue(wb.active.views.sheetView[0].rightToLeft)
            finally:
                wb.close()

    def test_02_rbac_and_contracts(self) -> None:
        r_u = self.client.post("/api/master/users", json={
            "username": "fin_noperm",
            "full_name": "مستخدم بدون صلاحية تقارير مالية",
            "password": "Pass@2026",
            "is_admin": False,
            "is_active": True,
        }, headers=self.headers)
        self.assertEqual(r_u.status_code, 200)

        c2 = TestClient(self.app)
        try:
            self.assertEqual(c2.post("/api/auth/login", json={"username": "fin_noperm", "password": "Pass@2026"}).status_code, 200)
            self.assertEqual(c2.get("/api/fin-reports/trial-balance", params={"date_from": "2026-01-01", "date_to": "2026-01-31"}).status_code, 403)
            self.assertEqual(c2.get("/api/fin-reports/income-statement", params={"date_from": "2026-01-01", "date_to": "2026-01-31"}).status_code, 403)
            self.assertEqual(c2.get("/api/fin-reports/balance-sheet", params={"as_of_date": "2026-01-31"}).status_code, 403)
            self.assertEqual(c2.get("/api/fin-reports/aging").status_code, 403)
        finally:
            c2.close()

        root = Path(__file__).resolve().parent.parent
        self.assertIn("vw_GLAccountActivity", (root / "sql" / "011_FinancialReports.sql").read_text(encoding="utf-8"))
        js_txt = (root / "static" / "js" / "fin-reports.js").read_text(encoding="utf-8")
        self.assertIn("window.FinReportsUI", js_txt)
        for banned in ("alert(", "confirm(", "prompt("):
            self.assertNotIn(banned, js_txt)


if __name__ == "__main__":
    unittest.main()
