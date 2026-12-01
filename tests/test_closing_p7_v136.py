"""Comprehensive ERP Phase 7 (v13.6) FX Revaluation (IAS 21) & Fiscal Year-End Closing Tests.

Covers:
  1. IAS 21 FX Revaluation preview & execute (100 USD @ 500 -> closing rate 550 -> +5,000 FX Gain in 4202)
  2. Rejecting FX Revaluation on Base Currency (HTTP 400)
  3. Fiscal Year-End Closing preview & execute:
     - Zeros out all P&L accounts (post-closing Income Statement == 0)
     - Transfers exact Net Income (+5,000) to Retained Earnings (3103)
     - Balance Sheet remains 100% balanced (Assets == Liabilities + Equity, unclosed_net_income == 0)
     - Locks all 12 periods & FiscalYear (blocks any backdated posting & double closing -> HTTP 400)
  4. Strict RBAC enforcement (403) + SQL 012 & closing.js UI contracts
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ["MOIT_INV_MODE"] = "demo"

from fastapi.testclient import TestClient

from app.main import create_app


class TestERPPhase7Closing(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200)
        self.headers = {"X-CSRF-Token": self.client.cookies.get("csrf_token", "")}

        self.accounts = self.client.get("/api/accounting/accounts").json()["items"]
        self.currencies = self.client.get("/api/accounting/currencies").json()["items"]
        self.boxes = self.client.get("/api/treasury/cash-boxes").json()["items"]
        self.fys = self.client.get("/api/accounting/fiscal-years").json()["items"]

    def tearDown(self) -> None:
        self.client.close()

    def test_01_fx_revaluation_and_fiscal_year_end_closing(self) -> None:
        cash_acc = self.boxes[0]["account_id"]
        capital = next(a for a in self.accounts if a["is_posting"] and a["root_type"] == "EQUITY")
        base_cur = next(c for c in self.currencies if c["is_base"])
        fx_cur = next(c for c in self.currencies if not c["is_base"])
        fy_id = self.fys[0]["fiscal_year_id"]

        # 1. Reject FX Revaluation on Base Currency
        r_base = self.client.get("/api/closing/fx-reval/preview", params={
            "currency_id": base_cur["currency_id"], "reval_date": "2026-12-31", "closing_rate": 1.0,
        })
        self.assertEqual(r_base.status_code, 400)

        # 2. Post foreign-currency monetary asset: 100 USD @ 500 = 50,000
        r_jv = self.client.post("/api/gl/journals", json={
            "journal_date": "2026-06-15", "description": "إيداع نقدي بالعملة الأجنبية",
            "lines": [
                {"account_id": cash_acc, "currency_id": fx_cur["currency_id"], "exchange_rate": 500.0, "debit_foreign": 100.0, "credit_foreign": 0},
                {"account_id": capital["account_id"], "currency_id": fx_cur["currency_id"], "exchange_rate": 500.0, "debit_foreign": 0, "credit_foreign": 100.0},
            ],
        }, headers=self.headers)
        self.assertEqual(r_jv.status_code, 200, r_jv.text)

        # 3. Preview & Execute FX Revaluation at closing rate 550 -> +5,000 FX Gain!
        prev_fx = self.client.get("/api/closing/fx-reval/preview", params={
            "currency_id": fx_cur["currency_id"], "reval_date": "2026-12-31", "closing_rate": 550.0,
        }).json()
        self.assertTrue(prev_fx["has_adjustments"])
        self.assertAlmostEqual(prev_fx["total_gain_loss_base"], 5000.0, places=4)

        # The requested automatic reversal needs an open next-year posting period.
        next_year = self.client.post("/api/accounting/fiscal-years", json={
            "year_code":"FY27", "year_name":"2027", "start_date":"2027-01-01", "end_date":"2027-12-31",
        })
        self.assertEqual(next_year.status_code, 200, next_year.text)
        r_exec_fx = self.client.post("/api/closing/fx-reval/execute", json={
            "currency_id": fx_cur["currency_id"], "reval_date": "2026-12-31", "closing_rate": 550.0, "notes": "تقييم نهاية العام",
        }, headers=self.headers)
        self.assertEqual(r_exec_fx.status_code, 200, r_exec_fx.text)
        self.assertAlmostEqual(r_exec_fx.json()["run"]["gain_loss_base"], 5000.0, places=4)

        # 4. Preview & Execute Fiscal Year-End Closing
        prev_yr = self.client.get("/api/closing/year-end/preview", params={"fiscal_year_id": fy_id}).json()
        self.assertTrue(prev_yr["can_close"])
        self.assertAlmostEqual(prev_yr["net_income_base"], 5000.0, places=4)

        r_cls = self.client.post("/api/closing/year-end/execute", json={
            "fiscal_year_id": fy_id, "notes": "إقفال سنوي 2026",
        }, headers=self.headers)
        self.assertEqual(r_cls.status_code, 200, r_cls.text)
        self.assertAlmostEqual(r_cls.json()["closing"]["net_income_base"], 5000.0, places=4)

        # 5. Post-closing invariants:
        # (a) Income Statement is zeroed out!
        inc_after = self.client.get("/api/fin-reports/income-statement", params={"date_from": "2026-01-01", "date_to": "2026-12-31"}).json()
        self.assertAlmostEqual(inc_after["net_income"], 0.0, places=4)

        # (b) Balance Sheet is 100% balanced, unclosed_net_income == 0, Retained Earnings (3103) == 5,000!
        bs_after = self.client.get("/api/fin-reports/balance-sheet", params={"as_of_date": "2026-12-31"}).json()
        self.assertTrue(bs_after["is_balanced"])
        self.assertAlmostEqual(bs_after["unclosed_net_income"], 0.0, places=4)
        re_line = next(e for e in bs_after["equity"] if e["account_code"] == "3103")
        self.assertAlmostEqual(re_line["amount_base"], 5000.0, places=4)

        # (c) Any attempt to post into closed year 2026 is strictly rejected (400)
        r_back = self.client.post("/api/gl/journals", json={
            "journal_date": "2026-11-15", "description": "قيد مرفوض في سنة مقفلة",
            "lines": [
                {"account_id": cash_acc, "debit_foreign": 100, "credit_foreign": 0},
                {"account_id": capital["account_id"], "debit_foreign": 0, "credit_foreign": 100},
            ],
        }, headers=self.headers)
        self.assertEqual(r_back.status_code, 400)

        # (d) Double closing is rejected (400)
        self.assertEqual(self.client.post("/api/closing/year-end/execute", json={"fiscal_year_id": fy_id}, headers=self.headers).status_code, 400)

    def test_02_rbac_and_contracts(self) -> None:
        r_u = self.client.post("/api/master/users", json={
            "username": "cls_noperm",
            "full_name": "مستخدم بدون صلاحية إقفال",
            "password": "Pass@2026",
            "is_admin": False,
            "is_active": True,
        }, headers=self.headers)
        self.assertEqual(r_u.status_code, 200)

        c2 = TestClient(self.app)
        try:
            self.assertEqual(c2.post("/api/auth/login", json={"username": "cls_noperm", "password": "Pass@2026"}).status_code, 200)
            self.assertEqual(c2.get("/api/closing/fx-reval/history").status_code, 403)
            self.assertEqual(c2.get("/api/closing/year-end/history").status_code, 403)
        finally:
            c2.close()

        root = Path(__file__).resolve().parent.parent
        sql_txt = (root / "sql" / "012_FiscalClosing.sql").read_text(encoding="utf-8")
        self.assertIn("dbo.FxRevaluationRuns", sql_txt)
        self.assertIn("dbo.FiscalClosingRuns", sql_txt)
        js_txt = (root / "static" / "js" / "closing.js").read_text(encoding="utf-8")
        self.assertIn("window.FiscalClosingUI", js_txt)
        for banned in ("alert(", "confirm(", "prompt("):
            self.assertNotIn(banned, js_txt)


if __name__ == "__main__":
    unittest.main()
