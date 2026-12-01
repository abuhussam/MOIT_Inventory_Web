"""Comprehensive ERP Phase 4 (v13.3) Suppliers, Purchase Invoices, Landed Cost & WAC Tests.

Covers:
  1. Suppliers CRUD + live payable balance tracking
  2. Purchase Invoice with proportional Landed Costs (shipping + customs), automatic 'IN' Stock Transaction, & balanced GL
  3. Multi-batch Weighted Average Cost (WAC) exact math verification
  4. Immutable Purchase Invoice Cancellation (cancels IN stock trans + reverses GL journal + updates supplier balance)
  5. Strict RBAC enforcement (403) + SQL 009 & purchasing.js UI contract
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ["MOIT_INV_MODE"] = "demo"

from fastapi.testclient import TestClient

from app.main import create_app


class TestERPPhase4Purchasing(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200)
        self.headers = {"X-CSRF-Token": self.client.cookies.get("csrf_token", "")}

        self.suppliers = self.client.get("/api/purchasing/suppliers").json()["items"]
        self.stores = [s for s in self.client.get("/api/master/stores").json()["items"] if s["is_leaf"] and s["is_active"]]
        self.items = self.client.get("/api/master/items?page=1&page_size=50").json()["items"]
        self.boxes = self.client.get("/api/treasury/cash-boxes").json()["items"]
        self.units = self.client.get("/api/master/units").json()["items"]

    def tearDown(self) -> None:
        self.client.close()

    def test_01_supplier_crud_and_purchase_with_landed_cost_and_wac(self) -> None:
        # 1. Create a new supplier
        r_sup = self.client.post("/api/purchasing/suppliers", json={
            "supplier_name": "شركة الخليج للتوريدات الصناعية",
            "phone": "777123456",
            "tax_no": "TAX-9901",
        }, headers=self.headers)
        self.assertEqual(r_sup.status_code, 200, r_sup.text)
        sup_id = r_sup.json()["item"]["supplier_id"]

        store_id = self.stores[0]["store_id"]
        item1 = self.items[0]
        cash_acc_id = self.boxes[0]["account_id"]

        # 2. Purchase #1: 10 units @ 100 = 1,000 + Landed Cost 200 (paid from Cash Box) -> Effective Unit Cost = 120.0
        r_pi1 = self.client.post("/api/purchasing/invoices", json={
            "supplier_id": sup_id,
            "store_id": store_id,
            "invoice_date": "2026-01-10",
            "supplier_invoice_no": "S-INV-101",
            "payment_type": "CREDIT",
            "lines": [
                {"item_id": item1["item_id"], "unit_id": item1.get("base_unit_id") or item1.get("default_unit_id") or self.units[0]["unit_id"], "quantity": 10, "unit_price_foreign": 100},
            ],
            "landed_costs": [
                {"cost_type": "شحن وتخليص جمركي", "amount_base": 200, "credit_account_id": cash_acc_id, "notes": "بوليصة شحن #1"},
            ],
        }, headers=self.headers)
        self.assertEqual(r_pi1.status_code, 200, r_pi1.text)
        pi1 = r_pi1.json()["invoice"]
        self.assertAlmostEqual(pi1["net_total_base"], 1000.0, places=4)
        self.assertAlmostEqual(pi1["landed_cost_base"], 200.0, places=4)
        self.assertAlmostEqual(pi1["total_capitalized_base"], 1200.0, places=4)
        self.assertAlmostEqual(pi1["lines"][0]["effective_unit_cost_base"], 120.0, places=4)
        self.assertIsNotNone(pi1["stock_trans_id"])

        # Verify balanced GL journal (DR 1105 = 1,200 | CR 2101 = 1,000, CR Cash = 200)
        jv1 = self.client.get(f"/api/gl/journals/{pi1['journal_id']}").json()
        self.assertAlmostEqual(jv1["total_debit_base"], 1200.0, places=4)
        self.assertAlmostEqual(jv1["total_credit_base"], 1200.0, places=4)

        # Verify Supplier live payable balance == 1,000
        sup_list = self.client.get("/api/purchasing/suppliers").json()["items"]
        sup_obj = next(s for s in sup_list if s["supplier_id"] == sup_id)
        self.assertAlmostEqual(sup_obj["payable_balance_base"], 1000.0, places=4)

        # 3. Purchase #2: 10 units @ 180 = 1,800 (no landed cost) -> WAC = (10*120 + 10*180)/20 = 150.0 exact!
        r_pi2 = self.client.post("/api/purchasing/invoices", json={
            "supplier_id": sup_id,
            "store_id": store_id,
            "invoice_date": "2026-01-15",
            "payment_type": "CREDIT",
            "lines": [
                {"item_id": item1["item_id"], "unit_id": item1.get("base_unit_id") or item1.get("default_unit_id") or self.units[0]["unit_id"], "quantity": 10, "unit_price_foreign": 180},
            ],
        }, headers=self.headers)
        self.assertEqual(r_pi2.status_code, 200, r_pi2.text)

        costs = self.client.get("/api/purchasing/item-costs").json()["items"]
        ic = next(c for c in costs if c["item_id"] == item1["item_id"])
        self.assertAlmostEqual(ic["avg_cost_base"], 150.0, places=4)
        self.assertAlmostEqual(ic["last_purchase_cost_base"], 180.0, places=4)
        self.assertAlmostEqual(ic["total_qty_on_hand"], 20.0, places=4)

        # 4. Cancel Purchase #2 -> reverses GL, cancels IN stock trans, supplier balance returns to 1,000
        pi2_id = r_pi2.json()["invoice"]["invoice_id"]
        r_can = self.client.post(f"/api/purchasing/invoices/{pi2_id}/cancel", json={
            "cancel_date": "2026-01-16",
            "reason": "مرتجع توريد كامل",
        }, headers=self.headers)
        self.assertEqual(r_can.status_code, 200, r_can.text)
        self.assertEqual(r_can.json()["invoice"]["status"], "CANCELLED")
        self.assertIsNotNone(r_can.json()["invoice"]["reversal_journal_id"])

        # Re-cancelling fails with 400
        self.assertEqual(self.client.post(f"/api/purchasing/invoices/{pi2_id}/cancel", json={"cancel_date": "2026-01-16", "reason": "تكرار"}, headers=self.headers).status_code, 400)

        sup_after = next(s for s in self.client.get("/api/purchasing/suppliers").json()["items"] if s["supplier_id"] == sup_id)
        self.assertAlmostEqual(sup_after["payable_balance_base"], 1000.0, places=4)

    def test_02_rbac_and_sql_ui_contracts(self) -> None:
        r_u = self.client.post("/api/master/users", json={
            "username": "pur_noperm",
            "full_name": "مستخدم بدون صلاحية مشتريات",
            "password": "Pass@2026",
            "is_admin": False,
            "is_active": True,
        }, headers=self.headers)
        self.assertEqual(r_u.status_code, 200)

        c2 = TestClient(self.app)
        try:
            self.assertEqual(c2.post("/api/auth/login", json={"username": "pur_noperm", "password": "Pass@2026"}).status_code, 200)
            self.assertEqual(c2.get("/api/purchasing/suppliers").status_code, 403)
            self.assertEqual(c2.get("/api/purchasing/invoices").status_code, 403)
            self.assertEqual(c2.get("/api/purchasing/item-costs").status_code, 403)
        finally:
            c2.close()

        root = Path(__file__).resolve().parent.parent
        sql_txt = (root / "sql" / "009_PurchasingCosting.sql").read_text(encoding="utf-8")
        for tbl in ("dbo.Suppliers", "dbo.ItemCosts", "dbo.PurchaseInvoices", "dbo.PurchaseInvoiceLines", "dbo.PurchaseLandedCosts"):
            self.assertIn(tbl, sql_txt)
        js_txt = (root / "static" / "js" / "purchasing.js").read_text(encoding="utf-8")
        self.assertIn("window.PurchasingUI", js_txt)
        for banned in ("alert(", "confirm(", "prompt("):
            self.assertNotIn(banned, js_txt)


if __name__ == "__main__":
    unittest.main()
