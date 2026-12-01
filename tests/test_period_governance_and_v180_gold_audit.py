"""End-to-End 4-Phase Integration & Numerical Precision Audit Tests for v18.0 Certified Gold Master."""
from __future__ import annotations

import datetime as dt
import math
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.accounting_store import AccountingCoreService
from app.closing_store import FiscalClosingService
from app.config import AppSettings
from app.db import DemoDataStore
from app.fin_reports_store import FinancialReportsService
from app.gl_store import GeneralLedgerService
from app.main import create_app
from app.master_store import MasterDataService
from app.ops_store import OperationsService
from app.purchasing_store import PurchasingService
from app.sales_store import SalesService
from app.treasury_store import TreasuryService


BASE_DIR = Path(__file__).resolve().parent.parent


class TestPeriodGovernanceAndV180GoldAudit(unittest.TestCase):
    def setUp(self) -> None:
        self.store = DemoDataStore()
        self.master = MasterDataService(self.store)
        self.ops = OperationsService(self.store, self.master)
        self.acct = AccountingCoreService(self.store)
        self.gl = GeneralLedgerService(self.store, self.acct)
        self.treasury = TreasuryService(self.store, self.acct, self.gl)
        self.purchasing = PurchasingService(self.store, self.master, self.ops, self.acct, self.gl, self.treasury)
        self.sales = SalesService(self.store, self.master, self.ops, self.acct, self.gl, self.treasury, self.purchasing)
        self.fin = FinancialReportsService(self.store, self.acct, self.gl, self.purchasing, self.sales)
        self.closing = FiscalClosingService(self.store, self.acct, self.gl, self.fin)
        self.yr = dt.date.today().year
        accts = self.acct.list_accounts(include_inactive=True)
        self.cash_acc = next(a["account_id"] for a in accts if a["account_code"] == "110101")
        self.cap_acc = next(a["account_id"] for a in accts if a["account_code"] == "3101")

    def _sample_lines(self, amt: float = 100.0) -> list[dict]:
        return [
            {"account_id": self.cash_acc, "currency_id": 1, "exchange_rate": 1.0, "debit_foreign": amt, "credit_foreign": 0.0, "line_notes": "مدين"},
            {"account_id": self.cap_acc, "currency_id": 1, "exchange_rate": 1.0, "debit_foreign": 0.0, "credit_foreign": amt, "line_notes": "دائن"},
        ]

    def test_01_three_state_period_governance_and_irreversible_hard_close(self) -> None:
        # Period 3 = March
        march_date = f"{self.yr}-03-15"
        fy = self.acct.list_fiscal_years()[0]
        p3 = next(p for p in fy["periods"] if p["period_no"] == 3)
        pid = int(p3["period_id"])

        # 1. OPEN -> normal posting succeeds
        jv1 = self.gl.create_journal(march_date, "قيد في فترة مفتوحة", self._sample_lines(100.0), actor_id=1)
        self.assertEqual(jv1["status"], "POSTED")

        # 2. SOFT_CLOSE -> standard posting blocked; allow_soft_close=True succeeds
        st_soft = self.acct.set_period_status(pid, "SOFT_CLOSE", actor_id=1, reason="مراجعة نهاية الشهر")
        self.assertEqual(st_soft["period_status"], "SOFT_CLOSE")
        with self.assertRaises(ValueError) as ctx_soft:
            self.gl.create_journal(march_date, "محاولة عادية في إغلاق مؤقت", self._sample_lines(50.0), actor_id=1)
        self.assertIn("SOFT_CLOSE", str(ctx_soft.exception))

        jv_adj = self.gl.create_journal(march_date, "قيد تسوية معتمد", self._sample_lines(50.0), actor_id=1, allow_soft_close=True)
        self.assertEqual(jv_adj["status"], "POSTED")

        # 3. SOFT_CLOSE -> can reopen back to OPEN
        st_open = self.acct.set_period_status(pid, "OPEN", actor_id=1, reason="إعادة فتح")
        self.assertEqual(st_open["period_status"], "OPEN")

        # 4. HARD_CLOSE -> permanently blocks ALL posting (even allow_soft_close=True) and CANNOT reopen
        st_hard = self.acct.set_period_status(pid, "HARD_CLOSE", actor_id=1, reason="إغلاق نهائي معتمد")
        self.assertEqual(st_hard["period_status"], "HARD_CLOSE")
        with self.assertRaises(ValueError) as ctx_hard:
            self.gl.create_journal(march_date, "محاولة في إغلاق نهائي", self._sample_lines(25.0), actor_id=1, allow_soft_close=True)
        self.assertIn("HARD_CLOSE", str(ctx_hard.exception))

        with self.assertRaises(ValueError) as ctx_reopen:
            self.acct.set_period_status(pid, "OPEN", actor_id=1, reason="محاولة فتح بعد الإغلاق النهائي")
        self.assertIn("HARD_CLOSE", str(ctx_reopen.exception))

    def test_02_coso_posting_date_window_guard(self) -> None:
        today = dt.date.today()
        self.acct.save_posting_window(allowed_backdate_days=5, allowed_future_days=2, actor_id=1)
        # Too far in the past -> blocked
        old_dt = (today - dt.timedelta(days=10)).isoformat()
        with self.assertRaises(ValueError) as ctx_old:
            self.gl.create_journal(old_dt, "قيد قديم خارج النافذة", self._sample_lines(10.0), actor_id=1)
        self.assertIn("أقدم من نافذة السماح", str(ctx_old.exception))

        # Too far in the future -> blocked
        fut_dt = (today + dt.timedelta(days=5)).isoformat()
        with self.assertRaises(ValueError) as ctx_fut:
            self.gl.create_journal(fut_dt, "قيد مستقبلي خارج النافذة", self._sample_lines(10.0), actor_id=1)
        self.assertIn("نافذة السماح المستقبلية", str(ctx_fut.exception))

        # Today -> allowed
        jv_ok = self.gl.create_journal(today.isoformat(), "قيد ضمن النافذة", self._sample_lines(10.0), actor_id=1)
        self.assertEqual(jv_ok["status"], "POSTED")

        # Reset window to unrestricted
        self.acct.save_posting_window(None, None, actor_id=1)

    def test_03_numerical_precision_nan_inf_negative_and_fractional_fx(self) -> None:
        today = dt.date.today().isoformat()
        # NaN, Infinity, zero, negative rates must be rejected cleanly
        for bad_rate in (float("nan"), float("inf"), float("-inf"), 0.0, -500.0):
            with self.assertRaises(ValueError):
                self.acct.add_exchange_rate(3, today, bad_rate, "سعر غير صالح", actor_id=1)

        # High-precision 6-decimal FX rate preserved & rounded accurately (e.g. 1612.345678)
        r = self.acct.add_exchange_rate(3, today, 1612.345678, "دقة 6 خانات", actor_id=1)
        self.assertEqual(r["exchange_rate"], 1612.345678)

        # Balanced fractional foreign journal (33.3333 USD * 1612.345678 = 53744.8022 base)
        jv = self.gl.create_journal(
            today,
            "قيد كسري عالي الدقة",
            [
                {"account_id": self.cash_acc, "currency_id": 3, "exchange_rate": 1612.345678, "debit_foreign": 33.3333, "credit_foreign": 0.0, "line_notes": "دقيق"},
                {"account_id": self.cap_acc, "currency_id": 3, "exchange_rate": 1612.345678, "debit_foreign": 0.0, "credit_foreign": 33.3333, "line_notes": "دقيق"},
            ],
            actor_id=1,
        )
        self.assertAlmostEqual(jv["total_debit_base"], jv["total_credit_base"], places=4)
        self.assertTrue(math.isfinite(jv["total_debit_base"]))

    def test_04_api_3state_periods_and_posting_window_endpoints(self) -> None:
        cfg = AppSettings(mode="demo")
        app = create_app(cfg)
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).status_code, 200)
            pw_get = client.get("/api/accounting/posting-window")
            self.assertEqual(pw_get.status_code, 200)

            pw_put = client.put("/api/accounting/posting-window", json={"allowed_backdate_days": 30, "allowed_future_days": 5})
            self.assertEqual(pw_put.status_code, 200)
            self.assertEqual(pw_put.json()["allowed_backdate_days"], 30)

            # Set period 1 to SOFT_CLOSE then HARD_CLOSE via API
            r_soft = client.put("/api/accounting/fiscal-periods/1", json={"period_status": "SOFT_CLOSE", "reason": "تدقيق"})
            self.assertEqual(r_soft.status_code, 200)
            self.assertEqual(r_soft.json()["item"]["period_status"], "SOFT_CLOSE")

            r_hard = client.put("/api/accounting/fiscal-periods/1", json={"period_status": "HARD_CLOSE", "reason": "إغلاق نهائي"})
            self.assertEqual(r_hard.status_code, 200)
            self.assertEqual(r_hard.json()["item"]["period_status"], "HARD_CLOSE")

            # Reopening HARD_CLOSE via API must return 400 Arabic error
            r_fail = client.put("/api/accounting/fiscal-periods/1", json={"period_status": "OPEN", "reason": "محاولة"})
            self.assertEqual(r_fail.status_code, 400)
            self.assertIn("HARD_CLOSE", r_fail.json()["detail"])

    def test_05_complete_sql_015_and_frontend_parity(self) -> None:
        sql_txt = (BASE_DIR / "sql" / "015_IntradayFxAndPeriodControls.sql").read_text(encoding="utf-8")
        for obj in (
            "MinRate", "MaxRate", "MaxDeviationPct", "EffectiveAt", "BuyRate", "SellRate", "RateSource",
            "InvoiceSettlementAllocations", "IsMonetary", "AutoReverseJournalId", "PricingCurrencyId",
            "PeriodStatus", "StatusReason", "PostingWindowSettings",
        ):
            self.assertIn(obj, sql_txt)
        acct_js = (BASE_DIR / "static" / "js" / "accounting.js").read_text(encoding="utf-8")
        self.assertIn("savePwBtn", acct_js)
        self.assertIn("SOFT_CLOSE", acct_js)
        self.assertIn("HARD_CLOSE", acct_js)


if __name__ == "__main__":
    unittest.main()
