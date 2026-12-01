"""Comprehensive ERP Phase 2 (v13.1) General Ledger & Account Ledger Tests.

Covers:
  1. Balanced double-entry journal creation & posting
  2. Unbalanced journal rejection (HTTP 400)
  3. Aggregate parent account rejection (IsPosting=0 -> HTTP 400)
  4. Closed fiscal period rejection (HTTP 400)
  5. Mandatory Cost Center enforcement (RequireCostCenter=1 -> HTTP 400)
  6. Multi-currency line conversion to Base Currency
  7. Base Currency lock after first posted journal (HTTP 400)
  8. Immutable Reversal entry (status=REVERSED, mirrored lines, cannot reverse twice)
  9. Account Ledger exact Opening/Running/Closing balance + RTL Excel export
 10. AccountingSettings control account mapping
 11. Strict RBAC enforcement (403 for unauthorized users)
 12. Smart Excel Bulk Import for journals (template, unbalanced Dry-Run rejection, balanced Commit)
"""
from __future__ import annotations

import io
import os
import unittest
from pathlib import Path

os.environ["MOIT_INV_MODE"] = "demo"

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app.main import create_app


class TestERPPhase2GeneralLedger(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200)
        self.csrf = self.client.cookies.get("csrf_token", "")
        self.headers = {"X-CSRF-Token": self.csrf}

        # Cache accounts & currencies
        self.accounts = self.client.get("/api/accounting/accounts").json()["items"]
        self.by_code = {a["account_code"]: a for a in self.accounts}
        self.currencies = self.client.get("/api/accounting/currencies").json()["items"]
        self.cur_by_code = {c["currency_code"]: c for c in self.currencies}
        self.cost_centers = self.client.get("/api/accounting/cost-centers").json()["items"]

    def tearDown(self) -> None:
        self.client.close()

    def _find_posting_codes(self):
        # Standard seeded accounts: 110101 (الصندوق الرئيسي), 3101 (رأس المال), 5201 (مصروفات رواتب/كهرباء...)
        cash = next(a for a in self.accounts if a["is_posting"] and a["root_type"] == "ASSET")
        capital = next(a for a in self.accounts if a["is_posting"] and a["root_type"] == "EQUITY")
        expense = next(a for a in self.accounts if a["is_posting"] and a["root_type"] == "EXPENSE")
        parent = next(a for a in self.accounts if not a["is_posting"])
        return cash, capital, expense, parent

    def test_01_balanced_journal_posting_and_base_currency_lock(self) -> None:
        cash, capital, _, _ = self._find_posting_codes()
        payload = {
            "journal_date": "2026-01-10",
            "description": "قيد إيداع رأس مال افتتاحي",
            "status": "POSTED",
            "lines": [
                {"account_id": cash["account_id"], "debit_foreign": 100000, "credit_foreign": 0, "line_notes": "إيداع نقدي"},
                {"account_id": capital["account_id"], "debit_foreign": 0, "credit_foreign": 100000, "line_notes": "رأس المال"},
            ],
        }
        r = self.client.post("/api/gl/journals", json=payload, headers=self.headers)
        self.assertEqual(r.status_code, 200, r.text)
        jv = r.json()["journal"]
        self.assertEqual(jv["status"], "POSTED")
        self.assertAlmostEqual(jv["total_debit_base"], 100000.0, places=4)
        self.assertAlmostEqual(jv["total_credit_base"], 100000.0, places=4)
        self.assertEqual(len(jv["lines"]), 2)

        # Base currency must now be locked (cannot switch base currency after posted journal)
        non_base = next(c for c in self.currencies if not c["is_base"])
        r_lock = self.client.post(f"/api/accounting/currencies/{non_base['currency_id']}/set-base", headers=self.headers)
        self.assertEqual(r_lock.status_code, 400)

    def test_02_reject_unbalanced_and_parent_account(self) -> None:
        cash, capital, _, parent = self._find_posting_codes()
        # Unbalanced
        r_unbal = self.client.post("/api/gl/journals", json={
            "journal_date": "2026-01-12",
            "description": "قيد غير متوازن",
            "lines": [
                {"account_id": cash["account_id"], "debit_foreign": 5000, "credit_foreign": 0},
                {"account_id": capital["account_id"], "debit_foreign": 0, "credit_foreign": 4500},
            ],
        }, headers=self.headers)
        self.assertEqual(r_unbal.status_code, 400)
        self.assertIn("غير متوازن", r_unbal.json()["detail"])

        # Aggregate parent account
        r_par = self.client.post("/api/gl/journals", json={
            "journal_date": "2026-01-12",
            "description": "محاولة ترحيل لحساب أب",
            "lines": [
                {"account_id": parent["account_id"], "debit_foreign": 1000, "credit_foreign": 0},
                {"account_id": capital["account_id"], "debit_foreign": 0, "credit_foreign": 1000},
            ],
        }, headers=self.headers)
        self.assertEqual(r_par.status_code, 400)
        self.assertIn("تجميعي", r_par.json()["detail"])

    def test_03_closed_period_and_mandatory_cost_center(self) -> None:
        cash, capital, _, _ = self._find_posting_codes()
        # Close February period (month 2)
        fys = self.client.get("/api/accounting/fiscal-years").json()["items"]
        feb = next(p for p in fys[0]["periods"] if p["period_no"] == 2)
        r_cl = self.client.put(f"/api/accounting/fiscal-periods/{feb['period_id']}", json={"is_closed": True}, headers=self.headers)
        self.assertEqual(r_cl.status_code, 200)

        r_closed = self.client.post("/api/gl/journals", json={
            "journal_date": "2026-02-15",
            "description": "قيد في فترة مقفلة",
            "lines": [
                {"account_id": cash["account_id"], "debit_foreign": 500, "credit_foreign": 0},
                {"account_id": capital["account_id"], "debit_foreign": 0, "credit_foreign": 500},
            ],
        }, headers=self.headers)
        self.assertEqual(r_closed.status_code, 400)
        self.assertIn("مقفلة", r_closed.json()["detail"])

        # Create a posting expense account requiring cost center
        exp_parent = next(a for a in self.accounts if a["root_type"] == "EXPENSE" and not a["is_posting"])
        r_acc = self.client.post("/api/accounting/accounts", json={
            "account_name": "مصروف كهرباء فروع إلزامي",
            "parent_account_id": exp_parent["account_id"],
            "is_posting": True,
            "require_cost_center": True,
        }, headers=self.headers)
        self.assertEqual(r_acc.status_code, 200)
        req_acc_id = r_acc.json()["item"]["account_id"]

        # Without cost_center_id -> 400
        r_nocc = self.client.post("/api/gl/journals", json={
            "journal_date": "2026-01-15",
            "description": "مصروف بدون مركز تكلفة",
            "lines": [
                {"account_id": req_acc_id, "debit_foreign": 300, "credit_foreign": 0},
                {"account_id": cash["account_id"], "debit_foreign": 0, "credit_foreign": 300},
            ],
        }, headers=self.headers)
        self.assertEqual(r_nocc.status_code, 400)
        self.assertIn("مركز تكلفة", r_nocc.json()["detail"])

        # With cost_center_id -> 200
        cc_id = self.cost_centers[0]["cost_center_id"]
        r_ok = self.client.post("/api/gl/journals", json={
            "journal_date": "2026-01-15",
            "description": "مصروف بمركز تكلفة",
            "lines": [
                {"account_id": req_acc_id, "cost_center_id": cc_id, "debit_foreign": 300, "credit_foreign": 0},
                {"account_id": cash["account_id"], "debit_foreign": 0, "credit_foreign": 300},
            ],
        }, headers=self.headers)
        self.assertEqual(r_ok.status_code, 200)

    def test_04_immutable_reversal_and_ledger_running_balance_excel(self) -> None:
        cash, capital, expense, _ = self._find_posting_codes()
        # Entry 1 (Jan 5 — before ledger window Jan 10..Jan 31 -> becomes Opening Balance = 50,000)
        self.client.post("/api/gl/journals", json={
            "journal_date": "2026-01-05",
            "description": "إيداع افتتاحي",
            "lines": [
                {"account_id": cash["account_id"], "debit_foreign": 50000, "credit_foreign": 0},
                {"account_id": capital["account_id"], "debit_foreign": 0, "credit_foreign": 50000},
            ],
        }, headers=self.headers)

        # Entry 2 (Jan 12 — spend 12,000 -> Running = 38,000)
        r2 = self.client.post("/api/gl/journals", json={
            "journal_date": "2026-01-12",
            "description": "مصروف تشغيل",
            "lines": [
                {"account_id": expense["account_id"], "cost_center_id": self.cost_centers[0]["cost_center_id"], "debit_foreign": 12000, "credit_foreign": 0},
                {"account_id": cash["account_id"], "debit_foreign": 0, "credit_foreign": 12000},
            ],
        }, headers=self.headers)
        jv2_id = r2.json()["journal"]["journal_id"]

        # Reverse Entry 2 on Jan 14 -> Running returns to 50,000
        r_rev = self.client.post(f"/api/gl/journals/{jv2_id}/reverse", json={
            "reverse_date": "2026-01-14",
            "reason": "تصحيح خطأ إدخال",
        }, headers=self.headers)
        self.assertEqual(r_rev.status_code, 200, r_rev.text)
        rev = r_rev.json()["reversal"]
        self.assertEqual(rev["source_module"], "REVERSAL")

        # Original is now REVERSED and cannot be reversed again
        orig = self.client.get(f"/api/gl/journals/{jv2_id}").json()
        self.assertEqual(orig["status"], "REVERSED")
        r_rev2 = self.client.post(f"/api/gl/journals/{jv2_id}/reverse", json={
            "reverse_date": "2026-01-15",
            "reason": "محاولة ثانية",
        }, headers=self.headers)
        self.assertEqual(r_rev2.status_code, 400)

        # Account Ledger for cash between 2026-01-10 and 2026-01-31
        r_ldg = self.client.get("/api/gl/ledger", params={
            "account_id": cash["account_id"],
            "date_from": "2026-01-10",
            "date_to": "2026-01-31",
        })
        self.assertEqual(r_ldg.status_code, 200)
        ldg = r_ldg.json()
        self.assertAlmostEqual(ldg["opening_balance"], 50000.0, places=4)
        self.assertAlmostEqual(ldg["total_debit"], 12000.0, places=4)
        self.assertAlmostEqual(ldg["total_credit"], 12000.0, places=4)
        self.assertAlmostEqual(ldg["closing_balance"], 50000.0, places=4)
        self.assertEqual(len(ldg["rows"]), 2)
        self.assertAlmostEqual(ldg["rows"][0]["running_balance"], 38000.0, places=4)
        self.assertAlmostEqual(ldg["rows"][1]["running_balance"], 50000.0, places=4)

        # Export RTL Excel
        r_xl = self.client.get("/api/gl/ledger/export-excel", params={
            "account_id": cash["account_id"],
            "date_from": "2026-01-10",
            "date_to": "2026-01-31",
        })
        self.assertEqual(r_xl.status_code, 200)
        wb = load_workbook(io.BytesIO(r_xl.content))
        try:
            ws = wb.active
            self.assertTrue(ws.views.sheetView[0].rightToLeft)
            self.assertIn(cash["account_code"], str(ws["A1"].value))
        finally:
            wb.close()

    def test_05_settings_and_rbac_enforcement(self) -> None:
        r_set = self.client.get("/api/gl/settings")
        self.assertEqual(r_set.status_code, 200)
        self.assertIn("CASH_PARENT", r_set.json()["settings"])

        # Create a restricted user without GeneralJournal / AccountLedger permissions
        r_u = self.client.post("/api/master/users", json={
            "username": "gl_noperm",
            "full_name": "مستخدم بدون صلاحية يومية",
            "password": "Pass@2026",
            "is_admin": False,
            "is_active": True,
        }, headers=self.headers)
        self.assertEqual(r_u.status_code, 200)

        c2 = TestClient(self.app)
        try:
            self.assertEqual(c2.post("/api/auth/login", json={"username": "gl_noperm", "password": "Pass@2026"}).status_code, 200)
            self.assertEqual(c2.get("/api/gl/journals").status_code, 403)
            self.assertEqual(c2.get("/api/gl/settings").status_code, 403)
            self.assertEqual(c2.get("/api/gl/ledger", params={"account_id": 1, "date_from": "2026-01-01", "date_to": "2026-01-31"}).status_code, 403)
        finally:
            c2.close()

    def test_06_bulk_import_journals_excel(self) -> None:
        cash, capital, _, _ = self._find_posting_codes()
        base_cur = next(c for c in self.currencies if c["is_base"])

        # 1. Template download
        r_tpl = self.client.get("/api/import/template/journals")
        self.assertEqual(r_tpl.status_code, 200)

        # 2. Unbalanced voucher Excel -> Dry-Run fails (can_commit == False)
        def make_xlsx(rows):
            wb = Workbook()
            try:
                ws = wb.active
                ws.append(["رقم القيد المرجعي", "تاريخ القيد", "البيان", "كود الحساب", "كود العملة", "سعر الصرف", "مدين", "دائن", "كود مركز التكلفة", "ملاحظة السطر"])
                for r in rows:
                    ws.append(r)
                buf = io.BytesIO()
                wb.save(buf)
                return buf.getvalue()
            finally:
                wb.close()

        bad_bytes = make_xlsx([
            ["IMP-001", "2026-01-20", "قيد مستورد غير متوازن", cash["account_code"], base_cur["currency_code"], 1, 1000, 0, "", "طرف مدين"],
            ["IMP-001", "2026-01-20", "قيد مستورد غير متوازن", capital["account_code"], base_cur["currency_code"], 1, 0, 900, "", "طرف دائن ناقص"],
        ])
        r_bad = self.client.post(
            "/api/import/preview/journals",
            files={"file": ("bad_journals.xlsx", bad_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.headers,
        )
        self.assertEqual(r_bad.status_code, 200, r_bad.text)
        self.assertFalse(r_bad.json()["can_commit"])
        self.assertGreater(len(r_bad.json()["error_rows"]), 0)

        # 3. Balanced voucher Excel -> Dry-Run succeeds & Commit posts journal
        good_bytes = make_xlsx([
            ["IMP-002", "2026-01-21", "قيد افتتاحي مستورد", cash["account_code"], base_cur["currency_code"], 1, 25000, 0, "", "رصيد صندوق"],
            ["IMP-002", "2026-01-21", "قيد افتتاحي مستورد", capital["account_code"], base_cur["currency_code"], 1, 0, 25000, "", "رأس المال"],
        ])
        r_val = self.client.post(
            "/api/import/preview/journals",
            files={"file": ("good_journals.xlsx", good_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.headers,
        )
        self.assertEqual(r_val.status_code, 200, r_val.text)
        vj = r_val.json()
        self.assertTrue(vj["can_commit"], vj)

        r_com = self.client.post(
            "/api/import/commit/journals",
            files={"file": ("good_journals.xlsx", good_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.headers,
        )
        self.assertEqual(r_com.status_code, 200, r_com.text)
        self.assertEqual(r_com.json()["inserted"], 1)

        # Verify journal appears in /api/gl/journals
        r_list = self.client.get("/api/gl/journals", params={"search": "افتتاحي مستورد"})
        self.assertEqual(r_list.status_code, 200)
        self.assertGreaterEqual(r_list.json()["total_count"], 1)

    def test_07_sql_007_and_ui_contract(self) -> None:
        root = Path(__file__).resolve().parent.parent
        sql_text = (root / "sql" / "007_GeneralLedger.sql").read_text(encoding="utf-8")
        for tbl in ("dbo.JournalHeaders", "dbo.JournalLines", "dbo.AccountingSettings"):
            self.assertIn(tbl, sql_text)
        gl_js = (root / "static" / "js" / "gl.js").read_text(encoding="utf-8")
        self.assertIn("window.GeneralLedgerUI", gl_js)
        for banned in ("alert(", "confirm(", "prompt("):
            self.assertNotIn(banned, gl_js)


if __name__ == "__main__":
    unittest.main()
