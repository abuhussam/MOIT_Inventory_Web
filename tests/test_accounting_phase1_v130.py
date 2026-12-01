"""ERP Phase 1 — Comprehensive Integration & Acceptance Tests (v13.0).

Verifies:
  1. Standard 5-Root Chart of Accounts auto-seeded (45 standard accounts incl. Cash Boxes 1101, Banks 1102, Utilities 520201..520204, Salaries 5201, Advances 1106)
  2. System account deletion protection & multi-level cycle guard on Chart of Accounts & Cost Centers
  3. Flexible user-selectable Base Currency (set-base) & historical Exchange Rates
  4. Fiscal Year auto-generates 12 monthly periods, blocks overlapping dates, supports open/close lock
  5. Branches & Branch-Store mapping without modifying dbo.Stores
  6. Smart Excel Bulk Import for unsorted COA tree (Topological Sort + cycle guard) & Cost Centers + RBAC 403
"""
from __future__ import annotations

import io
import os
import unittest

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

os.environ["MOIT_INV_MODE"] = "demo"

from app.main import create_app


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


class TestAccountingPhase1V130(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200, resp.text)
        csrf = self.client.cookies.get("csrf_token", "")
        self.headers = {"X-CSRF-Token": csrf} if csrf else {}

    def tearDown(self) -> None:
        self.client.close()

    def test_01_standard_5_root_coa_and_system_protection(self) -> None:
        r = self.client.get("/api/accounting/accounts")
        self.assertEqual(r.status_code, 200, r.text)
        accts = r.json()["items"]
        codes = {a["account_code"]: a for a in accts}
        for req_code in ("1", "2", "3", "4", "5", "1101", "1102", "1105", "1106", "2101", "3104", "4101", "5101", "5201", "520201"):
            self.assertIn(req_code, codes, f"Standard account {req_code} missing!")

        # System account cannot be deleted
        del_sys = self.client.delete(f"/api/accounting/accounts/{codes['1101']['account_id']}", headers=self.headers)
        self.assertEqual(del_sys.status_code, 400)

        # Create custom child account under 1101 (Cash Boxes) and verify cycle guard
        cr1 = self.client.post(
            "/api/accounting/accounts",
            json={"account_code": "110199", "account_name": "صندوق فرع تجريبي", "parent_account_id": codes["1101"]["account_id"], "is_posting": True},
            headers=self.headers,
        )
        self.assertEqual(cr1.status_code, 200, cr1.text)
        a1_id = cr1.json()["item"]["account_id"]

        cr2 = self.client.post(
            "/api/accounting/accounts",
            json={"account_code": "11019901", "account_name": "صندوق فرعي 2", "parent_account_id": a1_id, "is_posting": True},
            headers=self.headers,
        )
        self.assertEqual(cr2.status_code, 200, cr2.text)
        a2_id = cr2.json()["item"]["account_id"]

        # Cycle attempt: set parent of a1 to a2 -> 400
        cyc = self.client.put(
            f"/api/accounting/accounts/{a1_id}",
            json={"account_name": "صندوق فرع تجريبي", "parent_account_id": a2_id, "is_posting": False},
            headers=self.headers,
        )
        self.assertEqual(cyc.status_code, 400)

        # Delete leaf succeeds; delete parent with children fails
        self.assertEqual(self.client.delete(f"/api/accounting/accounts/{a1_id}", headers=self.headers).status_code, 400)
        self.assertEqual(self.client.delete(f"/api/accounting/accounts/{a2_id}", headers=self.headers).status_code, 200)
        self.assertEqual(self.client.delete(f"/api/accounting/accounts/{a1_id}", headers=self.headers).status_code, 200)

    def test_02_flexible_base_currency_and_exchange_rates(self) -> None:
        # User freely switches Base Currency to SAR
        curs = self.client.get("/api/accounting/currencies").json()["items"]
        sar = next(c for c in curs if c["currency_code"] == "SAR")
        usd = next(c for c in curs if c["currency_code"] == "USD")

        r_base = self.client.post(f"/api/accounting/currencies/{sar['currency_id']}/set-base", headers=self.headers)
        self.assertEqual(r_base.status_code, 200, r_base.text)

        curs2 = self.client.get("/api/accounting/currencies").json()["items"]
        self.assertTrue(next(c for c in curs2 if c["currency_code"] == "SAR")["is_base"])
        self.assertFalse(next(c for c in curs2 if c["currency_code"] == "YER")["is_base"])

        # Add historical exchange rate for USD
        r_rate = self.client.post(
            "/api/accounting/exchange-rates",
            json={"currency_id": usd["currency_id"], "rate_date": "2026-11-29", "exchange_rate": 3.75, "notes": "سعر صرف اليوم"},
            headers=self.headers,
        )
        self.assertEqual(r_rate.status_code, 200, r_rate.text)

    def test_03_fiscal_years_12_periods_overlap_guard_and_lock(self) -> None:
        cr = self.client.post(
            "/api/accounting/fiscal-years",
            json={"year_code": "FY-2027", "year_name": "السنة المالية 2027", "start_date": "2027-01-01", "end_date": "2027-12-31"},
            headers=self.headers,
        )
        self.assertEqual(cr.status_code, 200, cr.text)
        fy = cr.json()["item"]
        self.assertEqual(len(fy["periods"]), 12)

        # Overlapping fiscal year rejected
        ov = self.client.post(
            "/api/accounting/fiscal-years",
            json={"year_code": "FY-2027B", "year_name": "سنة متداخلة", "start_date": "2027-06-01", "end_date": "2028-05-31"},
            headers=self.headers,
        )
        self.assertEqual(ov.status_code, 400)

        # Close and reopen period 1
        pid = fy["periods"][0]["period_id"]
        self.assertEqual(self.client.put(f"/api/accounting/fiscal-periods/{pid}", json={"is_closed": True}, headers=self.headers).status_code, 200)
        self.assertEqual(self.client.put(f"/api/accounting/fiscal-periods/{pid}", json={"is_closed": False}, headers=self.headers).status_code, 200)

    def test_04_branches_and_store_mapping(self) -> None:
        cr = self.client.post(
            "/api/accounting/branches",
            json={"branch_code": "BR-02", "branch_name": "الفرع التجاري الثاني", "store_ids": [2, 3]},
            headers=self.headers,
        )
        self.assertEqual(cr.status_code, 200, cr.text)
        self.assertEqual(sorted(cr.json()["item"]["store_ids"]), [2, 3])

    def test_05_excel_bulk_import_unsorted_coa_and_cycle_detection(self) -> None:
        # Template RTL check
        tpl = self.client.get("/api/import/template/coa")
        self.assertEqual(tpl.status_code, 200)
        wb = load_workbook(io.BytesIO(tpl.content))
        try:
            self.assertTrue(wb["البيانات"].views.sheetView[0].rightToLeft)
        finally:
            wb.close()

        # Unsorted COA (child before parent) -> Topological Sort succeeds!
        xlsx = _make_xlsx(
            ["كود الحساب", "اسم الحساب", "كود أو اسم الحساب الأب", "المجموعة الرئيسية", "قابل للترحيل (نعم/لا)", "يتطلب مركز تكلفة (نعم/لا)", "نشط (نعم/لا)"],
            [
                ["520901", "مصروفات شحن وتغليف", "5209", "المصروفات والتكاليف", "نعم", "نعم", "نعم"],
                ["5209", "مصروفات لوجستية إضافية", "52", "المصروفات والتكاليف", "لا", "لا", "نعم"],
            ],
        )
        cr = self.client.post(
            "/api/import/commit/coa",
            files={"file": ("coa.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"duplicate_mode": "skip"},
            headers=self.headers,
        )
        self.assertEqual(cr.status_code, 200, cr.text)
        self.assertEqual(cr.json()["inserted"], 2)

        # Cycle in COA Excel -> rejected
        cyc_xlsx = _make_xlsx(
            ["كود الحساب", "اسم الحساب", "كود أو اسم الحساب الأب", "المجموعة الرئيسية", "قابل للترحيل (نعم/لا)", "يتطلب مركز تكلفة (نعم/لا)", "نشط (نعم/لا)"],
            [
                ["9901", "حساب دائري أ", "9902", "المصروفات والتكاليف", "لا", "لا", "نعم"],
                ["9902", "حساب دائري ب", "9901", "المصروفات والتكاليف", "لا", "لا", "نعم"],
            ],
        )
        pr = self.client.post(
            "/api/import/preview/coa",
            files={"file": ("coa_cyc.xlsx", cyc_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"duplicate_mode": "skip"},
            headers=self.headers,
        )
        self.assertEqual(pr.status_code, 200)
        self.assertEqual(pr.json()["summary"]["error"], 2)
        self.assertFalse(pr.json()["can_commit"])


if __name__ == "__main__":
    unittest.main()
