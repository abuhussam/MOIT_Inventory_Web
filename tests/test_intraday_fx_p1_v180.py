"""Regression & Acceptance Tests for v18.0 Phase 1 — Intraday FX Engine & Safety Guard."""
from __future__ import annotations

import datetime as dt
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.accounting_store import AccountingCoreService
from app.config import AppSettings
from app.db import DemoDataStore
from app.main import create_app


BASE_DIR = Path(__file__).resolve().parent.parent


class TestIntradayFxPhase1(unittest.TestCase):
    def setUp(self) -> None:
        self.store = DemoDataStore()
        self.svc = AccountingCoreService(self.store)

    def test_intraday_minute_level_lookup_and_buy_sell_mid(self) -> None:
        today = dt.date.today().isoformat()
        # Two different intraday rates 2 minutes apart on the same day (USD = currency_id 3)
        r1 = self.svc.add_exchange_rate(
            currency_id=3,
            rate_date=today,
            exchange_rate=1610.0,
            buy_rate=1605.0,
            sell_rate=1615.0,
            effective_at=f"{today} 10:00:00",
            notes="تحديث الساعة 10:00",
            actor_id=1,
            rate_source="QUICK_TICKER",
        )
        r2 = self.svc.add_exchange_rate(
            currency_id=3,
            rate_date=today,
            exchange_rate=1625.0,
            buy_rate=1620.0,
            sell_rate=1630.0,
            effective_at=f"{today} 10:02:00",
            notes="تحديث الساعة 10:02",
            actor_id=1,
            rate_source="QUICK_TICKER",
        )
        self.assertNotEqual(r1["rate_id"], r2["rate_id"])

        # Exact minute-level resolution
        self.assertEqual(self.svc.get_effective_rate(3, today, at_datetime=f"{today} 10:01:00", rate_type="MID"), 1610.0)
        self.assertEqual(self.svc.get_effective_rate(3, today, at_datetime=f"{today} 10:01:00", rate_type="BUY"), 1605.0)
        self.assertEqual(self.svc.get_effective_rate(3, today, at_datetime=f"{today} 10:01:00", rate_type="SELL"), 1615.0)

        self.assertEqual(self.svc.get_effective_rate(3, today, at_datetime=f"{today} 10:02:30", rate_type="MID"), 1625.0)
        self.assertEqual(self.svc.get_effective_rate(3, today, at_datetime=f"{today} 10:02:30", rate_type="BUY"), 1620.0)
        self.assertEqual(self.svc.get_effective_rate(3, today, at_datetime=f"{today} 10:02:30", rate_type="SELL"), 1630.0)

        # Append-Only: all historical rates preserved
        usd_rates = self.svc.list_exchange_rates(currency_id=3)
        self.assertGreaterEqual(len(usd_rates), 3)

    def test_min_max_and_deviation_guard_and_override(self) -> None:
        today = dt.date.today().isoformat()
        # Tighten USD safety bounds: min=1500, max=1800, max_deviation_pct=5%
        self.svc.save_currency(
            {
                "currency_code": "USD",
                "currency_name": "الدولار الأمريكي",
                "symbol": "$",
                "decimal_places": 2,
                "is_active": True,
                "min_rate": 1500.0,
                "max_rate": 1800.0,
                "max_deviation_pct": 5.0,
            },
            actor_id=1,
            currency_id=3,
        )

        # Below MinRate -> rejected in Arabic
        with self.assertRaises(ValueError) as ctx_min:
            self.svc.quick_update_exchange_rate(3, 1400.0, actor_id=1)
        self.assertIn("الحد الأدنى", str(ctx_min.exception))

        # Above MaxRate -> rejected in Arabic
        with self.assertRaises(ValueError) as ctx_max:
            self.svc.quick_update_exchange_rate(3, 1900.0, actor_id=1)
        self.assertIn("الحد الأقصى", str(ctx_max.exception))

        # Within Min/Max (1750) but >5% jump from 1600 (9.375%) -> rejected
        with self.assertRaises(ValueError) as ctx_dev:
            self.svc.quick_update_exchange_rate(3, 1750.0, actor_id=1)
        self.assertIn("يتجاوز الحد الأقصى المسموح", str(ctx_dev.exception))

        # Explicit force_override succeeds and stamps RateSource=OVERRIDE
        ov = self.svc.quick_update_exchange_rate(3, 1750.0, actor_id=1, force_override=True, notes="قفزة سوق معتمدة")
        self.assertEqual(ov["rate_source"], "OVERRIDE")
        self.assertEqual(ov["exchange_rate"], 1750.0)
        self.assertEqual(self.svc.get_effective_rate(3, today), 1750.0)

    def test_api_endpoints_and_audit_trail(self) -> None:
        cfg = AppSettings(mode="demo")
        app = create_app(cfg)
        with TestClient(app) as client:
            login = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
            self.assertEqual(login.status_code, 200)

            ticker_res = client.get("/api/accounting/fx-live-ticker")
            self.assertEqual(ticker_res.status_code, 200)
            tdata = ticker_res.json()
            self.assertTrue(tdata["ok"])
            self.assertEqual(tdata["base_currency"]["currency_code"], "YER")
            self.assertGreaterEqual(len(tdata["rates"]), 2)

            upd = client.post(
                "/api/accounting/fx-quick-update",
                json={"currency_id": 3, "exchange_rate": 1620.0, "buy_rate": 1615.0, "sell_rate": 1625.0, "notes": "تحديث لحظي"},
            )
            self.assertEqual(upd.status_code, 200)
            udata = upd.json()
            self.assertEqual(udata["item"]["exchange_rate"], 1620.0)
            self.assertEqual(udata["item"]["rate_source"], "QUICK_TICKER")

            today = dt.date.today().isoformat()
            eff = client.get(f"/api/accounting/effective-rate?currency_id=3&on_date={today}&rate_type=SELL")
            self.assertEqual(eff.status_code, 200)
            self.assertEqual(eff.json()["exchange_rate"], 1625.0)

            # Out-of-bounds rate rejected with 400 Arabic message
            bad = client.post(
                "/api/accounting/fx-quick-update",
                json={"currency_id": 3, "exchange_rate": 99999.0},
            )
            self.assertEqual(bad.status_code, 400)
            self.assertIn("الحد الأقصى", bad.json()["detail"])

    def test_sql_migration_015_and_ui_presence(self) -> None:
        sql_file = BASE_DIR / "sql" / "015_IntradayFxAndPeriodControls.sql"
        self.assertTrue(sql_file.exists())
        sql_txt = sql_file.read_text(encoding="utf-8")
        for col in ("MinRate", "MaxRate", "MaxDeviationPct", "EffectiveAt", "BuyRate", "SellRate", "RateSource", "IX_ExchangeRates_Currency_EffectiveAt"):
            self.assertIn(col, sql_txt)
        boot_txt = (BASE_DIR / "app" / "db_bootstrap.py").read_text(encoding="utf-8")
        self.assertIn("015_IntradayFxAndPeriodControls.sql", boot_txt)

        idx_txt = (BASE_DIR / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="fxLiveTickerBtn"', idx_txt)
        self.assertIn('id="fxQuickPop"', idx_txt)


if __name__ == "__main__":
    unittest.main()
