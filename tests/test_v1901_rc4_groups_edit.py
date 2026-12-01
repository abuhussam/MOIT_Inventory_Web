"""v19.0.1-rc4 Regression Suite — Full Edit & Active/Inactive Toggle for All 5 Advanced Groups."""
from __future__ import annotations

import unittest
from pathlib import Path
from fastapi.testclient import TestClient

from app.config import AppSettings
from app.main import create_app


ROOT = Path(__file__).resolve().parent.parent


class TestV1901RC4GroupsEdit(unittest.TestCase):
    def _client(self):
        app = create_app(AppSettings(mode="demo"))
        c = TestClient(app)
        r = c.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)
        return app, c

    def test_01_edit_all_five_groups_and_active_toggle_and_audit(self):
        app, c = self._client()

        # 1. Supplier Group PUT
        r1 = c.put("/api/groups/suppliers/1", json={
            "group_code": "SUP-LOC", "group_name": "موردون محليون (محدّث)",
            "payment_terms_days": 45, "is_active": False,
        })
        self.assertEqual(r1.status_code, 200, r1.text)
        self.assertEqual(r1.json()["group_name"], "موردون محليون (محدّث)")
        self.assertEqual(r1.json()["payment_terms_days"], 45)
        self.assertFalse(r1.json()["is_active"])

        # 2. Customer Group PUT
        r2 = c.put("/api/groups/customers/1", json={
            "group_code": "CUS-WHL", "group_name": "عملاء الجملة VIP",
            "default_credit_limit": 350000.0, "default_discount_pct": 7.5,
            "price_tier_code": "WHOLESALE", "is_active": True,
        })
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertEqual(r2.json()["default_credit_limit"], 350000.0)
        self.assertEqual(r2.json()["default_discount_pct"], 7.5)

        # 3. Store Group PUT
        r3 = c.put("/api/groups/stores/1", json={
            "group_code": "STR-COM", "group_name": "مخازن تجارية رئيسية",
            "auto_post_internal_issue": True, "is_active": True,
        })
        self.assertEqual(r3.status_code, 200, r3.text)
        self.assertTrue(r3.json()["auto_post_internal_issue"])

        # 4. Item Accounting Group PUT
        r4 = c.put("/api/groups/item-accounting/1", json={
            "group_code": "ITM-GEN", "group_name": "بضاعة تجارية (معدّلة)",
            "is_active": False,
        })
        self.assertEqual(r4.status_code, 200, r4.text)
        self.assertFalse(r4.json()["is_active"])

        # 5. Account Group PUT
        r5 = c.put("/api/groups/accounts/1", json={
            "group_code": "AG-CF-OPS", "group_name": "التدفقات التشغيلية المحدّثة",
            "group_type": "CASHFLOW", "description": "وصف محدّث", "is_active": True,
        })
        self.assertEqual(r5.status_code, 200, r5.text)
        self.assertEqual(r5.json()["description"], "وصف محدّث")

        # Audit logs recorded for all 5 edits
        entities = {a["entity_name"] for a in app.state.store.audit_logs if a["action_type"] == "EDIT"}
        for ent in ("SupplierGroups", "CustomerGroups", "StoreGroups", "ItemAccountingGroups", "AccountGroups"):
            self.assertIn(ent, entities)

    def test_02_duplicate_code_400_missing_404_and_rbac_403(self):
        app, c = self._client()
        # Duplicate code on edit -> 400
        dup = c.put("/api/groups/suppliers/1", json={
            "group_code": "SUP-EXT", "group_name": "تعارض كود", "payment_terms_days": 30,
        })
        self.assertEqual(dup.status_code, 400)

        # Missing group_id -> 404 across all 5 endpoints
        for url, body in [
            ("/api/groups/suppliers/9999", {"group_code": "X", "group_name": "X"}),
            ("/api/groups/customers/9999", {"group_code": "X", "group_name": "X"}),
            ("/api/groups/stores/9999", {"group_code": "X", "group_name": "X"}),
            ("/api/groups/item-accounting/9999", {"group_code": "X", "group_name": "X"}),
            ("/api/groups/accounts/9999", {"group_code": "X", "group_name": "X"}),
        ]:
            res = c.put(url, json=body)
            self.assertEqual(res.status_code, 404, f"{url} -> {res.status_code}")

        # View-only user blocked with 403
        u_res = c.post("/api/master/users", json={"username": "viewer_grp", "full_name": "مراقب", "password": "Viewer@2026", "is_active": True})
        self.assertEqual(u_res.status_code, 200)
        uid = (u_res.json().get("item") or u_res.json())["user_id"]
        perms = c.get(f"/api/master/users/{uid}/permissions").json()["items"]
        for row in perms:
            row["can_view"] = True
            row["can_add"] = False
            row["can_edit"] = False
            row["can_delete"] = False
        c.put(f"/api/master/users/{uid}/permissions", json={"permissions": perms})

        vc = TestClient(app)
        vc.post("/api/auth/login", json={"username": "viewer_grp", "password": "Viewer@2026"})
        r_forb = vc.put("/api/groups/suppliers/1", json={"group_code": "SUP-LOC", "group_name": "محاولة"})
        self.assertEqual(r_forb.status_code, 403)

    def test_03_frontend_edit_buttons_wired_across_all_5_groups(self):
        checks = [
            ("static/js/purchasing.js", "edit-sup-grp-btn", "/api/groups/suppliers/"),
            ("static/js/sales.js", "edit-cus-grp-btn", "/api/groups/customers/"),
            ("static/js/master.js", "edit-store-grp-btn", "/api/groups/stores/"),
            ("static/js/master.js", "edit-item-grp-btn", "/api/groups/item-accounting/"),
            ("static/js/accounting.js", "edit-ag-btn", "/api/groups/accounts/"),
        ]
        for rel, cls, api_path in checks:
            txt = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn(cls, txt, f"Missing {cls} in {rel}")
            self.assertIn(api_path, txt, f"Missing {api_path} in {rel}")


if __name__ == "__main__":
    unittest.main()
