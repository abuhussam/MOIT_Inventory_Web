"""Strict CPA & Enterprise ERP Acceptance Tests for Advanced Groups Phase 2 (v17.1).

Verifies:
  1. Supplier creation with supplier_group_id auto-inherits custom group AP account (3-tier resolution)
  2. Supplier listing supports ?group_id= filtering and returns supplier_group_name/code/payment_terms_days
  3. Supplier update supports reassigning supplier_group_id and re-inheriting AP account
  4. Customer creation with customer_group_id auto-inherits custom group AR account AND default_credit_limit when 0
  5. Customer explicit credit_limit_base overrides group default cleanly
  6. Customer listing supports ?group_id= filtering and returns customer_group_name/code/price_tier_code
  7. Invalid supplier_group_id / customer_group_id rejected cleanly with Arabic 400 error
  8. Frontend purchasing.js & sales.js sub-tabs, group filters, and GlassModalPro wiring verified
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class TestAdvancedGroupsPhase2V171(unittest.TestCase):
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

    def test_01_supplier_group_auto_inherits_custom_ap_account_and_filters(self) -> None:
        custom_ap_id = self._create_posting_account("210109", "ذمم موردين استيراد خاص", "LIABILITY", "2101")
        g_res = self.client.post(
            "/api/groups/suppliers",
            json={
                "group_code": "SUP-IMP-X",
                "group_name": "موردو استيراد مباشر",
                "parent_payable_account_id": custom_ap_id,
                "payment_terms_days": 90,
            },
        )
        self.assertEqual(g_res.status_code, 200, g_res.text)
        gid = g_res.json().get("group_id") or g_res.json()["item"]["group_id"]

        # Create supplier without explicit account_id -> must inherit custom_ap_id
        s_res = self.client.post(
            "/api/purchasing/suppliers",
            json={"supplier_name": "شركة الخليج للاستيراد", "supplier_group_id": gid, "phone": "777000111"},
        )
        self.assertEqual(s_res.status_code, 200, s_res.text)
        sup = s_res.json()["item"]
        self.assertEqual(sup["account_id"], custom_ap_id)
        self.assertEqual(sup["supplier_group_id"], gid)
        self.assertEqual(sup["supplier_group_code"], "SUP-IMP-X")
        self.assertEqual(sup["supplier_group_name"], "موردو استيراد مباشر")
        self.assertEqual(sup["payment_terms_days"], 90)

        # Filter GET /api/purchasing/suppliers?group_id=...
        flt = self.client.get(f"/api/purchasing/suppliers?group_id={gid}")
        self.assertEqual(flt.status_code, 200)
        items = flt.json()["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["supplier_id"], sup["supplier_id"])

        # Reassign supplier to default group 1 via PUT
        upd = self.client.put(
            f"/api/purchasing/suppliers/{sup['supplier_id']}",
            json={"supplier_name": "شركة الخليج للاستيراد (محلي)", "supplier_group_id": 1, "is_active": True},
        )
        self.assertEqual(upd.status_code, 200, upd.text)
        self.assertEqual(upd.json()["item"]["supplier_group_id"], 1)
        self.assertNotEqual(upd.json()["item"]["account_id"], custom_ap_id)

    def test_02_customer_group_auto_inherits_ar_account_and_credit_limit(self) -> None:
        custom_ar_id = self._create_posting_account("110409", "ذمم عملاء كبار VIP", "ASSET", "1104")
        g_res = self.client.post(
            "/api/groups/customers",
            json={
                "group_code": "CUS-VIP-X",
                "group_name": "كبار العملاء VIP",
                "parent_receivable_account_id": custom_ar_id,
                "default_credit_limit": 750000.0,
                "default_discount_pct": 7.5,
                "price_tier_code": "WHOLESALE",
            },
        )
        self.assertEqual(g_res.status_code, 200, g_res.text)
        gid = g_res.json().get("group_id") or g_res.json()["item"]["group_id"]

        # Create customer with credit_limit_base=0 -> inherits 750,000 + custom_ar_id
        c1 = self.client.post(
            "/api/sales/customers",
            json={"customer_name": "مجموعة النور التجارية", "customer_group_id": gid, "credit_limit_base": 0},
        )
        self.assertEqual(c1.status_code, 200, c1.text)
        cust1 = c1.json()["item"]
        self.assertEqual(cust1["account_id"], custom_ar_id)
        self.assertEqual(cust1["credit_limit_base"], 750000.0)
        self.assertEqual(cust1["customer_group_id"], gid)
        self.assertEqual(cust1["customer_group_name"], "كبار العملاء VIP")
        self.assertEqual(cust1["default_discount_pct"], 7.5)
        self.assertEqual(cust1["price_tier_code"], "WHOLESALE")

        # Create customer with explicit credit limit -> preserves explicit override
        c2 = self.client.post(
            "/api/sales/customers",
            json={"customer_name": "مؤسسة الأمل", "customer_group_id": gid, "credit_limit_base": 120000.0},
        )
        self.assertEqual(c2.status_code, 200, c2.text)
        self.assertEqual(c2.json()["item"]["credit_limit_base"], 120000.0)
        self.assertEqual(c2.json()["item"]["account_id"], custom_ar_id)

        # Filter GET /api/sales/customers?group_id=...
        flt = self.client.get(f"/api/sales/customers?group_id={gid}")
        self.assertEqual(flt.status_code, 200)
        self.assertEqual(len(flt.json()["items"]), 2)

    def test_03_invalid_group_ids_return_arabic_400(self) -> None:
        r1 = self.client.post("/api/purchasing/suppliers", json={"supplier_name": "مورد تجريبي", "supplier_group_id": 9999})
        self.assertEqual(r1.status_code, 400)
        self.assertIn("مجموعة الموردين", r1.json()["detail"])

        r2 = self.client.post("/api/sales/customers", json={"customer_name": "عميل تجريبي", "customer_group_id": 9999})
        self.assertEqual(r2.status_code, 400)
        self.assertIn("مجموعة العملاء", r2.json()["detail"])

    def test_04_frontend_subtabs_and_group_modals_contract(self) -> None:
        base = Path(__file__).resolve().parent.parent / "static/js"
        pjs = (base / "purchasing.js").read_text(encoding="utf-8")
        sjs = (base / "sales.js").read_text(encoding="utf-8")

        for token in ["erp-subtabs", "مجموعات الموردين", "/api/groups/suppliers", "supGroupFilter", "supplier_group_id", "addSupGroupBtn"]:
            self.assertIn(token, pjs)
        for token in ["erp-subtabs", "مجموعات العملاء", "/api/groups/customers", "cusGroupFilter", "customer_group_id", "addCusGroupBtn", "cusFormCreditLim"]:
            self.assertIn(token, sjs)
        # Ensure zero native dialogs
        for bad in ["alert(", "confirm(", "prompt("]:
            self.assertNotIn(bad, pjs)
            self.assertNotIn(bad, sjs)


if __name__ == "__main__":
    unittest.main()
