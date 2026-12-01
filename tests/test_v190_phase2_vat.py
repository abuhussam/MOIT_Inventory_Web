"""Strict Acceptance Tests for v19.0 Phase 2 — Value Added Tax (VAT) Engine & Return."""
from __future__ import annotations

import datetime as dt
import unittest
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings
from app.main import create_app


BASE_DIR = Path(__file__).resolve().parent.parent


class TestV190Phase2Vat(unittest.TestCase):
    def _new_client(self) -> TestClient:
        app = create_app(AppSettings(mode="demo"))
        return TestClient(app)

    def _login(self, client: TestClient, username: str = "admin", password: str = "Admin@2026") -> None:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(r.status_code, 200, r.text)

    def _enable_vat(self, client: TestClient, mode: str = "EXCLUSIVE", rate: str = "15.0000") -> None:
        cur = client.get("/api/policies/effective").json()
        rev = cur["revision"]
        r = client.put(
            "/api/policies",
            json={
                "expected_revision": rev,
                "values": {
                    "mod_vat": True,
                    "vat_mode": mode,
                    "default_vat_rate": rate,
                    "org_tax_no": "300012345600003",
                },
            },
        )
        self.assertEqual(r.status_code, 200, r.text)

    def _seed_context(self, client: TestClient):
        today = dt.date.today().strftime("%Y-%m-%d")
        sup = client.get("/api/purchasing/suppliers").json()["items"][0]
        cus = client.get("/api/sales/customers").json()["items"][0]
        stores = [s for s in client.get("/api/master/stores").json()["items"] if s.get("is_leaf")]
        store_id = stores[0]["store_id"]
        item = client.get("/api/master/items").json()["items"][0]
        unit_id = item["unit_id"]
        cur = [c for c in client.get("/api/accounting/currencies").json()["items"] if c.get("is_base")][0]
        br = client.get("/api/accounting/branches").json()["items"][0]
        return {
            "today": today,
            "supplier_id": sup["supplier_id"],
            "customer_id": cus["customer_id"],
            "store_id": store_id,
            "item_id": item["item_id"],
            "unit_id": unit_id,
            "currency_id": cur["currency_id"],
            "branch_id": br["branch_id"],
        }

    def test_01_vat_exclusive_sales_and_purchases_gl_and_wac_ias2_ifrs15(self) -> None:
        client = self._new_client()
        self._login(client)
        self._enable_vat(client, mode="EXCLUSIVE", rate="15.0000")
        ctx = self._seed_context(client)

        # 1. Purchase Invoice: 10 units @ 100 = 1000 subtotal + 15% Input VAT (150) = 1150 payable
        rp = client.post(
            "/api/purchasing/invoices",
            json={
                "invoice_date": ctx["today"],
                "due_date": ctx["today"],
                "supplier_id": ctx["supplier_id"],
                "branch_id": ctx["branch_id"],
                "store_id": ctx["store_id"],
                "currency_id": ctx["currency_id"],
                "exchange_rate": 1.0,
                "payment_type": "CREDIT",
                "lines": [{"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 10, "unit_price_foreign": 100}],
            },
        )
        self.assertEqual(rp.status_code, 200, rp.text)
        pinv = rp.json()["invoice"]
        self.assertEqual(pinv["vat_mode"], "EXCLUSIVE")
        self.assertEqual(pinv["vat_treatment"], "STANDARD")
        self.assertAlmostEqual(pinv["taxable_base"], 1000.0, places=4)
        self.assertAlmostEqual(pinv["vat_amount_base"], 150.0, places=4)
        self.assertAlmostEqual(pinv["net_total_base"], 1150.0, places=4)
        # IAS 2: effective unit cost MUST exclude recoverable Input VAT (100, NOT 115)
        self.assertAlmostEqual(pinv["lines"][0]["effective_unit_cost_base"], 100.0, places=4)

        # Verify Purchase GL splits DR 1105 = 1000, DR 1107 = 150, CR Supplier = 1150
        p_jv = client.get(f"/api/gl/journals/{pinv['journal_id']}").json()
        p_lines = p_jv["lines"]
        dr_1105 = sum(l["debit_base"] for l in p_lines if l["account_code"] == "1105")
        dr_1107 = sum(l["debit_base"] for l in p_lines if l["account_code"] == "1107")
        cr_tot = sum(l["credit_base"] for l in p_lines)
        self.assertAlmostEqual(dr_1105, 1000.0, places=4)
        self.assertAlmostEqual(dr_1107, 150.0, places=4)
        self.assertAlmostEqual(cr_tot, 1150.0, places=4)

        # 2. Sales Invoice: 5 units @ 400 = 2000 subtotal + 15% Output VAT (300) = 2300 receivable
        rs = client.post(
            "/api/sales/invoices",
            json={
                "invoice_date": ctx["today"],
                "due_date": ctx["today"],
                "customer_id": ctx["customer_id"],
                "branch_id": ctx["branch_id"],
                "store_id": ctx["store_id"],
                "currency_id": ctx["currency_id"],
                "exchange_rate": 1.0,
                "payment_type": "CREDIT",
                "lines": [{"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 5, "unit_price_foreign": 400}],
            },
        )
        self.assertEqual(rs.status_code, 200, rs.text)
        sinv = rs.json()["invoice"]
        self.assertEqual(sinv["vat_mode"], "EXCLUSIVE")
        self.assertAlmostEqual(sinv["taxable_base"], 2000.0, places=4)
        self.assertAlmostEqual(sinv["vat_amount_base"], 300.0, places=4)
        self.assertAlmostEqual(sinv["net_total_base"], 2300.0, places=4)

        # IFRS 15: CR 4101 Revenue = 2000 (excluding Output VAT), CR 210401 Output VAT = 300
        s_jv = client.get(f"/api/gl/journals/{sinv['journal_id']}").json()
        s_lines = s_jv["lines"]
        cr_4101 = sum(l["credit_base"] for l in s_lines if l["account_code"] == "4101")
        cr_210401 = sum(l["credit_base"] for l in s_lines if l["account_code"] == "210401")
        self.assertAlmostEqual(cr_4101, 2000.0, places=4)
        self.assertAlmostEqual(cr_210401, 300.0, places=4)

    def test_02_vat_inclusive_zero_rated_exempt_and_exact_decimal_rounding(self) -> None:
        client = self._new_client()
        self._login(client)
        self._enable_vat(client, mode="INCLUSIVE", rate="15.0000")

        # Exact inclusive math: 115.00 -> 100.00 taxable + 15.00 VAT
        r1 = client.post("/api/vat/preview", json={"subtotal_foreign": 115.0, "discount_foreign": 0.0, "exchange_rate": 1.0})
        self.assertEqual(r1.status_code, 200, r1.text)
        d1 = r1.json()
        self.assertAlmostEqual(d1["taxable_base"], 100.0, places=4)
        self.assertAlmostEqual(d1["vat_amount_base"], 15.0, places=4)
        self.assertAlmostEqual(d1["net_total_base"], 115.0, places=4)

        # Repeating decimal: 99.99 inclusive @ 15% -> taxable + vat MUST equal 99.9900 exactly
        r2 = client.post("/api/vat/preview", json={"subtotal_foreign": 99.99, "discount_foreign": 0.0, "exchange_rate": 1.0})
        self.assertEqual(r2.status_code, 200, r2.text)
        d2 = r2.json()
        self.assertEqual(
            Decimal(str(d2["taxable_base"])) + Decimal(str(d2["vat_amount_base"])),
            Decimal(str(d2["net_total_base"])),
        )

        # ZERO_RATED and EXEMPT
        for tr in ("ZERO_RATED", "EXEMPT"):
            r3 = client.post(
                "/api/vat/preview",
                json={"subtotal_foreign": 500.0, "discount_foreign": 0.0, "exchange_rate": 1.0, "vat_treatment": tr},
            )
            self.assertEqual(r3.status_code, 200, r3.text)
            d3 = r3.json()
            self.assertEqual(d3["vat_treatment"], tr)
            self.assertEqual(d3["vat_rate"], 0.0)
            self.assertEqual(d3["vat_amount_base"], 0.0)
            self.assertAlmostEqual(d3["taxable_base"], 500.0, places=4)

    def test_03_vat_return_report_reconciles_100pct_with_general_ledger(self) -> None:
        client = self._new_client()
        self._login(client)
        self._enable_vat(client, mode="EXCLUSIVE", rate="15.0000")
        ctx = self._seed_context(client)

        # Purchase 1000 + 150 VAT
        rp = client.post(
            "/api/purchasing/invoices",
            json={
                "invoice_date": ctx["today"], "due_date": ctx["today"],
                "supplier_id": ctx["supplier_id"], "branch_id": ctx["branch_id"],
                "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
                "exchange_rate": 1.0, "payment_type": "CREDIT",
                "lines": [{"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 10, "unit_price_foreign": 100}],
            },
        )
        self.assertEqual(rp.status_code, 200, rp.text)

        # Sale 2000 + 300 VAT
        rs = client.post(
            "/api/sales/invoices",
            json={
                "invoice_date": ctx["today"], "due_date": ctx["today"],
                "customer_id": ctx["customer_id"], "branch_id": ctx["branch_id"],
                "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
                "exchange_rate": 1.0, "payment_type": "CREDIT",
                "lines": [{"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 5, "unit_price_foreign": 400}],
            },
        )
        self.assertEqual(rs.status_code, 200, rs.text)

        # VAT Return for today
        rr = client.get(f"/api/vat/return?date_from={ctx['today']}&date_to={ctx['today']}")
        self.assertEqual(rr.status_code, 200, rr.text)
        ret = rr.json()
        self.assertAlmostEqual(ret["net_position"]["output_vat_base"], 300.0, places=4)
        self.assertAlmostEqual(ret["net_position"]["input_vat_base"], 150.0, places=4)
        self.assertAlmostEqual(ret["net_position"]["net_vat_payable_base"], 150.0, places=4)
        self.assertTrue(ret["gl_reconciliation"]["is_reconciled"], ret["gl_reconciliation"])
        self.assertEqual(ret["gl_reconciliation"]["variance_output_base"], 0.0)
        self.assertEqual(ret["gl_reconciliation"]["variance_input_base"], 0.0)
        self.assertEqual(ret["organization"]["org_tax_no"], "300012345600003")

    def test_04_disabled_mod_vat_blocks_explicit_vat_and_preserves_historical_return_read(self) -> None:
        client = self._new_client()
        self._login(client)
        self._enable_vat(client, mode="EXCLUSIVE", rate="15.0000")
        ctx = self._seed_context(client)

        # Create one VAT purchase while enabled
        rp = client.post(
            "/api/purchasing/invoices",
            json={
                "invoice_date": ctx["today"], "due_date": ctx["today"],
                "supplier_id": ctx["supplier_id"], "branch_id": ctx["branch_id"],
                "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
                "exchange_rate": 1.0, "payment_type": "CREDIT",
                "lines": [{"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 5, "unit_price_foreign": 100}],
            },
        )
        self.assertEqual(rp.status_code, 200, rp.text)

        # Now disable mod_vat in Organization Settings
        cur = client.get("/api/policies/effective").json()
        r_off = client.put(
            "/api/policies",
            json={"expected_revision": cur["revision"], "values": {"mod_vat": False, "vat_mode": "DISABLED"}},
        )
        self.assertEqual(r_off.status_code, 200, r_off.text)

        # Explicit VAT preview or invoice MUST be rejected
        r_bad = client.post("/api/vat/preview", json={"subtotal_foreign": 100.0, "vat_mode": "EXCLUSIVE", "vat_rate": 15.0})
        self.assertEqual(r_bad.status_code, 400)

        # Historical VAT Return read MUST remain accessible!
        r_hist = client.get(f"/api/vat/return?date_from={ctx['today']}&date_to={ctx['today']}")
        self.assertEqual(r_hist.status_code, 200, r_hist.text)
        self.assertAlmostEqual(r_hist.json()["net_position"]["input_vat_base"], 75.0, places=4)

    def test_05_sql_020_registered_no_2105_conflict_and_rbac(self) -> None:
        from app.db_bootstrap import MIGRATIONS

        self.assertIn("020_VatEngine.sql", MIGRATIONS)
        sql_txt = (BASE_DIR / "sql" / "020_VatEngine.sql").read_text(encoding="utf-8")
        for token in ("1107", "210401", "VAT_INPUT", "VAT_OUTPUT", "VatAmountBase", "THROW 51020"):
            self.assertIn(token, sql_txt)
        # Ensure we never overwrite 2105 (Salaries Payable)
        self.assertNotIn("INSERT INTO dbo.ChartOfAccounts\n        (AccountCode, AccountName, ParentId, AccountType, NormalBalance, AllowPosting, RequiresCostCenter, IsSystem, IsActive)\n    VALUES\n        (N'2105'", sql_txt)

        # Unauthorized clerk gets 403 on /api/vat/return
        client = self._new_client()
        self._login(client, "store_clerk", "Clerk@2026")
        r = client.get("/api/vat/return")
        self.assertEqual(r.status_code, 403)
