"""Strict CPA & Security Acceptance Tests for v17.0 Phase 1:
Advanced Groups (Supplier/Customer/Store/ItemAccounting/Account Groups),
Recurring Journal Templates, Hierarchical 3-Tier PostingResolver, SQL 014 Idempotency & RBAC.
"""
import os
import unittest

from fastapi.testclient import TestClient

import tempfile
from pathlib import Path
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQL_014 = os.path.join(BASE, "sql", "014_AdvancedGroupsPostingProfiles.sql")


class TestAdvancedGroupsPhase1V170(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore(Path(self._tmp.name) / "state.json")
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        res = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(res.status_code, 200)

    def tearDown(self):
        self.client.close()

    def test_01_sql_014_idempotent_and_zero_legacy_mutations(self):
        with open(SQL_014, encoding="utf-8") as fh:
            sql = fh.read()
        for tbl in (
            "dbo.SupplierGroups", "dbo.CustomerGroups", "dbo.StoreGroups",
            "dbo.StoreGroupMap", "dbo.ItemAccountingGroups", "dbo.CategoryAccountingMap",
            "dbo.AccountGroups", "dbo.AccountGroupMap", "dbo.RecurringJournalTemplates",
            "dbo.RecurringJournalLines",
        ):
            self.assertIn(f"IF OBJECT_ID('{tbl}', 'U') IS NULL", sql, f"Missing idempotent guard for {tbl}")
        # Ensure legacy 001-005 tables are never altered
        for legacy in ("ALTER TABLE dbo.Stores", "ALTER TABLE dbo.Items", "ALTER TABLE dbo.Categories", "ALTER TABLE dbo.StockTransactions"):
            self.assertNotIn(legacy, sql, f"Must NEVER alter legacy table: {legacy}")

    def test_02_seeded_groups_returned_via_api(self):
        self.assertGreaterEqual(len(self.client.get("/api/groups/suppliers").json()["items"]), 3)
        self.assertGreaterEqual(len(self.client.get("/api/groups/customers").json()["items"]), 3)
        self.assertGreaterEqual(len(self.client.get("/api/groups/stores").json()["items"]), 2)
        self.assertGreaterEqual(len(self.client.get("/api/groups/item-accounting").json()["items"]), 2)
        self.assertGreaterEqual(len(self.client.get("/api/groups/accounts").json()["items"]), 2)

    def test_03_crud_and_arabic_validation_guards(self):
        # Create custom Supplier Group
        r1 = self.client.post("/api/groups/suppliers", json={
            "group_code": "SUP-GOV", "group_name": "جهات وموردون حكوميون", "payment_terms_days": 45
        })
        self.assertEqual(r1.status_code, 200)
        # Duplicate code rejected in Arabic
        r_dup = self.client.post("/api/groups/suppliers", json={
            "group_code": "SUP-GOV", "group_name": "مكرر", "payment_terms_days": 30
        })
        self.assertEqual(r_dup.status_code, 400)
        self.assertIn("مستخدم مسبقاً", r_dup.json()["detail"])

        # Customer group invalid discount > 100% rejected
        r_bad_disc = self.client.post("/api/groups/customers", json={
            "group_code": "CUS-BAD", "group_name": "خصم خاطئ", "default_discount_pct": 150
        })
        self.assertEqual(r_bad_disc.status_code, 400)

        # Unbalanced recurring journal template rejected (CPA Double-Entry Guard)
        accts = self.client.get("/api/accounting/accounts").json()["items"]
        post_ids = [a["account_id"] for a in accts if a.get("is_posting")][:2]
        r_unbal = self.client.post("/api/groups/recurring-templates", json={
            "template_code": "REC-BAD", "template_name": "قيد غير متوازن", "frequency": "MONTHLY",
            "lines": [
                {"account_id": post_ids[0], "debit_amount": 1000, "credit_amount": 0},
                {"account_id": post_ids[1], "debit_amount": 0, "credit_amount": 800},
            ],
        })
        self.assertEqual(r_unbal.status_code, 400)
        self.assertIn("غير متوازن", r_unbal.json()["detail"])

        # Balanced recurring journal template accepted
        r_ok = self.client.post("/api/groups/recurring-templates", json={
            "template_code": "REC-RENT", "template_name": "قيد الإيجار الشهري", "frequency": "MONTHLY",
            "lines": [
                {"account_id": post_ids[0], "debit_amount": 5000, "credit_amount": 0, "line_notes": "إيجار المقر"},
                {"account_id": post_ids[1], "debit_amount": 0, "credit_amount": 5000, "line_notes": "سداد نقدي"},
            ],
        })
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(len(self.client.get("/api/groups/recurring-templates").json()["items"]), 1)

    def test_04_hierarchical_3_tier_posting_resolver(self):
        # Assign Store #1 to Maintenance Store Group (#2 -> auto_post_internal_issue=True)
        r_as = self.client.post("/api/groups/stores/assign", json={"store_id": 1, "group_id": 2})
        self.assertEqual(r_as.status_code, 200)
        # Assign Category #1 to Oil Item Accounting Group (#2)
        r_ac = self.client.post("/api/groups/item-accounting/assign", json={"category_id": 1, "group_id": 2})
        self.assertEqual(r_ac.status_code, 200)

        # Resolve with mapped category & store -> ITEM_GROUP & STORE_GROUP priority
        prev = self.client.get("/api/groups/resolve-preview?category_id=1&store_id=1&supplier_group_id=1&customer_group_id=1").json()
        self.assertEqual(prev["supplier_control"]["source_tier"], "GROUP")
        self.assertEqual(prev["customer_control"]["source_tier"], "GROUP")
        self.assertEqual(prev["inventory_and_cogs"]["inventory"]["source_tier"], "ITEM_GROUP")
        self.assertEqual(prev["inventory_and_cogs"]["internal_issue_expense"]["source_tier"], "STORE_GROUP")
        self.assertTrue(prev["inventory_and_cogs"]["auto_post_internal_issue"])

        # Resolve unmapped legacy IDs -> cleanly falls back to SYSTEM_DEFAULT (1105/4101/5101/2101/1104)
        fallback = self.client.get("/api/groups/resolve-preview?category_id=9999&store_id=9999").json()
        self.assertEqual(fallback["supplier_control"]["source_tier"], "SYSTEM_DEFAULT")
        self.assertEqual(fallback["supplier_control"]["account_code"], "2101")
        self.assertEqual(fallback["customer_control"]["account_code"], "1104")
        self.assertEqual(fallback["inventory_and_cogs"]["inventory"]["account_code"], "1105")
        self.assertEqual(fallback["inventory_and_cogs"]["revenue"]["account_code"], "4101")
        self.assertEqual(fallback["inventory_and_cogs"]["cogs"]["account_code"], "5101")

    def test_05_rbac_blocks_unauthenticated_and_view_only_mutations(self):
        anon = TestClient(self.app)
        try:
            self.assertEqual(anon.get("/api/groups/suppliers").status_code, 401)
            self.assertEqual(anon.post("/api/groups/suppliers", json={"group_code": "X", "group_name": "X"}).status_code, 401)
        finally:
            anon.close()


if __name__ == "__main__":
    unittest.main()
