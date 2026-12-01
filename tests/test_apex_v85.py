"""Apex Certified v8.5 regression tests: attachment integrity guards & executive RTL Excel styling."""

from __future__ import annotations

import io
import unittest

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import app


class TestApexV85Certified(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        r = cls.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        assert r.status_code == 200, r.text
        tok = r.json().get("token") or ""
        cls.headers = {"Authorization": f"Bearer {tok}"} if tok else {}

    def test_attachment_rejected_on_missing_or_cancelled_transaction(self):
        # 1. Missing transaction -> 404
        r404 = self.client.post(
            "/api/ops/transactions/999999/attachments",
            json={"file_name": "doc.txt", "content_base64": "YQ=="},
            headers=self.headers,
        )
        self.assertEqual(r404.status_code, 404, r404.text)
        self.assertIn("غير موجود", r404.text)

        # 2. Cancelled transaction -> 400
        r_in = self.client.post(
            "/api/ops/transactions",
            json={"trans_type": "IN", "to_store_id": 2, "trans_date": "2026-11-28", "lines": [{"item_id": 1, "unit_id": 1, "quantity": 1}]},
            headers=self.headers,
        )
        self.assertEqual(r_in.status_code, 200, r_in.text)
        tid = r_in.json()["item"]["trans_id"]
        rc = self.client.post(f"/api/ops/transactions/{tid}/cancel", json={"reason": "اختبار مرفق ملغى"}, headers=self.headers)
        self.assertEqual(rc.status_code, 200, rc.text)

        r400 = self.client.post(
            f"/api/ops/transactions/{tid}/attachments",
            json={"file_name": "doc.txt", "content_base64": "YQ=="},
            headers=self.headers,
        )
        self.assertEqual(r400.status_code, 400, r400.text)
        self.assertIn("ملغى", r400.text)

    def test_executive_rtl_excel_has_freeze_panes_autofilter_and_borders(self):
        r = self.client.get("/api/reports/export-excel/StockBalances?balance_filter=ALL", headers=self.headers)
        self.assertEqual(r.status_code, 200)
        wb = load_workbook(io.BytesIO(r.content))
        ws = wb.active
        self.assertTrue(ws.sheet_view.rightToLeft)
        self.assertEqual(ws.freeze_panes, "A2")
        self.assertTrue(bool(ws.auto_filter.ref))
        self.assertEqual(ws["A1"].border.bottom.style, "thin")


if __name__ == "__main__":
    unittest.main()
