"""Strict CPA & Enterprise ERP Acceptance Tests for Advanced Groups Phase 3 (v17.2).

Verifies:
  1. Store Group with auto_post_internal_issue=True automatically posts balanced GL journal
     (DR Internal Issue Expense / CR Inventory Asset) at live WAC on OUT stock transactions
  2. Cancelling an auto-posted internal issue OUT transaction automatically posts an immutable GL reversal
  3. Posting a Sales Invoice from an auto-posting store NEVER double-posts an INTERNAL_ISSUE journal
  4. Approving an Annual Inventory Count with shortage/surplus automatically posts a balanced
     INVENTORY_VARIANCE GL journal using the resolved Item/Store Group Variance & Inventory accounts
  5. Frontend master.js Store Groups & Item Accounting Groups sub-tabs and GlassModalPro wiring verified
"""
from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class TestAdvancedGroupsPhase3V172(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        cfg = AppSettings(mode="demo")
        store = DemoDataStore()
        sec = SecurityStateStore(Path(self._tmp.name) / "state.json")
        self.app = create_app(settings=cfg, store=store, security_state=sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)
        self.today = dt.date.today().isoformat()

    def _create_posting_account(self, code: str, name: str, root_type: str, parent_code: str) -> int:
        accts = self.client.get("/api/accounting/accounts").json()["items"]
        parent = next(a for a in accts if a["account_code"] == parent_code)
        res = self.client.post(
            "/api/accounting/accounts",
            json={
                "account_code": code,
                "account_name": name,
                "parent_account_id": parent["account_id"],
                "root_type": root_type,
                "is_posting": True,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        return int(res.json()["item"]["account_id"])

    def _seed_item_wac_100(self, item_id: int = 1, store_id: int = 2) -> None:
        # Establish exact WAC = 100.00 via Purchase Invoice of 10 base units @ 100.00
        pi = self.client.post(
            "/api/purchasing/invoices",
            json={
                "invoice_date": self.today,
                "supplier_id": 1,
                "store_id": store_id,
                "payment_type": "CREDIT",
                "lines": [{"item_id": item_id, "unit_id": 1, "quantity": 10, "unit_price_foreign": 100.0}],
            },
        )
        self.assertEqual(pi.status_code, 200, pi.text)

    def test_01_internal_issue_auto_posts_gl_and_reverses_on_cancel(self) -> None:
        self._seed_item_wac_100(item_id=1, store_id=2)
        exp_acc = self._create_posting_account("520109", "مصروف زيوت وصيانة مركبات", "EXPENSE", "5201")
        inv_acc = self._create_posting_account("110509", "مخزون زيوت ومواد صيانة", "ASSET", "1105")

        # Create Store Group with auto_post_internal_issue=True and assign Store 2
        sg = self.client.post(
            "/api/groups/stores",
            json={
                "group_code": "STR-AUTO-X",
                "group_name": "مخازن صرف داخلي آلي",
                "inventory_account_id": inv_acc,
                "internal_issue_expense_account_id": exp_acc,
                "auto_post_internal_issue": True,
            },
        )
        self.assertEqual(sg.status_code, 200, sg.text)
        sg_id = sg.json()["group_id"]
        asg = self.client.post("/api/groups/stores/assign", json={"store_id": 2, "group_id": sg_id})
        self.assertEqual(asg.status_code, 200, asg.text)

        # Issue 5 base units internally -> expect balanced GL JV of 500.00 (DR exp_acc, CR inv_acc)
        tx = self.client.post(
            "/api/ops/transactions",
            json={
                "trans_type": "OUT",
                "from_store_id": 2,
                "trans_date": self.today,
                "ordered_by": "ورشة الصيانة",
                "notes": "صرف زيت داخلي اختباري",
                "lines": [{"item_id": 1, "unit_id": 1, "quantity": 5}],
            },
        )
        self.assertEqual(tx.status_code, 200, tx.text)
        tx_data = tx.json().get("item") or tx.json()
        jid = tx_data.get("gl_journal_id")
        self.assertIsNotNone(jid, f"Expected gl_journal_id on auto-posted OUT tx: {tx_data}")

        jv = self.client.get(f"/api/gl/journals/{jid}").json()
        self.assertEqual(jv["status"], "POSTED")
        self.assertEqual(jv["source_module"], "INTERNAL_ISSUE")
        self.assertAlmostEqual(jv["total_debit_base"], 500.0, places=2)
        self.assertAlmostEqual(jv["total_credit_base"], 500.0, places=2)
        dr_accs = {ln["account_id"] for ln in jv["lines"] if ln["debit_base"] > 0}
        cr_accs = {ln["account_id"] for ln in jv["lines"] if ln["credit_base"] > 0}
        self.assertIn(exp_acc, dr_accs)
        self.assertIn(inv_acc, cr_accs)

        # Cancel the OUT transaction -> linked GL journal must be automatically REVERSED
        can = self.client.post(
            f"/api/ops/transactions/{tx_data['trans_id']}/cancel",
            json={"reason": "إلغاء صرف اختباري"},
        )
        self.assertEqual(can.status_code, 200, can.text)
        jv_after = self.client.get(f"/api/gl/journals/{jid}").json()
        self.assertEqual(jv_after["status"], "REVERSED")

    def test_02_sales_invoice_never_double_posts_internal_issue_journal(self) -> None:
        self._seed_item_wac_100(item_id=1, store_id=2)
        # Assign Store 2 to seeded STR-MNT (group_id=2, auto_post_internal_issue=True)
        self.assertEqual(self.client.post("/api/groups/stores/assign", json={"store_id": 2, "group_id": 2}).status_code, 200)

        before_jvs = self.client.get("/api/gl/journals?page=1&page_size=200").json()["items"]
        before_ii = sum(1 for j in before_jvs if j["source_module"] == "INTERNAL_ISSUE")

        si = self.client.post(
            "/api/sales/invoices",
            json={
                "invoice_date": self.today,
                "customer_id": 1,
                "store_id": 2,
                "payment_type": "CASH",
                "cash_box_id": 1,
                "lines": [{"item_id": 1, "unit_id": 1, "quantity": 2, "unit_price_foreign": 150.0}],
            },
        )
        self.assertEqual(si.status_code, 200, si.text)

        after_jvs = self.client.get("/api/gl/journals?page=1&page_size=200").json()["items"]
        after_ii = sum(1 for j in after_jvs if j["source_module"] == "INTERNAL_ISSUE")
        self.assertEqual(after_ii, before_ii, "Sales invoice must NEVER create an INTERNAL_ISSUE journal!")

    def test_03_annual_inventory_variance_auto_posts_gl_journal(self) -> None:
        self._seed_item_wac_100(item_id=1, store_id=2)
        var_acc = self._create_posting_account("520110", "فروقات جرد مخزني مخصصة", "EXPENSE", "5201")
        inv_acc = self._create_posting_account("110510", "مخزون بضاعة مفحوصة", "ASSET", "1105")

        # Assign item 1's category to custom Item Accounting Group
        items = self.client.get("/api/master/items").json()["items"]
        it1 = next(i for i in items if i["item_id"] == 1)
        ig = self.client.post(
            "/api/groups/item-accounting",
            json={
                "group_code": "ITM-VAR-X",
                "group_name": "مجموعة فروقات جرد اختبارية",
                "inventory_account_id": inv_acc,
                "variance_account_id": var_acc,
            },
        )
        self.assertEqual(ig.status_code, 200, ig.text)
        ig_id = ig.json()["group_id"]
        self.assertEqual(
            self.client.post("/api/groups/item-accounting/assign", json={"category_id": it1["category_id"], "group_id": ig_id}).status_code,
            200,
        )

        # Create Annual Inventory Session on Store 2
        ses_res = self.client.post(
            "/api/ops/annual-inventory",
            json={"store_id": 2, "inventory_year": dt.date.today().year, "inventory_date": self.today, "notes": "جرد اختباري"},
        )
        self.assertEqual(ses_res.status_code, 200, ses_res.text)
        ses = ses_res.json().get("item") or ses_res.json()
        inv_id = ses["inventory_id"]
        ln1 = next(l for l in ses["lines"] if l["item_id"] == 1)

        # Record a shortage of 3 units
        shortage_counted = max(0.0, float(ln1["system_quantity"]) - 3.0)
        sv = self.client.put(
            f"/api/ops/annual-inventory/lines/{ln1['inventory_line_id']}",
            json={"counted_quantity": shortage_counted, "notes": "عجز 3 وحدات"},
        )
        self.assertEqual(sv.status_code, 200, sv.text)

        # Approve & close session -> expect balanced INVENTORY_VARIANCE GL journal (3 * 100 = 300.00)
        app_res = self.client.post(
            f"/api/ops/annual-inventory/{inv_id}/approve",
            json={"notes": "اعتماد فروقات الجرد"},
        )
        self.assertEqual(app_res.status_code, 200, app_res.text)
        ses_done = app_res.json().get("item") or app_res.json()
        vjid = ses_done.get("variance_journal_id")
        self.assertIsNotNone(vjid, f"Expected variance_journal_id on approved session: {ses_done}")

        jv = self.client.get(f"/api/gl/journals/{vjid}").json()
        self.assertEqual(jv["status"], "POSTED")
        self.assertEqual(jv["source_module"], "INVENTORY_VARIANCE")
        self.assertAlmostEqual(jv["total_debit_base"], 300.0, places=2)
        self.assertAlmostEqual(jv["total_credit_base"], 300.0, places=2)
        dr_accs = {ln["account_id"] for ln in jv["lines"] if ln["debit_base"] > 0}
        cr_accs = {ln["account_id"] for ln in jv["lines"] if ln["credit_base"] > 0}
        self.assertIn(var_acc, dr_accs)
        self.assertIn(inv_acc, cr_accs)

    def test_04_frontend_master_groups_subtabs_contract(self) -> None:
        mjs = (Path(__file__).resolve().parent.parent / "static/js/master.js").read_text(encoding="utf-8")
        for token in [
            "erp-subtabs",
            "مجموعات المخازن المحاسبية",
            "/api/groups/stores",
            "/api/groups/stores/assign",
            "addStoreGroupBtn",
            "assignStoreGrpBtn",
            "مجموعات الأصناف المحاسبية",
            "/api/groups/item-accounting",
            "/api/groups/item-accounting/assign",
            "addItemAcctGroupBtn",
            "assignCatGrpBtn",
        ]:
            self.assertIn(token, mjs)
        for bad in ["alert(", "confirm(", "prompt("]:
            self.assertNotIn(bad, mjs)


if __name__ == "__main__":
    unittest.main()
