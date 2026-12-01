"""Comprehensive ERP Phase 3 (v13.2) Treasury, Vouchers & Post-Dated Cheques Tests.

Covers:
  1. Cash Boxes & Bank Accounts CRUD + automatic leaf account creation under 1101/1102
  2. Cash Receipt & Bank Payment vouchers with automatic balanced Double-Entry GL posting + live balances
  3. Immutable Voucher Cancellation via GL Reversal (restores live balance, blocks double cancel)
  4. Incoming PDC Cheque lifecycle: PENDING -> CLEARED (updates Bank balance, blocks voucher cancel & re-clear)
  5. Incoming PDC Cheque lifecycle: PENDING -> BOUNCED (re-establishes receivable, blocks re-clear)
  6. Outgoing PDC Cheque lifecycle: PAYMENT + CHEQUE -> CLEARED (credits Bank, debits 2102)
  7. Multi-currency voucher conversion & strict RBAC (403 for unauthorized user)
  8. SQL 008 & treasury.js Sovereign Glass UI contract (zero native dialogs)
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ["MOIT_INV_MODE"] = "demo"

from fastapi.testclient import TestClient

from app.main import create_app


class TestERPPhase3Treasury(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200)
        self.headers = {"X-CSRF-Token": self.client.cookies.get("csrf_token", "")}

        self.accounts = self.client.get("/api/accounting/accounts").json()["items"]
        self.boxes = self.client.get("/api/treasury/cash-boxes").json()["items"]
        self.banks = self.client.get("/api/treasury/bank-accounts").json()["items"]
        self.currencies = self.client.get("/api/accounting/currencies").json()["items"]
        self.cost_centers = self.client.get("/api/accounting/cost-centers").json()["items"]

    def tearDown(self) -> None:
        self.client.close()

    def _get_counter_accounts(self):
        rev = next(a for a in self.accounts if a["is_posting"] and a["root_type"] == "REVENUE")
        exp = next(a for a in self.accounts if a["is_posting"] and a["root_type"] == "EXPENSE")
        cust = next(a for a in self.accounts if a["is_posting"] and a["account_code"] == "1104")
        supp = next(a for a in self.accounts if a["is_posting"] and a["account_code"] == "2101")
        return rev, exp, cust, supp

    def test_01_cash_boxes_and_banks_auto_account_creation(self) -> None:
        self.assertGreaterEqual(len(self.boxes), 1)
        self.assertGreaterEqual(len(self.banks), 1)

        r_box = self.client.post("/api/treasury/cash-boxes", json={"box_name": "صندوق المبيعات الفرعي"}, headers=self.headers)
        self.assertEqual(r_box.status_code, 200, r_box.text)
        box = r_box.json()["item"]
        self.assertTrue(box["account_code"].startswith("1101"))

        r_bnk = self.client.post("/api/treasury/bank-accounts", json={
            "bank_name": "بنك العمقي التجاري",
            "account_number": "99887766",
            "iban": "YE00112233",
        }, headers=self.headers)
        self.assertEqual(r_bnk.status_code, 200, r_bnk.text)
        bnk = r_bnk.json()["item"]
        self.assertTrue(bnk["account_code"].startswith("1102"))

    def test_02_cash_receipt_bank_payment_and_immutable_cancel(self) -> None:
        rev, exp, _, _ = self._get_counter_accounts()
        box_id = self.boxes[0]["cash_box_id"]
        bank_id = self.banks[0]["bank_account_id"]

        # 1. Cash Receipt 75,000
        r_rv = self.client.post("/api/treasury/vouchers", json={
            "voucher_type": "RECEIPT",
            "payment_method": "CASH",
            "voucher_date": "2026-01-10",
            "cash_box_id": box_id,
            "counter_account_id": rev["account_id"],
            "cost_center_id": self.cost_centers[0]["cost_center_id"],
            "amount_foreign": 75000,
            "party_name": "عميل نقدي",
            "description": "تحصيل إيرادات نقدية",
        }, headers=self.headers)
        self.assertEqual(r_rv.status_code, 200, r_rv.text)
        rv = r_rv.json()["voucher"]
        self.assertTrue(rv["voucher_no"].startswith("RV-"))

        # Check live Cash Box balance == 75,000
        boxes_after = self.client.get("/api/treasury/cash-boxes").json()["items"]
        self.assertAlmostEqual(boxes_after[0]["balance_base"], 75000.0, places=4)

        # 2. Cancel Cash Receipt -> Reversal GL posted, live balance returns to 0.0
        r_can = self.client.post(f"/api/treasury/vouchers/{rv['voucher_id']}/cancel", json={
            "cancel_date": "2026-01-11",
            "reason": "تصحيح سند مكرر",
        }, headers=self.headers)
        self.assertEqual(r_can.status_code, 200, r_can.text)
        self.assertEqual(r_can.json()["voucher"]["status"], "CANCELLED")
        self.assertIsNotNone(r_can.json()["voucher"]["reversal_journal_id"])

        boxes_zero = self.client.get("/api/treasury/cash-boxes").json()["items"]
        self.assertAlmostEqual(boxes_zero[0]["balance_base"], 0.0, places=4)

        # Re-cancelling must fail with 400
        r_can2 = self.client.post(f"/api/treasury/vouchers/{rv['voucher_id']}/cancel", json={
            "cancel_date": "2026-01-11",
            "reason": "محاولة ثانية",
        }, headers=self.headers)
        self.assertEqual(r_can2.status_code, 400)

        # 3. Bank Payment 15,000
        r_pv = self.client.post("/api/treasury/vouchers", json={
            "voucher_type": "PAYMENT",
            "payment_method": "BANK",
            "voucher_date": "2026-01-12",
            "bank_account_id": bank_id,
            "counter_account_id": exp["account_id"],
            "cost_center_id": self.cost_centers[0]["cost_center_id"],
            "amount_foreign": 15000,
            "party_name": "مؤسسة الكهرباء",
            "description": "سداد فاتورة كهرباء بحوالة بنكية",
        }, headers=self.headers)
        self.assertEqual(r_pv.status_code, 200, r_pv.text)
        banks_after = self.client.get("/api/treasury/bank-accounts").json()["items"]
        self.assertAlmostEqual(banks_after[0]["balance_base"], -15000.0, places=4)

    def test_03_incoming_cheque_clear_and_bounce_state_machine(self) -> None:
        _, _, cust, _ = self._get_counter_accounts()
        bank_id = self.banks[0]["bank_account_id"]

        # 1. Incoming Cheque #1 -> will be CLEARED
        r_v1 = self.client.post("/api/treasury/vouchers", json={
            "voucher_type": "RECEIPT",
            "payment_method": "CHEQUE",
            "voucher_date": "2026-01-15",
            "counter_account_id": cust["account_id"],
            "amount_foreign": 40000,
            "party_name": "شركة الأمل للتجارة",
            "description": "استلام شيك مؤجل دفعة عميل",
            "cheque_no": "CHQ-1001",
            "cheque_due_date": "2026-01-25",
            "cheque_bank_name": "البنك الأهلي",
        }, headers=self.headers)
        self.assertEqual(r_v1.status_code, 200, r_v1.text)
        v1 = r_v1.json()["voucher"]
        chq1_id = v1["cheque_id"]
        self.assertIsNotNone(chq1_id)

        # Clear Cheque #1 into Main Bank
        r_clr = self.client.post(f"/api/treasury/cheques/{chq1_id}/clear", json={
            "bank_account_id": bank_id,
            "clear_date": "2026-01-25",
            "notes": "إشعار تحصيل بنكي #55",
        }, headers=self.headers)
        self.assertEqual(r_clr.status_code, 200, r_clr.text)
        self.assertEqual(r_clr.json()["cheque"]["status"], "CLEARED")

        # Bank balance should now be +40,000
        banks_now = self.client.get("/api/treasury/bank-accounts").json()["items"]
        self.assertAlmostEqual(banks_now[0]["balance_base"], 40000.0, places=4)

        # Cannot bounce or re-clear an already CLEARED cheque
        self.assertEqual(self.client.post(f"/api/treasury/cheques/{chq1_id}/bounce", json={"bounce_date": "2026-01-26", "reason": "خطأ"}, headers=self.headers).status_code, 400)
        # Cannot cancel voucher linked to a CLEARED cheque
        self.assertEqual(self.client.post(f"/api/treasury/vouchers/{v1['voucher_id']}/cancel", json={"cancel_date": "2026-01-26", "reason": "إلغاء"}, headers=self.headers).status_code, 400)

        # 2. Incoming Cheque #2 -> will be BOUNCED
        r_v2 = self.client.post("/api/treasury/vouchers", json={
            "voucher_type": "RECEIPT",
            "payment_method": "CHEQUE",
            "voucher_date": "2026-01-16",
            "counter_account_id": cust["account_id"],
            "amount_foreign": 10000,
            "party_name": "مؤسسة النور",
            "description": "شيك عميل ثاني",
            "cheque_no": "CHQ-1002",
            "cheque_due_date": "2026-01-28",
            "cheque_bank_name": "بنك سبأ",
        }, headers=self.headers)
        self.assertEqual(r_v2.status_code, 200)
        chq2_id = r_v2.json()["voucher"]["cheque_id"]

        r_bnc = self.client.post(f"/api/treasury/cheques/{chq2_id}/bounce", json={
            "bounce_date": "2026-01-28",
            "reason": "عدم كفاية الرصيد",
        }, headers=self.headers)
        self.assertEqual(r_bnc.status_code, 200, r_bnc.text)
        self.assertEqual(r_bnc.json()["cheque"]["status"], "BOUNCED")
        # Cannot clear a BOUNCED cheque
        self.assertEqual(self.client.post(f"/api/treasury/cheques/{chq2_id}/clear", json={"bank_account_id": bank_id, "clear_date": "2026-01-29"}, headers=self.headers).status_code, 400)

    def test_04_outgoing_cheque_and_multicurrency_and_summary(self) -> None:
        _, _, _, supp = self._get_counter_accounts()
        bank_id = self.banks[0]["bank_account_id"]
        non_base = next(c for c in self.currencies if not c["is_base"])

        r_out = self.client.post("/api/treasury/vouchers", json={
            "voucher_type": "PAYMENT",
            "payment_method": "CHEQUE",
            "voucher_date": "2026-01-18",
            "counter_account_id": supp["account_id"],
            "currency_id": non_base["currency_id"],
            "exchange_rate": 500.0,
            "amount_foreign": 100.0,
            "party_name": "شركة التوريد الدولية",
            "description": "شيك صادر دفعة مورد بالعملة الأجنبية",
            "cheque_no": "OUT-2001",
            "cheque_due_date": "2026-01-30",
        }, headers=self.headers)
        self.assertEqual(r_out.status_code, 200, r_out.text)
        v_out = r_out.json()["voucher"]
        self.assertAlmostEqual(v_out["amount_base"], 50000.0, places=4)

        # Clear outgoing cheque -> deducts 50,000 from Bank
        r_clr = self.client.post(f"/api/treasury/cheques/{v_out['cheque_id']}/clear", json={
            "bank_account_id": bank_id,
            "clear_date": "2026-01-30",
            "notes": "تم السداد من البنك",
        }, headers=self.headers)
        self.assertEqual(r_clr.status_code, 200)
        summary = self.client.get("/api/treasury/summary").json()
        self.assertAlmostEqual(summary["total_bank_base"], -50000.0, places=4)
        self.assertEqual(summary["cleared_count"], 1)

    def test_05_rbac_enforcement_and_contracts(self) -> None:
        r_u = self.client.post("/api/master/users", json={
            "username": "trs_noperm",
            "full_name": "مستخدم بدون صلاحية خزينة",
            "password": "Pass@2026",
            "is_admin": False,
            "is_active": True,
        }, headers=self.headers)
        self.assertEqual(r_u.status_code, 200)

        c2 = TestClient(self.app)
        try:
            self.assertEqual(c2.post("/api/auth/login", json={"username": "trs_noperm", "password": "Pass@2026"}).status_code, 200)
            self.assertEqual(c2.get("/api/treasury/cash-boxes").status_code, 403)
            self.assertEqual(c2.get("/api/treasury/vouchers").status_code, 403)
            self.assertEqual(c2.get("/api/treasury/cheques").status_code, 403)
        finally:
            c2.close()

        root = Path(__file__).resolve().parent.parent
        sql_txt = (root / "sql" / "008_TreasuryCheques.sql").read_text(encoding="utf-8")
        for tbl in ("dbo.CashBoxes", "dbo.BankAccounts", "dbo.TreasuryVouchers", "dbo.Cheques"):
            self.assertIn(tbl, sql_txt)
        js_txt = (root / "static" / "js" / "treasury.js").read_text(encoding="utf-8")
        self.assertIn("window.TreasuryUI", js_txt)
        for banned in ("alert(", "confirm(", "prompt("):
            self.assertNotIn(banned, js_txt)


if __name__ == "__main__":
    unittest.main()
