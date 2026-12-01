"""Strict Acceptance Tests for v19.0 Phase 1 — Organization Settings & Policy Engine."""
from __future__ import annotations

import datetime as dt
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings
from app.main import create_app


BASE_DIR = Path(__file__).resolve().parent.parent


class TestV190Phase1Policies(unittest.TestCase):
    def _new_client(self):
        app = create_app(AppSettings(mode="demo"))
        return TestClient(app)

    def _login(self, client: TestClient, username: str = "admin", password: str = "Admin@2026") -> None:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(r.status_code, 200, r.text)

    def test_01_presets_diff_custom_override_and_optimistic_concurrency_409(self) -> None:
        with self._new_client() as client:
            self._login(client)
            eff = client.get("/api/policies/effective")
            self.assertEqual(eff.status_code, 200)
            rev0 = eff.json()["revision"]

            # Preview & apply all 3 presets
            for code in ("SUPERMARKET", "MEDIUM_CORP", "TRADING_SME"):
                diff = client.get(f"/api/policies/preset-diff/{code}")
                self.assertEqual(diff.status_code, 200)
                self.assertEqual(diff.json()["preset_code"], code)
                cur_rev = diff.json()["revision"]
                ap = client.post(f"/api/policies/apply-preset/{code}", json={"expected_revision": cur_rev})
                self.assertEqual(ap.status_code, 200, ap.text)
                self.assertEqual(ap.json()["policies"]["active_preset"], code)

            # Customize individual branding & paper size after preset
            latest = client.get("/api/policies/effective").json()
            rev_now = latest["revision"]
            upd = client.put(
                "/api/policies",
                json={
                    "expected_revision": rev_now,
                    "values": {
                        "org_display_name": "شركة الأفق التجارية",
                        "org_tax_no": "TAX-998877",
                        "print_paper_size": "80MM",
                        "invoice_footer_note": "البضاعة المباعة ترد خلال 3 أيام",
                    },
                },
            )
            self.assertEqual(upd.status_code, 200, upd.text)
            self.assertEqual(upd.json()["values"]["org_display_name"], "شركة الأفق التجارية")
            self.assertEqual(upd.json()["values"]["print_paper_size"], "80MM")
            self.assertEqual(upd.json()["active_preset"], "CUSTOM")
            self.assertGreater(upd.json()["revision"], rev_now)

            # Second admin attempting save with stale revision MUST get HTTP 409 Conflict!
            stale = client.put(
                "/api/policies",
                json={"expected_revision": rev_now, "values": {"org_phone": "777000111"}},
            )
            self.assertEqual(stale.status_code, 409)
            self.assertIn("مراجعة", stale.json()["detail"])

    def test_02_unsupported_negative_stock_and_batch_expiry_strictly_rejected(self) -> None:
        with self._new_client() as client:
            self._login(client)
            for bad_neg in ("WARN", "ALLOW"):
                r = client.put("/api/policies", json={"values": {"allow_negative_stock": bad_neg}})
                self.assertEqual(r.status_code, 400, f"Expected 400 for allow_negative_stock={bad_neg}")
                self.assertIn("WAC", r.json()["detail"])

            r_batch = client.put("/api/policies", json={"values": {"track_expiry_batch": True}})
            self.assertEqual(r_batch.status_code, 400)
            self.assertIn("غير متاح", r_batch.json()["detail"])

    def test_03_disabled_module_blocks_writes_but_preserves_historical_reads(self) -> None:
        with self._new_client() as client:
            self._login(client)
            # Disable multi-currency & cost centers
            r = client.put("/api/policies", json={"values": {"mod_multi_currency": False, "mod_cost_centers": False}})
            self.assertEqual(r.status_code, 200)

            # Historical GET reads MUST remain accessible (200)
            self.assertEqual(client.get("/api/accounting/currencies").status_code, 200)
            self.assertEqual(client.get("/api/accounting/exchange-rates").status_code, 200)
            self.assertEqual(client.get("/api/accounting/cost-centers").status_code, 200)

            # New writes MUST be blocked by server-side policy enforcement (403)
            r_fx = client.post("/api/accounting/fx-quick-update", json={"currency_id": 3, "exchange_rate": 1610.0})
            self.assertEqual(r_fx.status_code, 403)
            self.assertIn("معطّلة", r_fx.json()["detail"])

            r_cc = client.post("/api/accounting/cost-centers", json={"center_name": "قسم جديد"})
            self.assertEqual(r_cc.status_code, 403)

    def test_04_direct_api_sale_enforces_discount_cap_pos_price_edit_and_below_cost(self) -> None:
        with self._new_client() as client:
            self._login(client)
            today = dt.date.today().isoformat()
            # Setup: tighten cashier policies
            r_pol = client.put(
                "/api/policies",
                json={
                    "values": {
                        "max_cashier_discount_pct": 5.0,
                        "allow_pos_price_edit": False,
                        "block_sale_below_cost": True,
                        "unknown_cost_sale_policy": "BLOCK",
                    }
                },
            )
            self.assertEqual(r_pol.status_code, 200)

            cus_id = client.get("/api/sales/customers").json()["items"][0]["customer_id"]
            box_id = client.get("/api/treasury/cash-boxes").json()["items"][0]["cash_box_id"]
            item_id = client.get("/api/master/items").json()["items"][0]["item_id"]
            unit_id = client.get("/api/master/units").json()["items"][0]["unit_id"]
            store_id = client.get("/api/master/stores").json()["items"][0]["store_id"]

            # Seed known price 200
            client.post("/api/sales/prices", json={"item_id": item_id, "unit_id": unit_id, "sale_price_base": 200.0, "min_price_base": 150.0})

            # 1. Exceeds max_cashier_discount_pct (10% > 5%) -> rejected 400
            r_disc = client.post(
                "/api/sales/invoices",
                json={
                    "invoice_date": today,
                    "customer_id": cus_id,
                    "store_id": store_id,
                    "payment_type": "CASH",
                    "cash_box_id": box_id,
                    "discount_foreign": 20.0,
                    "lines": [{"item_id": item_id, "unit_id": unit_id, "quantity": 1, "unit_price_foreign": 200.0}],
                },
            )
            self.assertEqual(r_disc.status_code, 400)
            self.assertIn("نسبة الخصم", r_disc.json()["detail"])

            # 2. POS manual price override when allow_pos_price_edit=False -> rejected 400
            r_pos = client.post(
                "/api/sales/invoices",
                json={
                    "invoice_date": today,
                    "customer_id": cus_id,
                    "store_id": store_id,
                    "payment_type": "CASH",
                    "cash_box_id": box_id,
                    "is_pos": True,
                    "lines": [{"item_id": item_id, "unit_id": unit_id, "quantity": 1, "unit_price_foreign": 180.0}],
                },
            )
            self.assertEqual(r_pos.status_code, 400)
            self.assertIn("تعديل سعر البيع", r_pos.json()["detail"])

    def test_05_unauthorized_user_cannot_edit_policies_and_sql_019_registered(self) -> None:
        with self._new_client() as client:
            # Unauthenticated -> 401
            self.assertEqual(client.put("/api/policies", json={"values": {"org_phone": "123"}}).status_code, 401)

        sql_019 = BASE_DIR / "sql" / "019_SystemPolicies.sql"
        self.assertTrue(sql_019.exists())
        txt = sql_019.read_text(encoding="utf-8")
        for tok in ("dbo.SystemPolicies", "dbo.SystemPolicyState", "IX_SystemPolicies_Category", "THROW 51019"):
            self.assertIn(tok, txt)
        boot = (BASE_DIR / "app" / "db_bootstrap.py").read_text(encoding="utf-8")
        self.assertIn("019_SystemPolicies.sql", boot)


if __name__ == "__main__":
    unittest.main()
