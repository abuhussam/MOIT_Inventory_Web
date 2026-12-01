"""Automated verification suite for MOIT Inventory Web — Phase 2 (Master Data & RBAC)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class TestPhase2MasterDataAndRbac(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.state = SecurityStateStore(Path(self._tmp.name) / "state.json")
        self.store = DemoDataStore()
        self.cfg = AppSettings(mode="demo")
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.state)
        self.admin = TestClient(self.app)
        self.clerk = TestClient(self.app)
        self.assertEqual(self.admin.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).status_code, 200)
        self.assertEqual(self.clerk.post("/api/auth/login", json={"username": "store_clerk", "password": "Clerk@2026"}).status_code, 200)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_stores_hierarchy_auto_code_and_delete_guard(self) -> None:
        nxt = self.admin.get("/api/master/stores/next-code?is_root=true").json()["next_code"]
        self.assertTrue(nxt.startswith("MAIN-"))

        created = self.admin.post("/api/master/stores", json={"store_name": "مخزن المعلا الجديد", "parent_store_id": 1})
        self.assertEqual(created.status_code, 200)
        item = created.json()["item"]
        self.assertTrue(item["store_code"].startswith("SUB-"))

        # Parent store 1 has children -> deleting it must fail with 400
        self.assertEqual(self.admin.delete("/api/master/stores/1").status_code, 400)

        # Leaf store deletion succeeds
        self.assertEqual(self.admin.delete(f"/api/master/stores/{item['store_id']}").status_code, 200)

        # Limited clerk has no Stores permission -> 403
        self.assertEqual(self.clerk.get("/api/master/stores").status_code, 403)

    def test_categories_units_and_items_multi_units(self) -> None:
        cat = self.admin.post("/api/master/categories", json={"category_name": "فلاتر هواء", "parent_category_id": 1})
        self.assertEqual(cat.status_code, 200)
        self.assertTrue(cat.json()["item"]["category_code"].startswith("CAT-SUB-"))

        unit = self.admin.post("/api/master/units", json={"unit_name": "برميل 200 لتر"})
        self.assertEqual(unit.status_code, 200)
        uid = unit.json()["item"]["unit_id"]

        item = self.admin.post("/api/master/items", json={"item_name": "فلتر زيت هايلوكس", "category_id": cat.json()["item"]["category_id"], "unit_id": 4})
        self.assertEqual(item.status_code, 200)
        iid = item.json()["item"]["item_id"]
        self.assertTrue(item.json()["item"]["item_code"].startswith("ITEM-"))

        # Add secondary conversion unit
        iu = self.admin.post(f"/api/master/items/{iid}/units", json={"unit_id": uid, "conversion_factor": 200.0, "is_default": False})
        self.assertEqual(iu.status_code, 200)
        units_list = self.admin.get(f"/api/master/items/{iid}/units").json()["items"]
        self.assertEqual(len(units_list), 2)

        # Clerk can view Items but cannot add Items -> 403
        self.assertEqual(self.clerk.get("/api/master/items").status_code, 200)
        self.assertEqual(self.clerk.post("/api/master/items", json={"item_name": "غير مصرح", "category_id": 1, "unit_id": 1}).status_code, 403)

    def test_transaction_lookups_and_vehicles(self) -> None:
        for kind in ["directors", "entities", "drivers", "sectors"]:
            res = self.admin.post(f"/api/master/lookups/{kind}", json={"name": f"تجربة {kind}"})
            self.assertEqual(res.status_code, 200)

        veh = self.admin.post("/api/master/vehicles", json={
            "unique_no": "INV-99",
            "plate_no": "عدن 99999 حكومي",
            "vehicle_type": "تويوتا برادو",
            "model": "TXL",
            "color": "أبيض",
            "manufacture_year": 2024,
        })
        self.assertEqual(veh.status_code, 200)
        # Duplicate UniqueNo must return 400
        dup = self.admin.post("/api/master/vehicles", json={"unique_no": "INV-99"})
        self.assertEqual(dup.status_code, 400)

    def test_user_creation_and_21_screen_permissions_live_effect(self) -> None:
        # Create new user
        u = self.admin.post("/api/master/users", json={
            "username": "auditor1",
            "full_name": "مراقب المخزون",
            "password": "Audit@2026",
            "is_active": True,
        })
        self.assertEqual(u.status_code, 200)
        uid = u.json()["item"]["user_id"]

        # Grant Stores view permission only
        mat = self.admin.get(f"/api/master/users/{uid}/permissions").json()["items"]
        self.assertEqual(len(mat), 47)
        for row in mat:
            if row["screen_name"] in ("Dashboard", "Stores"):
                row["can_view"] = True
        save = self.admin.put(f"/api/master/users/{uid}/permissions", json={"permissions": mat})
        self.assertEqual(save.status_code, 200)

        # Login as new auditor -> can view Stores, blocked from adding Stores (403)
        auditor = TestClient(self.app)
        self.assertEqual(auditor.post("/api/auth/login", json={"username": "auditor1", "password": "Audit@2026"}).status_code, 200)
        self.assertEqual(auditor.get("/api/master/stores").status_code, 200)
        self.assertEqual(auditor.post("/api/master/stores", json={"store_name": "ممنوع"}).status_code, 403)

        # Admin disables user -> existing auditor session is immediately revoked (401)
        self.assertEqual(self.admin.put(f"/api/master/users/{uid}", json={
            "username": "auditor1", "full_name": "مراقب المخزون", "is_active": False
        }).status_code, 200)
        self.assertEqual(auditor.get("/api/auth/me").status_code, 401)


if __name__ == "__main__":
    unittest.main()
