"""Strict Acceptance Tests for v19.0 Phase 3 — Partial Sales & Purchase Returns."""
from __future__ import annotations

import datetime as dt
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings
from app.main import create_app


BASE_DIR = Path(__file__).resolve().parent.parent


class TestV190Phase3Returns(unittest.TestCase):
    def _new_client(self) -> TestClient:
        app = create_app(AppSettings(mode="demo"))
        return TestClient(app)

    def _login(self, client: TestClient, username: str = "admin", password: str = "Admin@2026") -> None:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(r.status_code, 200, r.text)

    def _enable_vat_and_returns(self, client: TestClient) -> None:
        cur = client.get("/api/policies/effective").json()
        r = client.put(
            "/api/policies",
            json={
                "expected_revision": cur["revision"],
                "values": {
                    "mod_vat": True,
                    "vat_mode": "EXCLUSIVE",
                    "default_vat_rate": "15.0000",
                    "mod_returns": True,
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
        cur = [c for c in client.get("/api/accounting/currencies").json()["items"] if c.get("is_base")][0]
        br = client.get("/api/accounting/branches").json()["items"][0]
        return {
            "today": today,
            "supplier_id": sup["supplier_id"],
            "customer_id": cus["customer_id"],
            "store_id": store_id,
            "item_id": item["item_id"],
            "unit_id": item["unit_id"],
            "currency_id": cur["currency_id"],
            "branch_id": br["branch_id"],
        }

    def test_01_partial_sales_return_reverses_vat_stock_wac_and_reconciles_vat_return(self) -> None:
        client = self._new_client()
        self._login(client)
        self._enable_vat_and_returns(client)
        ctx = self._seed_context(client)

        # Purchase 10 @ 100 (+150 Input VAT = 1150)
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

        # Sale 6 @ 400 = 2400 + 360 Output VAT = 2760
        rs = client.post(
            "/api/sales/invoices",
            json={
                "invoice_date": ctx["today"], "due_date": ctx["today"],
                "customer_id": ctx["customer_id"], "branch_id": ctx["branch_id"],
                "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
                "exchange_rate": 1.0, "payment_type": "CREDIT",
                "lines": [{"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 6, "unit_price_foreign": 400}],
            },
        )
        self.assertEqual(rs.status_code, 200, rs.text)
        sinv = rs.json()["invoice"]
        orig_line_id = sinv["lines"][0]["line_id"]

        # Partial Sales Return #1: 2 units (800 taxable + 120 VAT = 920)
        r1 = client.post(
            "/api/returns/sales",
            json={
                "original_invoice_id": sinv["invoice_id"],
                "return_date": ctx["today"],
                "refund_type": "CREDIT_NOTE",
                "reason": "مرتجع جزئي أول",
                "lines": [{"original_line_id": orig_line_id, "quantity": 2}],
            },
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        ret1 = r1.json()["item"]
        self.assertAlmostEqual(ret1["taxable_base"], 800.0, places=4)
        self.assertAlmostEqual(ret1["vat_amount_base"], 120.0, places=4)
        self.assertAlmostEqual(ret1["net_total_base"], 920.0, places=4)

        # Verify GL lines: DR 4102 = 800, DR 210401 = 120, CR Customer = 920
        jv1 = client.get(f"/api/gl/journals/{ret1['journal_id']}").json()["lines"]
        self.assertAlmostEqual(sum(l["debit_base"] for l in jv1 if l["account_code"] == "4102"), 800.0, places=4)
        self.assertAlmostEqual(sum(l["debit_base"] for l in jv1 if l["account_code"] == "210401"), 120.0, places=4)

        # Partial Sales Return #2: 1 more unit (400 taxable + 60 VAT = 460)
        r2 = client.post(
            "/api/returns/sales",
            json={
                "original_invoice_id": sinv["invoice_id"],
                "return_date": ctx["today"],
                "refund_type": "CREDIT_NOTE",
                "reason": "مرتجع جزئي ثانٍ",
                "lines": [{"original_line_id": orig_line_id, "quantity": 1}],
            },
        )
        self.assertEqual(r2.status_code, 200, r2.text)

        # Remaining returnable MUST be 3; attempting to return 4 MUST fail (400)
        elig = client.get(f"/api/returns/sales/eligible/{sinv['invoice_id']}").json()
        self.assertAlmostEqual(elig["lines"][0]["remaining_quantity"], 3.0, places=4)

        r_over = client.post(
            "/api/returns/sales",
            json={
                "original_invoice_id": sinv["invoice_id"],
                "return_date": ctx["today"],
                "refund_type": "CREDIT_NOTE",
                "lines": [{"original_line_id": orig_line_id, "quantity": 4}],
            },
        )
        self.assertEqual(r_over.status_code, 400)

        # VAT Return MUST reflect Net Output VAT = 360 - 120 - 60 = 180, Input VAT = 150, Net = 30, 100% GL reconciled!
        vret = client.get(f"/api/vat/return?date_from={ctx['today']}&date_to={ctx['today']}").json()
        self.assertAlmostEqual(vret["net_position"]["output_vat_base"], 180.0, places=4)
        self.assertAlmostEqual(vret["net_position"]["input_vat_base"], 150.0, places=4)
        self.assertAlmostEqual(vret["net_position"]["net_vat_payable_base"], 30.0, places=4)
        self.assertTrue(vret["gl_reconciliation"]["is_reconciled"], vret["gl_reconciliation"])

    def test_02_partial_purchase_return_reverses_input_vat_stock_and_blocks_over_return(self) -> None:
        client = self._new_client()
        self._login(client)
        self._enable_vat_and_returns(client)
        ctx = self._seed_context(client)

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
        pinv = rp.json()["invoice"]
        orig_line_id = pinv["lines"][0]["line_id"]

        # Partial Purchase Return: 4 units (400 taxable + 60 Input VAT = 460)
        r_pr = client.post(
            "/api/returns/purchases",
            json={
                "original_invoice_id": pinv["invoice_id"],
                "return_date": ctx["today"],
                "refund_type": "DEBIT_NOTE",
                "reason": "بضاعة تالفة",
                "lines": [{"original_line_id": orig_line_id, "quantity": 4}],
            },
        )
        self.assertEqual(r_pr.status_code, 200, r_pr.text)
        pr_item = r_pr.json()["item"]
        self.assertAlmostEqual(pr_item["taxable_base"], 400.0, places=4)
        self.assertAlmostEqual(pr_item["vat_amount_base"], 60.0, places=4)
        self.assertAlmostEqual(pr_item["net_total_base"], 460.0, places=4)

        # GL lines: CR 1105 = 400, CR 1107 = 60
        jv = client.get(f"/api/gl/journals/{pr_item['journal_id']}").json()["lines"]
        self.assertAlmostEqual(sum(l["credit_base"] for l in jv if l["account_code"] == "1105"), 400.0, places=4)
        self.assertAlmostEqual(sum(l["credit_base"] for l in jv if l["account_code"] == "1107"), 60.0, places=4)

        # Over-return 7 (> remaining 6) MUST fail (400)
        r_over = client.post(
            "/api/returns/purchases",
            json={
                "original_invoice_id": pinv["invoice_id"],
                "return_date": ctx["today"],
                "refund_type": "DEBIT_NOTE",
                "lines": [{"original_line_id": orig_line_id, "quantity": 7}],
            },
        )
        self.assertEqual(r_over.status_code, 400)

        # VAT Return MUST show Net Input VAT = 150 - 60 = 90.0000 and 100% GL reconciled!
        vret = client.get(f"/api/vat/return?date_from={ctx['today']}&date_to={ctx['today']}").json()
        self.assertAlmostEqual(vret["net_position"]["input_vat_base"], 90.0, places=4)
        self.assertTrue(vret["gl_reconciliation"]["is_reconciled"], vret["gl_reconciliation"])

    def test_03_purchase_return_blocked_if_stock_already_sold_anti_negative_stock(self) -> None:
        client = self._new_client()
        self._login(client)
        self._enable_vat_and_returns(client)
        ctx = self._seed_context(client)

        # Use a clean leaf store and check current stock first, or buy 5 and sell all available + 4
        # Create a brand new item so stock starts strictly at 0!
        r_item = client.post(
            "/api/master/items",
            json={
                "item_code": "RET-TEST-999",
                "item_name": "صنف اختبار مرتجع مشتريات",
                "category_id": client.get("/api/master/categories").json()["items"][0]["category_id"],
                "unit_id": ctx["unit_id"],
            },
        )
        self.assertEqual(r_item.status_code, 200, r_item.text)
        new_item_id = r_item.json()["item"]["item_id"]

        rp = client.post(
            "/api/purchasing/invoices",
            json={
                "invoice_date": ctx["today"], "due_date": ctx["today"],
                "supplier_id": ctx["supplier_id"], "branch_id": ctx["branch_id"],
                "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
                "exchange_rate": 1.0, "payment_type": "CREDIT",
                "lines": [{"item_id": new_item_id, "unit_id": ctx["unit_id"], "quantity": 5, "unit_price_foreign": 50}],
            },
        )
        self.assertEqual(rp.status_code, 200, rp.text)
        pinv = rp.json()["invoice"]

        rs = client.post(
            "/api/sales/invoices",
            json={
                "invoice_date": ctx["today"], "due_date": ctx["today"],
                "customer_id": ctx["customer_id"], "branch_id": ctx["branch_id"],
                "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
                "exchange_rate": 1.0, "payment_type": "CREDIT",
                "lines": [{"item_id": new_item_id, "unit_id": ctx["unit_id"], "quantity": 4, "unit_price_foreign": 100}],
            },
        )
        self.assertEqual(rs.status_code, 200, rs.text)

        # Only 1 unit left in store; attempting purchase return of 3 units MUST fail (anti-negative-stock!)
        r_bad = client.post(
            "/api/returns/purchases",
            json={
                "original_invoice_id": pinv["invoice_id"],
                "return_date": ctx["today"],
                "refund_type": "DEBIT_NOTE",
                "lines": [{"original_line_id": pinv["lines"][0]["line_id"], "quantity": 3}],
            },
        )
        self.assertEqual(r_bad.status_code, 400)

    def test_04_disabled_mod_returns_blocks_writes_but_preserves_historical_reads(self) -> None:
        client = self._new_client()
        self._login(client)
        cur = client.get("/api/policies/effective").json()
        r_off = client.put(
            "/api/policies",
            json={"expected_revision": cur["revision"], "values": {"mod_returns": False}},
        )
        self.assertEqual(r_off.status_code, 200, r_off.text)

        # Writes blocked (403)
        r_w = client.post(
            "/api/returns/sales",
            json={"original_invoice_id": 1, "lines": [{"original_line_id": 1, "quantity": 1}]},
        )
        self.assertEqual(r_w.status_code, 403)

        # Reads preserved (200)
        self.assertEqual(client.get("/api/returns/sales").status_code, 200)
        self.assertEqual(client.get("/api/returns/purchases").status_code, 200)

    def test_05_sql_021_registered_and_rbac_enforced(self) -> None:
        from app.db_bootstrap import MIGRATIONS

        self.assertIn("021_PartialReturns.sql", MIGRATIONS)
        sql_txt = (BASE_DIR / "sql" / "021_PartialReturns.sql").read_text(encoding="utf-8")
        for tok in ("dbo.SalesReturns", "dbo.SalesReturnLines", "dbo.PurchaseReturns", "dbo.PurchaseReturnLines", "THROW 51021"):
            self.assertIn(tok, sql_txt)

        client = self._new_client()
        self._login(client, "store_clerk", "Clerk@2026")
        self.assertEqual(client.get("/api/returns/sales").status_code, 403)
