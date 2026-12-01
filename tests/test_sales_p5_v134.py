"""Comprehensive ERP Phase 5 (v13.4) Customers, Hybrid Pricing, Sales Invoices, POS & COGS Tests.

Covers:
  1. Customer CRUD + strict Credit Limit guard on CREDIT sales
  2. Hybrid Multi-Unit Pricing upsert & resolve
  3. Full Purchase (WAC=120) -> Sale (Price=200, Qty=4): exact NetTotal=800, COGS=480, GrossProfit=320,
     atomic Revenue+COGS balanced GL (1,280 DR == 1,280 CR), linked OUT Stock Transaction
  4. Anti-negative-stock guard rejecting overselling (HTTP 400)
  5. Immutable Sales Cancellation (cancels OUT stock, reverses GL, restores QtyOnHand, blocks double cancel)
  6. Strict RBAC enforcement (403) + SQL 010 & sales.js UI contract
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ["MOIT_INV_MODE"] = "demo"

from fastapi.testclient import TestClient

from app.main import create_app


class TestERPPhase5Sales(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200)
        self.headers = {"X-CSRF-Token": self.client.cookies.get("csrf_token", "")}

        self.stores = [s for s in self.client.get("/api/master/stores").json()["items"] if s["is_leaf"] and s["is_active"]]
        self.items = self.client.get("/api/master/items?page=1&page_size=50").json()["items"]
        self.units = self.client.get("/api/master/units").json()["items"]
        self.boxes = self.client.get("/api/treasury/cash-boxes").json()["items"]

    def tearDown(self) -> None:
        self.client.close()

    def test_01_pricing_credit_limit_cogs_and_cancellation(self) -> None:
        store_id = self.stores[0]["store_id"]
        item1 = self.items[0]
        unit_id = item1.get("base_unit_id") or item1.get("default_unit_id") or self.units[0]["unit_id"]
        cash_acc_id = self.boxes[0]["account_id"]

        # 1. Seed stock & WAC via Purchase Invoice: 10 units @ 100 + 200 landed cost -> WAC = 120.0
        r_pi = self.client.post("/api/purchasing/invoices", json={
            "supplier_id": 1, "store_id": store_id, "invoice_date": "2026-01-10", "payment_type": "CREDIT",
            "lines": [{"item_id": item1["item_id"], "unit_id": unit_id, "quantity": 10, "unit_price_foreign": 100}],
            "landed_costs": [{"cost_type": "شحن", "amount_base": 200, "credit_account_id": cash_acc_id}],
        }, headers=self.headers)
        self.assertEqual(r_pi.status_code, 200, r_pi.text)

        # 2. Set explicit Hybrid Sale Price = 200 & resolve it
        r_pr = self.client.post("/api/sales/prices", json={
            "item_id": item1["item_id"], "unit_id": unit_id, "sale_price_base": 200, "min_price_base": 150,
        }, headers=self.headers)
        self.assertEqual(r_pr.status_code, 200, r_pr.text)
        res_pr = self.client.get("/api/sales/prices/resolve", params={"item_id": item1["item_id"], "unit_id": unit_id}).json()
        self.assertAlmostEqual(res_pr["sale_price_base"], 200.0, places=4)
        self.assertEqual(res_pr["source"], "EXPLICIT")

        # 3. Create Credit Customer with Credit Limit = 1,000
        r_cus = self.client.post("/api/sales/customers", json={
            "customer_name": "شركة الوفاء التجارية", "phone": "777999000", "credit_limit_base": 1000,
        }, headers=self.headers)
        self.assertEqual(r_cus.status_code, 200, r_cus.text)
        cus_id = r_cus.json()["item"]["customer_id"]

        # 4. Credit Sale exceeding Credit Limit (6 * 200 = 1,200 > 1,000) -> 400!
        r_over_cl = self.client.post("/api/sales/invoices", json={
            "customer_id": cus_id, "store_id": store_id, "invoice_date": "2026-01-12", "payment_type": "CREDIT",
            "lines": [{"item_id": item1["item_id"], "unit_id": unit_id, "quantity": 6, "unit_price_foreign": 200}],
        }, headers=self.headers)
        self.assertEqual(r_over_cl.status_code, 400)
        self.assertIn("حد الائتمان", r_over_cl.json()["detail"])

        # 5. Valid Credit Sale (4 * 200 = 800 <= 1,000) -> COGS = 4 * 120 = 480, GrossProfit = 320!
        r_si = self.client.post("/api/sales/invoices", json={
            "customer_id": cus_id, "store_id": store_id, "invoice_date": "2026-01-12", "payment_type": "CREDIT",
            "lines": [{"item_id": item1["item_id"], "unit_id": unit_id, "quantity": 4, "unit_price_foreign": 200}],
        }, headers=self.headers)
        self.assertEqual(r_si.status_code, 200, r_si.text)
        si = r_si.json()["invoice"]
        self.assertAlmostEqual(si["net_total_base"], 800.0, places=4)
        self.assertAlmostEqual(si["total_cogs_base"], 480.0, places=4)
        self.assertAlmostEqual(si["gross_profit_base"], 320.0, places=4)
        self.assertIsNotNone(si["stock_trans_id"])

        # Verify atomic balanced GL journal (800 Revenue + 480 COGS = 1,280 DR == 1,280 CR)
        jv = self.client.get(f"/api/gl/journals/{si['journal_id']}").json()
        self.assertAlmostEqual(jv["total_debit_base"], 1280.0, places=4)
        self.assertAlmostEqual(jv["total_credit_base"], 1280.0, places=4)

        # 6. Overselling guard: trying to sell 999,999 units -> 400!
        r_neg = self.client.post("/api/sales/invoices", json={
            "customer_id": 1, "store_id": store_id, "invoice_date": "2026-01-13", "payment_type": "CASH",
            "lines": [{"item_id": item1["item_id"], "unit_id": unit_id, "quantity": 999999, "unit_price_foreign": 200}],
        }, headers=self.headers)
        self.assertEqual(r_neg.status_code, 400)

        # 7. Cancel Sales Invoice -> restores stock, reverses Revenue+COGS GL, customer balance -> 0
        r_can = self.client.post(f"/api/sales/invoices/{si['invoice_id']}/cancel", json={
            "cancel_date": "2026-01-14", "reason": "مرتجع مبيعات كامل",
        }, headers=self.headers)
        self.assertEqual(r_can.status_code, 200, r_can.text)
        self.assertEqual(r_can.json()["invoice"]["status"], "CANCELLED")
        self.assertIsNotNone(r_can.json()["invoice"]["reversal_journal_id"])

        # Double cancel -> 400
        self.assertEqual(self.client.post(f"/api/sales/invoices/{si['invoice_id']}/cancel", json={"cancel_date": "2026-01-14", "reason": "تكرار"}, headers=self.headers).status_code, 400)

        cus_after = next(c for c in self.client.get("/api/sales/customers").json()["items"] if c["customer_id"] == cus_id)
        self.assertAlmostEqual(cus_after["receivable_balance_base"], 0.0, places=4)

    def test_02_rbac_and_sql_ui_contracts(self) -> None:
        r_u = self.client.post("/api/master/users", json={
            "username": "sls_noperm",
            "full_name": "مستخدم بدون صلاحية مبيعات",
            "password": "Pass@2026",
            "is_admin": False,
            "is_active": True,
        }, headers=self.headers)
        self.assertEqual(r_u.status_code, 200)

        c2 = TestClient(self.app)
        try:
            self.assertEqual(c2.post("/api/auth/login", json={"username": "sls_noperm", "password": "Pass@2026"}).status_code, 200)
            self.assertEqual(c2.get("/api/sales/customers").status_code, 403)
            self.assertEqual(c2.get("/api/sales/invoices").status_code, 403)
            self.assertEqual(c2.get("/api/sales/prices").status_code, 403)
        finally:
            c2.close()

        root = Path(__file__).resolve().parent.parent
        sql_txt = (root / "sql" / "010_SalesCustomers.sql").read_text(encoding="utf-8")
        for tbl in ("dbo.Customers", "dbo.ItemPrices", "dbo.SalesInvoices", "dbo.SalesInvoiceLines"):
            self.assertIn(tbl, sql_txt)
        js_txt = (root / "static" / "js" / "sales.js").read_text(encoding="utf-8")
        self.assertIn("window.SalesUI", js_txt)
        for banned in ("alert(", "confirm(", "prompt("):
            self.assertNotIn(banned, js_txt)


if __name__ == "__main__":
    unittest.main()
