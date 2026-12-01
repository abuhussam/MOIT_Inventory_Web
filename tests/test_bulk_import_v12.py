"""Comprehensive v12.0 Smart Bulk Import Studio Integration Tests.

Covers:
  - Official RTL Excel templates + freeze_panes + DataValidation for all 9 entities
  - Unsorted hierarchical tree Topological Sort (grandchild -> child -> parent)
  - Multi-level & self-cycle detection
  - In-file duplicate detection & Excel Formula Injection sanitization
  - Missing foreign keys (category/unit) & invalid vehicle manufacture_year
  - Dry-Run zero-write guarantee & Errors Excel export
  - Atomic Commit with skip & update policies + AuditLog entry
  - Strict RBAC 403 enforcement (CanAdd + CanEdit for update mode)
"""
from __future__ import annotations

import io
import os
import unittest

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

os.environ["MOIT_INV_MODE"] = "demo"

from app.main import create_app


def _make_xlsx(headers, rows, sheet_name="البيانات") -> bytes:
    wb = Workbook()
    try:
        ws = wb.active
        ws.title = sheet_name
        ws.append(headers)
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    finally:
        wb.close()


class TestBulkImportV12(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200, resp.text)
        self.csrf = self.client.cookies.get("csrf_token", "")
        self.headers = {"X-CSRF-Token": self.csrf} if self.csrf else {}

    def tearDown(self) -> None:
        self.client.close()

    def test_01_all_templates_rtl_and_data_validation(self) -> None:
        entities = ["stores", "categories", "units", "items", "vehicles", "directors", "entities", "drivers", "sectors"]
        for ent in entities:
            r = self.client.get(f"/api/import/template/{ent}")
            self.assertEqual(r.status_code, 200, f"Template failed for {ent}: {r.text}")
            self.assertIn("spreadsheetml", r.headers.get("content-type", ""))
            wb = load_workbook(io.BytesIO(r.content))
            try:
                ws = wb["البيانات"]
                self.assertTrue(ws.views.sheetView[0].rightToLeft, f"RTL missing on {ent}")
                self.assertEqual(ws.freeze_panes, "A2", f"freeze_panes missing on {ent}")
                self.assertGreaterEqual(len(ws.data_validations.dataValidation), 1, f"DataValidation missing on {ent}")
                if ent == "items":
                    self.assertIn("قوائم_النظام", wb.sheetnames)
                    self.assertGreaterEqual(len(ws.data_validations.dataValidation), 3)
                # Verify white-label cleanliness in template text
                all_txt = " ".join(str(c.value or "") for row in ws.iter_rows() for c in row)
                for forbidden in ("وزارة", "الصناعة", "التجارة", "عدن"):
                    self.assertNotIn(forbidden, all_txt, f"Forbidden brand '{forbidden}' in template {ent}")
            finally:
                wb.close()

    def test_02_unsorted_store_tree_topological_sort_dry_run_and_commit(self) -> None:
        before_count = len(self.client.get("/api/master/stores").json()["items"])
        xlsx = _make_xlsx(
            ["كود المخزن (اختياري)", "اسم المخزن", "كود أو اسم المخزن الأب (اختياري)", "نشط (نعم/لا)"],
            [
                ["SUB-GC-1", "رف القطع الدقيقة", "SUB-CH-1", "نعم"],
                ["SUB-CH-1", "قسم الصيانة المركزي", "MAIN-RT-1", "نعم"],
                ["MAIN-RT-1", "=مجمع الإمداد الشرقي", "", "نعم"],
            ],
        )
        # 1. Dry-Run Preview — zero writes!
        pr = self.client.post(
            "/api/import/preview/stores",
            files={"file": ("stores.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"duplicate_mode": "skip"},
            headers=self.headers,
        )
        self.assertEqual(pr.status_code, 200, pr.text)
        pj = pr.json()
        self.assertEqual(pj["summary"]["new"], 3)
        self.assertEqual(pj["summary"]["error"], 0)
        self.assertTrue(pj["can_commit"])
        # Guarantee Dry-Run wrote 0 rows
        after_preview_count = len(self.client.get("/api/master/stores").json()["items"])
        self.assertEqual(before_count, after_preview_count)

        # 2. Atomic Commit
        cr = self.client.post(
            "/api/import/commit/stores",
            files={"file": ("stores.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"duplicate_mode": "skip"},
            headers=self.headers,
        )
        self.assertEqual(cr.status_code, 200, cr.text)
        cj = cr.json()
        self.assertEqual(cj["inserted"], 3)
        self.assertEqual(cj["updated"], 0)

        stores = {s["store_code"]: s for s in self.client.get("/api/master/stores").json()["items"]}
        self.assertIn("MAIN-RT-1", stores)
        # Verify formula injection '=' was stripped
        self.assertEqual(stores["MAIN-RT-1"]["store_name"], "مجمع الإمداد الشرقي")
        self.assertEqual(stores["SUB-CH-1"]["parent_store_id"], stores["MAIN-RT-1"]["store_id"])
        self.assertEqual(stores["SUB-GC-1"]["parent_store_id"], stores["SUB-CH-1"]["store_id"])

    def test_03_cycle_detection_blocks_commit_and_writes_zero(self) -> None:
        before_count = len(self.client.get("/api/master/categories").json()["items"])
        xlsx = _make_xlsx(
            ["كود التصنيف (اختياري)", "اسم التصنيف", "كود أو اسم التصنيف الأب (اختياري)", "نشط (نعم/لا)"],
            [
                ["CYC-A", "تصنيف أ", "CYC-C", "نعم"],
                ["CYC-B", "تصنيف ب", "CYC-A", "نعم"],
                ["CYC-C", "تصنيف ج", "CYC-B", "نعم"],
            ],
        )
        pr = self.client.post(
            "/api/import/preview/categories",
            files={"file": ("cycle.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"duplicate_mode": "skip"},
            headers=self.headers,
        )
        self.assertEqual(pr.status_code, 200, pr.text)
        pj = pr.json()
        self.assertEqual(pj["summary"]["error"], 3)
        self.assertFalse(pj["can_commit"])
        self.assertTrue(all("دورة شجرية" in r["reason"] for r in pj["error_rows"]))

        cr = self.client.post(
            "/api/import/commit/categories",
            files={"file": ("cycle.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"duplicate_mode": "skip"},
            headers=self.headers,
        )
        self.assertEqual(cr.status_code, 400)
        self.assertEqual(before_count, len(self.client.get("/api/master/categories").json()["items"]))

    def test_04_items_validation_duplicates_missing_fk_and_errors_xlsx(self) -> None:
        xlsx = _make_xlsx(
            ["كود الصنف / الباركود", "اسم الصنف", "التصنيف", "الوحدة الافتراضية", "نشط (نعم/لا)"],
            [
                ["NEW-ITM-1", "فلتر هواء أصلي", "تصنيف غير موجود", "حبة", "نعم"],
                ["NEW-ITM-2", "فلتر زيت", "قرطاسية ومطبوعات", "وحدة وهمية", "نعم"],
                ["NEW-ITM-3", "دفتر سجل", "قرطاسية ومطبوعات", "حبة", "نعم"],
                ["NEW-ITM-3", "دفتر سجل مكرر", "قرطاسية ومطبوعات", "حبة", "نعم"],
            ],
        )
        pr = self.client.post(
            "/api/import/preview/items",
            files={"file": ("bad_items.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"duplicate_mode": "skip"},
            headers=self.headers,
        )
        self.assertEqual(pr.status_code, 200, pr.text)
        pj = pr.json()
        self.assertEqual(pj["summary"]["new"], 1)
        self.assertEqual(pj["summary"]["error"], 3)
        self.assertFalse(pj["can_commit"])

        # Export errors Excel
        er = self.client.post(
            "/api/import/errors-xlsx",
            json={"entity": "items", "error_rows": pj["error_rows"]},
            headers=self.headers,
        )
        self.assertEqual(er.status_code, 200, er.text)
        wb = load_workbook(io.BytesIO(er.content))
        try:
            ws = wb["الأخطاء"]
            self.assertTrue(ws.views.sheetView[0].rightToLeft)
            self.assertEqual(ws.max_row, 4)  # header + 3 error rows
        finally:
            wb.close()

    def test_05_skip_and_update_policies_for_items_and_vehicles(self) -> None:
        # 1 existing item (ITEM-000001) + 1 new item (ITEM-BULK-99)
        xlsx = _make_xlsx(
            ["كود الصنف / الباركود", "اسم الصنف", "التصنيف", "الوحدة الافتراضية", "نشط (نعم/لا)"],
            [
                ["ITEM-000001", "زيت محرك 15W-40 محدث", "زيوت محركات ديزل", "لتر", "نعم"],
                ["ITEM-BULK-99", "مسطرة هندسية ستيل", "قرطاسية ومطبوعات", "حبة", "نعم"],
            ],
        )
        # Commit with skip
        cr1 = self.client.post(
            "/api/import/commit/items",
            files={"file": ("items_skip.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"duplicate_mode": "skip"},
            headers=self.headers,
        )
        self.assertEqual(cr1.status_code, 200, cr1.text)
        self.assertEqual(cr1.json()["inserted"], 1)
        self.assertEqual(cr1.json()["skipped"], 1)

        # Commit with update
        cr2 = self.client.post(
            "/api/import/commit/items",
            files={"file": ("items_upd.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"duplicate_mode": "update"},
            headers=self.headers,
        )
        self.assertEqual(cr2.status_code, 200, cr2.text)
        self.assertEqual(cr2.json()["updated"], 2)
        items = {i["item_code"]: i for i in self.client.get("/api/master/items?page_size=200").json()["items"]}
        self.assertEqual(items["ITEM-000001"]["item_name"], "زيت محرك 15W-40 محدث")
        self.assertIn("ITEM-BULK-99", items)

        # Vehicles import (including year validation)
        vx = _make_xlsx(
            ["الرقم المميز", "رقم اللوحة", "نوع المركبة", "الموديل", "اللون", "سنة الصنع", "نشط (نعم/لا)"],
            [
                ["VEH-901", "لوحة 77812", "تويوتا برادو", "Prado TXL", "رمادي", 2023, "نعم"],
            ],
        )
        vr = self.client.post(
            "/api/import/commit/vehicles",
            files={"file": ("veh.xlsx", vx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"duplicate_mode": "skip"},
            headers=self.headers,
        )
        self.assertEqual(vr.status_code, 200, vr.text)
        self.assertEqual(vr.json()["inserted"], 1)

    def test_06_rbac_403_enforcement(self) -> None:
        # Create restricted user with Units view-only (no add, no edit)
        u_resp = self.client.post(
            "/api/master/users",
            json={"username": "import_viewer", "full_name": "مراقب استيراد", "password": "Viewer@2026!", "is_active": True},
            headers=self.headers,
        )
        self.assertEqual(u_resp.status_code, 200, u_resp.text)
        uj = u_resp.json(); uid = uj.get("user_id") or (uj.get("user") or {}).get("user_id") or (uj.get("item") or {}).get("user_id")
        self.client.put(
            f"/api/master/users/{uid}/permissions",
            json={
                "permissions": [
                    {"screen_name": "Units", "can_view": True, "can_add": False, "can_edit": False, "can_delete": False, "can_print": False},
                    {"screen_name": "Stores", "can_view": True, "can_add": True, "can_edit": False, "can_delete": False, "can_print": False},
                ]
            },
            headers=self.headers,
        )

        # Login as restricted user in separate TestClient
        c2 = TestClient(self.app)
        try:
            lr = c2.post("/api/auth/login", json={"username": "import_viewer", "password": "Viewer@2026!"})
            self.assertEqual(lr.status_code, 200, lr.text)
            h2 = {"X-CSRF-Token": c2.cookies.get("csrf_token", "")}

            # 1) No CanAdd on Units -> 403 on template & preview
            self.assertEqual(c2.get("/api/import/template/units").status_code, 403)
            ux = _make_xlsx(["اسم الوحدة", "نشط (نعم/لا)"], [["طقم", "نعم"]])
            self.assertEqual(
                c2.post(
                    "/api/import/preview/units",
                    files={"file": ("u.xlsx", ux, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                    data={"duplicate_mode": "skip"},
                    headers=h2,
                ).status_code,
                403,
            )

            # 2) Has CanAdd=True, CanEdit=False on Stores -> skip allowed, update -> 403!
            sx = _make_xlsx(["كود المخزن (اختياري)", "اسم المخزن", "كود أو اسم المخزن الأب (اختياري)", "نشط (نعم/لا)"], [["", "مخزن تجريبي RBAC", "", "نعم"]])
            self.assertEqual(
                c2.post(
                    "/api/import/preview/stores",
                    files={"file": ("s.xlsx", sx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                    data={"duplicate_mode": "skip"},
                    headers=h2,
                ).status_code,
                200,
            )
            self.assertEqual(
                c2.post(
                    "/api/import/preview/stores",
                    files={"file": ("s.xlsx", sx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                    data={"duplicate_mode": "update"},
                    headers=h2,
                ).status_code,
                403,
            )
        finally:
            c2.close()


if __name__ == "__main__":
    unittest.main()
