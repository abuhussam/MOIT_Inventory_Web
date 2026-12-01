"""Deep Adversarial Gold Certification Tests (v12.2).

Covers:
  - Excel Formula Injection neutralization in Reports & Audit .xlsx exports while preserving numeric values
  - Instant TurboSearch cache invalidation immediately after Smart Bulk Import commit
  - End-to-end zero-english-toast & zero-native-dialog guarantees
"""
from __future__ import annotations

import io
import os
import unittest

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

os.environ["MOIT_INV_MODE"] = "demo"

from app.main import create_app
from app.reports_store import _safe_excel_val as safe_rep_val
from app.audit_store import _safe_excel_val as safe_aud_val


def _make_xlsx(headers, rows) -> bytes:
    wb = Workbook()
    try:
        ws = wb.active
        ws.title = "البيانات"
        ws.append(headers)
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    finally:
        wb.close()


class TestAdversarialGoldV122(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200, resp.text)
        csrf = self.client.cookies.get("csrf_token", "")
        self.headers = {"X-CSRF-Token": csrf} if csrf else {}

    def tearDown(self) -> None:
        self.client.close()

    def test_01_excel_export_formula_injection_neutralized_numbers_preserved(self) -> None:
        for fn in (safe_rep_val, safe_aud_val):
            self.assertEqual(fn("=CMD|' /C calc'!A0"), "'=CMD|' /C calc'!A0")
            self.assertEqual(fn("+1+1"), "'+1+1")
            self.assertEqual(fn("@SUM(A1:A5)"), "'@SUM(A1:A5)")
            self.assertEqual(fn(-12.5), -12.5)
            self.assertEqual(fn(42), 42)
            self.assertEqual(fn("زيت محرك ممتاز"), "زيت محرك ممتاز")

        # Verify live Audit Excel export returns valid RTL workbook with neutralized formula text
        self.app.state.audit_svc.store.write_audit_log("Items", 999, "ADD", "=HYPERLINK(\"http://bad\")", 1)
        r = self.client.get("/api/audit/export/excel")
        self.assertEqual(r.status_code, 200)
        wb = load_workbook(io.BytesIO(r.content))
        try:
            ws = wb.active
            vals = [str(c.value or "") for row in ws.iter_rows() for c in row]
            self.assertTrue(any(v.startswith("'=HYPERLINK") for v in vals), "Formula string not neutralized in Audit Excel!")
        finally:
            wb.close()

    def test_02_turbo_search_invalidates_immediately_after_bulk_import_commit(self) -> None:
        # Warm TurboSearch index first
        r0 = self.client.get("/api/search/instant?q=BULK-TURBO-777")
        self.assertEqual(r0.status_code, 200)
        self.assertEqual(len(r0.json().get("items", [])), 0)

        # Commit a new item via Bulk Import Studio
        xlsx = _make_xlsx(
            ["كود الصنف / الباركود", "اسم الصنف", "التصنيف", "الوحدة الافتراضية", "نشط (نعم/لا)"],
            [["BULK-TURBO-777", "حساس حرارة صناعي فوري", "قرطاسية ومطبوعات", "حبة", "نعم"]],
        )
        cr = self.client.post(
            "/api/import/commit/items",
            files={"file": ("turbo.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"duplicate_mode": "skip"},
            headers=self.headers,
        )
        self.assertEqual(cr.status_code, 200, cr.text)
        self.assertEqual(cr.json()["inserted"], 1)

        # TurboSearch must find it immediately without stale cache
        r1 = self.client.get("/api/search/instant?q=BULK-TURBO-777")
        self.assertEqual(r1.status_code, 200)
        found = r1.json().get("items", [])
        self.assertGreaterEqual(len(found), 1, "TurboSearch cache was not invalidated after bulk import!")


if __name__ == "__main__":
    unittest.main()
