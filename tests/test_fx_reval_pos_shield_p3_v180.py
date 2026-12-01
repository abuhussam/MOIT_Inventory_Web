"""Deep Accounting Regression Tests for v18.0 Phase 3 — Auto-Reversing FX Revaluation (IAS 21.23) & POS Pricing Shield (IAS 2)."""
from __future__ import annotations

import datetime as dt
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


class TestFxRevalAndPosShieldPhase3(unittest.TestCase):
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
        self.inv_acc = next(a["account_id"] for a in accts if a["account_code"].startswith("1105") and a["is_posting"])
        self.cap_acc = next(a["account_id"] for a in accts if a["account_code"] == "3101")

    def test_01_monetary_only_excludes_inventory_and_creates_auto_reversal_next_day(self) -> None:
        reval_date = f"{self.yr}-06-30"
        expected_rev_date = f"{self.yr}-07-01"

        # Post $100 to Monetary Cash (110101) AND $100 to Non-Monetary Inventory (110501) @ 1600
        self.gl.create_journal(
            journal_date=f"{self.yr}-06-15",
            description="قيد اختبار نقدي ومخزوني بالدولار",
            lines=[
                {"account_id": self.cash_acc, "currency_id": 3, "exchange_rate": 1600.0, "debit_foreign": 100.0, "credit_foreign": 0.0, "line_notes": "نقدي"},
                {"account_id": self.inv_acc, "currency_id": 3, "exchange_rate": 1600.0, "debit_foreign": 100.0, "credit_foreign": 0.0, "line_notes": "مخزون غير نقدي"},
                {"account_id": self.cap_acc, "currency_id": 3, "exchange_rate": 1600.0, "debit_foreign": 0.0, "credit_foreign": 200.0, "line_notes": "رأس مال"},
            ],
            actor_id=1,
            branch_id=1,
            status_val="POSTED",
        )

        # Preview at closing rate 1650 -> ONLY Cash (110101) should be revalued (+5,000); Inventory (110501) MUST be excluded!
        prev = self.closing.preview_fx_revaluation(currency_id=3, reval_date=reval_date, closing_rate=1650.0)
        acc_ids = [it["account_id"] for it in prev["items"]]
        self.assertIn(self.cash_acc, acc_ids)
        self.assertNotIn(self.inv_acc, acc_ids)
        self.assertAlmostEqual(prev["total_gain_loss_base"], 5000.0, places=4)
        self.assertEqual(prev["next_day_reverse_date"], expected_rev_date)

        # Execute with auto_reverse=True -> creates primary FX_REVAL + next-day FX_REVAL_REV journal
        run = self.closing.execute_fx_revaluation(currency_id=3, reval_date=reval_date, closing_rate=1650.0, actor_id=1, auto_reverse=True)
        self.assertIsNotNone(run["auto_reverse_journal_id"])
        self.assertEqual(run["auto_reverse_date"], expected_rev_date)

        primary_jv = self.gl.get_journal_detail(run["journal_id"])
        rev_jv = self.gl.get_journal_detail(run["auto_reverse_journal_id"])
        self.assertEqual(rev_jv["journal_date"], expected_rev_date)
        self.assertAlmostEqual(primary_jv["total_debit_base"], 5000.0, places=4)
        self.assertAlmostEqual(rev_jv["total_debit_base"], 5000.0, places=4)

        # Verify exact mirror: net effect on Cash across June 30 + July 1 = 0.0000
        net_cash_delta = sum(
            (ln["debit_base"] - ln["credit_base"])
            for ln in (primary_jv["lines"] + rev_jv["lines"])
            if ln["account_id"] == self.cash_acc
        )
        self.assertAlmostEqual(net_cash_delta, 0.0, places=4)

        # Duplicate revaluation guard on exact same (currency, date, branch)
        with self.assertRaises(ValueError) as dup_ctx:
            self.closing.execute_fx_revaluation(currency_id=3, reval_date=reval_date, closing_rate=1660.0, actor_id=1)
        self.assertIn("مسبقاً", str(dup_ctx.exception))

    def test_02_pos_live_fx_reference_pricing_shield_preserves_historical_wac(self) -> None:
        item = self.master.list_items()[0]
        item_id = int(item["item_id"])
        unit_id = int(self.master.list_units()[0]["unit_id"])
        # Record initial WAC snapshot (must remain completely untouched!)
        wac_before = next((c for c in self.purchasing.list_item_costs("") if int(c["item_id"]) == item_id), None)
        wac_val_before = float(wac_before["avg_cost_base"]) if wac_before else 0.0

        # Configure item price in reference currency USD ($10)
        self.sales.upsert_item_price(
            item_id=item_id,
            unit_id=unit_id,
            sale_price_base=16000.0,
            min_price_base=15000.0,
            actor_id=1,
            pricing_currency_id=3,  # USD
            pricing_unit_price=10.0,
        )
        # Initial USD SELL rate is 1605 -> 10 * 1605 = 16,050 YER
        r1 = self.sales.resolve_item_price(item_id, unit_id)
        self.assertEqual(r1["source"], "LIVE_FX_REF")
        self.assertAlmostEqual(r1["sale_price_base"], 16050.0, places=4)

        # Minute-later intraday FX jump to SELL = 1700 -> POS price automatically updates to 17,000 YER!
        self.acct.quick_update_exchange_rate(currency_id=3, exchange_rate=1695.0, buy_rate=1690.0, sell_rate=1700.0, actor_id=1)
        r2 = self.sales.resolve_item_price(item_id, unit_id)
        self.assertAlmostEqual(r2["sale_price_base"], 17000.0, places=4)
        self.assertEqual(r2["live_fx_rate"], 1700.0)

        # Historical WAC MUST NOT be modified by FX changes (IAS 2)
        wac_after = next((c for c in self.purchasing.list_item_costs("") if int(c["item_id"]) == item_id), None)
        wac_val_after = float(wac_after["avg_cost_base"]) if wac_after else 0.0
        self.assertAlmostEqual(wac_val_before, wac_val_after, places=6)

    def test_03_sql_015_and_ui_artifacts_phase3(self) -> None:
        sql_txt = (BASE_DIR / "sql" / "015_IntradayFxAndPeriodControls.sql").read_text(encoding="utf-8")
        for tok in ("IsMonetary", "AutoReverseJournalId", "AutoReverseDate", "PricingCurrencyId", "PricingUnitPrice"):
            self.assertIn(tok, sql_txt)
        cls_js = (BASE_DIR / "static" / "js" / "closing.js").read_text(encoding="utf-8")
        self.assertIn("fxAutoRevChk", cls_js)
        self.assertIn("auto_reverse_journal_no", cls_js)


if __name__ == "__main__":
    unittest.main()
