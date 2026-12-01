"""Strict Regression & Acceptance Tests for v19.0.1-rc (All 5 Independent Review Fixes)."""
from __future__ import annotations

import datetime as dt
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings
from app.main import create_app


BASE_DIR = Path(__file__).resolve().parent.parent


class TestV1901Remediation(unittest.TestCase):
    def _new_app(self):
        return create_app(AppSettings(mode="demo"))

    def _login(self, client: TestClient, username: str = "admin", password: str = "Admin@2026") -> None:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(r.status_code, 200, r.text)

    def _create_checker(self, admin: TestClient, username: str = "checker_v1901") -> None:
        r_u = admin.post(
            "/api/master/users",
            json={"username": username, "full_name": "المدير المعتمد", "password": "Checker@2026", "is_active": True},
        )
        self.assertEqual(r_u.status_code, 200, r_u.text)
        uid = (r_u.json().get("item") or r_u.json())["user_id"]
        mat = admin.get(f"/api/master/users/{uid}/permissions").json()["items"]
        for row in mat:
            if row["screen_name"] in ("Dashboard", "ApprovalsCenter", "TreasuryVouchers", "GeneralJournal"):
                row["can_view"] = True
                row["can_edit"] = True
        r_p = admin.put(f"/api/master/users/{uid}/permissions", json={"permissions": mat})
        self.assertEqual(r_p.status_code, 200, r_p.text)

    def _base_ctx(self, c: TestClient):
        today = dt.date.today()
        d1 = (today - dt.timedelta(days=5)).strftime("%Y-%m-%d")
        d2 = (today - dt.timedelta(days=4)).strftime("%Y-%m-%d")
        d3 = (today - dt.timedelta(days=3)).strftime("%Y-%m-%d")
        d4 = (today - dt.timedelta(days=2)).strftime("%Y-%m-%d")
        d5 = (today - dt.timedelta(days=1)).strftime("%Y-%m-%d")
        stores = [s for s in c.get("/api/master/stores").json()["items"] if s.get("is_leaf")]
        item = c.get("/api/master/items").json()["items"][0]
        sup = c.get("/api/purchasing/suppliers").json()["items"][0]
        cus = c.get("/api/sales/customers").json()["items"][0]
        cb = c.get("/api/treasury/cash-boxes").json()["items"][0]
        br = c.get("/api/accounting/branches").json()["items"][0]
        cur = [x for x in c.get("/api/accounting/currencies").json()["items"] if x["is_base"]][0]
        return {
            "d1": d1, "d2": d2, "d3": d3, "d4": d4, "d5": d5,
            "store_id": stores[0]["store_id"], "item_id": item["item_id"], "unit_id": item["unit_id"],
            "supplier": sup, "customer": cus, "cash_box": cb,
            "branch_id": br["branch_id"], "currency_id": cur["currency_id"],
        }

    # ==========================================================================
    # FIX 1: Treasury Vouchers (RECEIPT & PAYMENT) Maker-Checker
    # ==========================================================================
    def test_fix1_treasury_maker_checker_boundaries_and_concurrency(self) -> None:
        app = self._new_app()
        maker = TestClient(app)
        self._login(maker)
        self._create_checker(maker, "checker_t1")
        ctx = self._base_ctx(maker)

        rev = maker.get("/api/policies/effective").json()["revision"]
        maker.put("/api/policies", json={"expected_revision": rev, "values": {"mod_maker_checker": True, "maker_checker_threshold": "1000.0000"}})

        def make_v(vtype: str, amt: float):
            return maker.post("/api/treasury/vouchers", json={
                "voucher_type": vtype, "voucher_date": ctx["d5"], "branch_id": ctx["branch_id"],
                "payment_method": "CASH", "cash_box_id": ctx["cash_box"]["cash_box_id"],
                "counter_account_id": ctx["customer"]["account_id"] if vtype == "RECEIPT" else ctx["supplier"]["account_id"],
                "currency_id": ctx["currency_id"], "exchange_rate": 1.0, "amount_foreign": amt,
                "description": f"اختبار {vtype} بمبلغ {amt}",
            })

        # 999.9999 -> direct POSTED for both RECEIPT and PAYMENT
        for vt in ("RECEIPT", "PAYMENT"):
            r_low = make_v(vt, 999.9999)
            self.assertEqual(r_low.status_code, 200, r_low.text)
            self.assertFalse(r_low.json().get("pending_approval", False))
            self.assertEqual(r_low.json()["voucher"]["status"], "POSTED")

        # 1000.0000, 1000.0001, and 1100.0000 -> PENDING_APPROVAL with ZERO GL impact!
        jv_before = len(app.state.returns_svc.store.journal_headers)
        r_1100 = make_v("RECEIPT", 1100.0)
        self.assertEqual(r_1100.status_code, 200, r_1100.text)
        self.assertTrue(r_1100.json().get("pending_approval"))
        self.assertEqual(r_1100.json()["voucher"]["status"], "PENDING_APPROVAL")
        self.assertIsNone(r_1100.json()["voucher"]["journal_id"])

        r_1000 = make_v("PAYMENT", 1000.0)
        self.assertTrue(r_1000.json().get("pending_approval"))
        r_1000_1 = make_v("RECEIPT", 1000.0001)
        self.assertTrue(r_1000_1.json().get("pending_approval"))

        # Zero GL journals created while pending!
        self.assertEqual(len(app.state.returns_svc.store.journal_headers), jv_before)

        req_id = r_1100.json()["approval_request"]["request_id"]
        # Self-approval by Maker MUST fail (403)
        self.assertEqual(maker.post(f"/api/approvals/{req_id}/approve", json={"decision_note": "ذاتي"}).status_code, 403)

        # Unauthorized user MUST fail (403)
        clerk = TestClient(app)
        self._login(clerk, "store_clerk", "Clerk@2026")
        self.assertEqual(clerk.post(f"/api/approvals/{req_id}/approve", json={"decision_note": "غير مخول"}).status_code, 403)

        # Valid Checker approves -> posts 1 voucher & 1 GL journal!
        checker = TestClient(app)
        self._login(checker, "checker_t1", "Checker@2026")
        r_ok = checker.post(f"/api/approvals/{req_id}/approve", json={"decision_note": "معتمد"})
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        self.assertEqual(r_ok.json()["executed"]["status"], "POSTED")
        self.assertEqual(len(app.state.returns_svc.store.journal_headers), jv_before + 1)

        # Second approval attempt on same request MUST fail (400)
        self.assertEqual(checker.post(f"/api/approvals/{req_id}/approve", json={"decision_note": "مكرر"}).status_code, 400)

        # Threshold = 0 -> even 1.00 requires approval
        rev2 = maker.get("/api/policies/effective").json()["revision"]
        maker.put("/api/policies", json={"expected_revision": rev2, "values": {"maker_checker_threshold": "0.0000"}})
        r_tiny = make_v("PAYMENT", 1.0)
        self.assertTrue(r_tiny.json().get("pending_approval"))

        # Disabling mod_maker_checker later MUST NOT auto-post pending vouchers!
        rev3 = maker.get("/api/policies/effective").json()["revision"]
        maker.put("/api/policies", json={"expected_revision": rev3, "values": {"mod_maker_checker": False}})
        v_still_pending = next(v for v in app.state.returns_svc.store.treasury_vouchers if v["voucher_id"] == r_tiny.json()["voucher"]["voucher_id"])
        self.assertEqual(v_still_pending["status"], "PENDING_APPROVAL")

    # ==========================================================================
    # FIX 2: Sales/Purchase Return Reconciliation with AR/AP Aging (5-Day Test)
    # ==========================================================================
    def test_fix2_sales_and_purchase_return_ar_ap_aging_5day_lifecycle_and_overcollection_block(self) -> None:
        app = self._new_app()
        c = TestClient(app)
        self._login(c)
        ctx = self._base_ctx(c)

        rev = c.get("/api/policies/effective").json()["revision"]
        c.put("/api/policies", json={"expected_revision": rev, "values": {"mod_vat": True, "vat_mode": "EXCLUSIVE", "default_vat_rate": "15.0000", "mod_returns": True}})

        # Stock up via purchase on d1 (10 @ 100 + 15% = 1,150)
        pinv = c.post("/api/purchasing/invoices", json={
            "invoice_date": ctx["d1"], "due_date": ctx["d1"], "supplier_id": ctx["supplier"]["supplier_id"],
            "branch_id": ctx["branch_id"], "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
            "exchange_rate": 1.0, "payment_type": "CREDIT",
            "lines": [{"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 10, "unit_price_foreign": 100}],
        }).json()["invoice"]

        # Day 1: Credit Sales Invoice = 6 @ 400 + 15% VAT = 2,760
        sinv = c.post("/api/sales/invoices", json={
            "invoice_date": ctx["d1"], "due_date": ctx["d1"], "customer_id": ctx["customer"]["customer_id"],
            "branch_id": ctx["branch_id"], "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
            "exchange_rate": 1.0, "payment_type": "CREDIT",
            "lines": [{"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 6, "unit_price_foreign": 400}],
        }).json()["invoice"]
        self.assertAlmostEqual(sinv["net_total_base"], 2760.0, places=4)

        def ar_total(as_of: str) -> float:
            r = c.get(f"/api/fin-reports/aging?party_type=CUSTOMERS&as_of_date={as_of}")
            self.assertEqual(r.status_code, 200, r.text)
            row = next((x for x in r.json().get("rows", r.json().get("items", [])) if x["party_id"] == ctx["customer"]["customer_id"]), None)
            return float(row["total"]) if row else 0.0

        self.assertAlmostEqual(ar_total(ctx["d1"]), 2760.0, places=4)

        # Day 2: Sales Return Credit Note = 2 @ 400 + 15% VAT = 920 -> Balance MUST be 1,840!
        sret = c.post("/api/returns/sales", json={
            "original_invoice_id": sinv["invoice_id"], "return_date": ctx["d2"], "refund_type": "CREDIT_NOTE",
            "lines": [{"original_line_id": sinv["lines"][0]["line_id"], "quantity": 2}],
        }).json()["item"]
        self.assertAlmostEqual(sret["net_total_base"], 920.0, places=4)
        self.assertAlmostEqual(ar_total(ctx["d2"]), 1840.0, places=4)

        # Over-collection guard: collecting 1,841 (> 1,840 remaining) MUST be rejected (400)!
        r_over = c.post("/api/treasury/vouchers", json={
            "voucher_type": "RECEIPT", "voucher_date": ctx["d3"], "branch_id": ctx["branch_id"],
            "payment_method": "CASH", "cash_box_id": ctx["cash_box"]["cash_box_id"],
            "counter_account_id": ctx["customer"]["account_id"], "currency_id": ctx["currency_id"],
            "exchange_rate": 1.0, "amount_foreign": 1841.0, "description": "تحصيل زائد مرفوض",
            "allocations": [{"invoice_type": "SALES", "invoice_id": sinv["invoice_id"], "allocated_foreign": 1841.0}],
        })
        self.assertEqual(r_over.status_code, 400)

        # Day 3: Collect 400 allocated -> Balance MUST be 1,440!
        rv = c.post("/api/treasury/vouchers", json={
            "voucher_type": "RECEIPT", "voucher_date": ctx["d3"], "branch_id": ctx["branch_id"],
            "payment_method": "CASH", "cash_box_id": ctx["cash_box"]["cash_box_id"],
            "counter_account_id": ctx["customer"]["account_id"], "currency_id": ctx["currency_id"],
            "exchange_rate": 1.0, "amount_foreign": 400.0, "description": "تحصيل 400",
            "allocations": [{"invoice_type": "SALES", "invoice_id": sinv["invoice_id"], "allocated_foreign": 400.0}],
        }).json()["voucher"]
        self.assertAlmostEqual(ar_total(ctx["d3"]), 1440.0, places=4)

        # Day 4: Reverse receipt 400 -> Balance MUST return to 1,840!
        r_cv = c.post(f"/api/treasury/vouchers/{rv['voucher_id']}/cancel", json={"cancel_date": ctx["d4"], "reason": "عكس تحصيل"})
        self.assertEqual(r_cv.status_code, 200, r_cv.text)
        self.assertAlmostEqual(ar_total(ctx["d4"]), 1840.0, places=4)

        # Day 5: Reverse Credit Note 920 -> Balance MUST return to 2,760!
        r_rev_sr = c.post(f"/api/returns/sales/{sret['return_id']}/reverse", json={"reversal_date": ctx["d5"], "reason": "عكس إشعار مرتجع"})
        self.assertEqual(r_rev_sr.status_code, 200, r_rev_sr.text)
        self.assertAlmostEqual(ar_total(ctx["d5"]), 2760.0, places=4)

        # Historical as-of checks across all 5 days!
        self.assertAlmostEqual(ar_total(ctx["d2"]), 1840.0, places=4)
        self.assertAlmostEqual(ar_total(ctx["d3"]), 1440.0, places=4)
        self.assertAlmostEqual(ar_total(ctx["d4"]), 1840.0, places=4)

        # Symmetric AP check: Purchase Return Debit Note (2 @ 100 + 15% = 230) reduces AP Aging from 1,150 to 920!
        c.post("/api/returns/purchases", json={
            "original_invoice_id": pinv["invoice_id"], "return_date": ctx["d5"], "refund_type": "DEBIT_NOTE",
            "lines": [{"original_line_id": pinv["lines"][0]["line_id"], "quantity": 2}],
        })
        ap_r = c.get(f"/api/fin-reports/aging?party_type=SUPPLIERS&as_of_date={ctx['d5']}").json()
        ap_row = next(x for x in ap_r.get("rows", ap_r.get("items", [])) if x["party_id"] == ctx["supplier"]["supplier_id"])
        self.assertAlmostEqual(float(ap_row["total"]), 920.0, places=4)

    # ==========================================================================
    # FIX 3: Atomic Rollback on Injected Failure in Returns & Assets
    # ==========================================================================
    def test_fix3_atomic_rollback_on_injected_failure_in_returns_and_assets(self) -> None:
        app = self._new_app()
        c = TestClient(app)
        self._login(c)
        ctx = self._base_ctx(c)

        rev = c.get("/api/policies/effective").json()["revision"]
        c.put("/api/policies", json={"expected_revision": rev, "values": {"mod_returns": True, "mod_fixed_assets": True}})
        c.post("/api/purchasing/invoices", json={
            "invoice_date": ctx["d5"], "due_date": ctx["d5"], "supplier_id": ctx["supplier"]["supplier_id"],
            "branch_id": ctx["branch_id"], "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
            "exchange_rate": 1.0, "payment_type": "CREDIT",
            "lines": [{"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 10, "unit_price_foreign": 100}],
        })
        sinv = c.post("/api/sales/invoices", json={
            "invoice_date": ctx["d5"], "due_date": ctx["d5"], "customer_id": ctx["customer"]["customer_id"],
            "branch_id": ctx["branch_id"], "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
            "exchange_rate": 1.0, "payment_type": "CREDIT",
            "lines": [{"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 5, "unit_price_foreign": 200}],
        }).json()["invoice"]

        store = app.state.returns_svc.store
        snap_before = (
            len(store.sales_returns), len(store.sales_return_lines),
            len(store.journal_headers), dict(store.stock_balances),
        )
        # Inject failure ONLY on the final SalesReturns audit write!
        orig_audit = store.write_audit_log
        def fail_on_sr_audit(table, *a, **kw):
            if table == "SalesReturns":
                raise RuntimeError("Injected audit failure on SalesReturns")
            return orig_audit(table, *a, **kw)
        store.write_audit_log = fail_on_sr_audit
        try:
            r_fail = c.post("/api/returns/sales", json={
                "original_invoice_id": sinv["invoice_id"], "return_date": ctx["d5"], "refund_type": "CREDIT_NOTE",
                "lines": [{"original_line_id": sinv["lines"][0]["line_id"], "quantity": 2}],
            })
            self.assertEqual(r_fail.status_code, 500)
        finally:
            store.write_audit_log = orig_audit

        snap_after = (
            len(store.sales_returns), len(store.sales_return_lines),
            len(store.journal_headers), dict(store.stock_balances),
        )
        self.assertEqual(snap_before, snap_after, "Orphaned return header/lines leaked after injected audit failure!")

        # Clean retry succeeds once!
        r_ok = c.post("/api/returns/sales", json={
            "original_invoice_id": sinv["invoice_id"], "return_date": ctx["d5"], "refund_type": "CREDIT_NOTE",
            "lines": [{"original_line_id": sinv["lines"][0]["line_id"], "quantity": 2}],
        })
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        self.assertEqual(len(store.sales_returns), snap_before[0] + 1)

    # ==========================================================================
    # FIX 4: Line-Level Mixed VAT (Sales, Purchases, Returns, VAT Return)
    # ==========================================================================
    def test_fix4_line_level_mixed_vat_sales_purchases_returns_and_vat_return(self) -> None:
        app = self._new_app()
        c = TestClient(app)
        self._login(c)
        ctx = self._base_ctx(c)

        rev = c.get("/api/policies/effective").json()["revision"]
        c.put("/api/policies", json={"expected_revision": rev, "values": {"mod_vat": True, "vat_mode": "EXCLUSIVE", "default_vat_rate": "15.0000", "mod_returns": True}})

        # Purchase 10 @ 100 with 10% recoverable Input VAT -> Inv 1,000, Input VAT 100, Supplier 1,100, WAC 100
        pinv = c.post("/api/purchasing/invoices", json={
            "invoice_date": ctx["d5"], "due_date": ctx["d5"], "supplier_id": ctx["supplier"]["supplier_id"],
            "branch_id": ctx["branch_id"], "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
            "exchange_rate": 1.0, "payment_type": "CREDIT",
            "lines": [{"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 10, "unit_price_foreign": 100, "vat_treatment": "STANDARD", "vat_rate": 10.0, "is_vat_recoverable": True}],
        }).json()["invoice"]
        self.assertAlmostEqual(pinv["taxable_base"], 1000.0, places=4)
        self.assertAlmostEqual(pinv["vat_amount_base"], 100.0, places=4)
        self.assertAlmostEqual(pinv["net_total_base"], 1100.0, places=4)
        self.assertAlmostEqual(pinv["lines"][0]["effective_unit_cost_base"], 100.0, places=4)

        # Case A: 100 @ 15% + 100 EXEMPT => Net 200, VAT 15, Total 215
        s_mix = c.post("/api/sales/invoices", json={
            "invoice_date": ctx["d5"], "due_date": ctx["d5"], "customer_id": ctx["customer"]["customer_id"],
            "branch_id": ctx["branch_id"], "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
            "exchange_rate": 1.0, "payment_type": "CREDIT",
            "lines": [
                {"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 1, "unit_price_foreign": 100, "vat_treatment": "STANDARD", "vat_rate": 15.0},
                {"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 1, "unit_price_foreign": 100, "vat_treatment": "EXEMPT"},
            ],
        }).json()["invoice"]
        self.assertAlmostEqual(s_mix["taxable_base"], 200.0, places=4)
        self.assertAlmostEqual(s_mix["vat_amount_base"], 15.0, places=4)
        self.assertAlmostEqual(s_mix["net_total_base"], 215.0, places=4)

        # Return EXEMPT line (100) from 215 invoice => Credit Note 100, VAT 0!
        r_ex = c.post("/api/returns/sales", json={
            "original_invoice_id": s_mix["invoice_id"], "return_date": ctx["d5"], "refund_type": "CREDIT_NOTE",
            "lines": [{"original_line_id": s_mix["lines"][1]["line_id"], "quantity": 1}],
        }).json()["item"]
        self.assertAlmostEqual(r_ex["net_total_base"], 100.0, places=4)
        self.assertAlmostEqual(r_ex["vat_amount_base"], 0.0, places=4)

        # Return STANDARD line (100+15) from 215 invoice => Credit Note 115, VAT 15!
        r_std = c.post("/api/returns/sales", json={
            "original_invoice_id": s_mix["invoice_id"], "return_date": ctx["d5"], "refund_type": "CREDIT_NOTE",
            "lines": [{"original_line_id": s_mix["lines"][0]["line_id"], "quantity": 1}],
        }).json()["item"]
        self.assertAlmostEqual(r_std["net_total_base"], 115.0, places=4)
        self.assertAlmostEqual(r_std["vat_amount_base"], 15.0, places=4)

        # Case B: 115 INCLUSIVE @ 15% + 100 EXEMPT => Taxable 200 (100+100), VAT 15, Total 215
        s_inc = c.post("/api/sales/invoices", json={
            "invoice_date": ctx["d5"], "due_date": ctx["d5"], "customer_id": ctx["customer"]["customer_id"],
            "branch_id": ctx["branch_id"], "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
            "exchange_rate": 1.0, "payment_type": "CREDIT",
            "lines": [
                {"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 1, "unit_price_foreign": 115, "vat_mode": "INCLUSIVE", "vat_treatment": "STANDARD", "vat_rate": 15.0},
                {"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 1, "unit_price_foreign": 100, "vat_treatment": "EXEMPT"},
            ],
        }).json()["invoice"]
        self.assertAlmostEqual(s_inc["vat_amount_base"], 15.0, places=4)
        self.assertAlmostEqual(s_inc["net_total_base"], 215.0, places=4)

        # Case C: 100 @ 15% + 100 EXEMPT + 50 ZERO_RATED => Total 265, VAT 15, ZERO_RATED separated from EXEMPT!
        s_tri = c.post("/api/sales/invoices", json={
            "invoice_date": ctx["d5"], "due_date": ctx["d5"], "customer_id": ctx["customer"]["customer_id"],
            "branch_id": ctx["branch_id"], "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
            "exchange_rate": 1.0, "payment_type": "CREDIT",
            "lines": [
                {"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 1, "unit_price_foreign": 100, "vat_treatment": "STANDARD", "vat_rate": 15.0},
                {"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 1, "unit_price_foreign": 100, "vat_treatment": "EXEMPT"},
                {"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 1, "unit_price_foreign": 50, "vat_treatment": "ZERO_RATED"},
            ],
        }).json()["invoice"]
        self.assertAlmostEqual(s_tri["vat_amount_base"], 15.0, places=4)
        self.assertAlmostEqual(s_tri["net_total_base"], 265.0, places=4)

        vret = c.get(f"/api/vat/return?date_from={ctx['d5']}&date_to={ctx['d5']}").json()
        self.assertAlmostEqual(vret["sales_summary"]["zero_rated_base"], 50.0, places=4)
        self.assertTrue(vret["gl_reconciliation"]["is_reconciled"], vret["gl_reconciliation"])

        # Conflicting line VAT (EXEMPT with rate > 0) MUST fail (400)
        r_bad = c.post("/api/sales/invoices", json={
            "invoice_date": ctx["d5"], "due_date": ctx["d5"], "customer_id": ctx["customer"]["customer_id"],
            "branch_id": ctx["branch_id"], "store_id": ctx["store_id"], "currency_id": ctx["currency_id"],
            "exchange_rate": 1.0, "payment_type": "CREDIT",
            "lines": [{"item_id": ctx["item_id"], "unit_id": ctx["unit_id"], "quantity": 1, "unit_price_foreign": 100, "vat_treatment": "EXEMPT", "vat_rate": 15.0}],
        })
        self.assertEqual(r_bad.status_code, 400)

    # ==========================================================================
    # FIX 5: Fixed Assets Last-Installment Closure (100 / 3 & 1,200 / 12)
    # ==========================================================================
    def test_fix5_fixed_assets_last_installment_closure_100_over_3_and_residual_diagnostic(self) -> None:
        from app.db_bootstrap import MIGRATIONS
        self.assertIn("024_v1901_Patch.sql", MIGRATIONS)

        app = self._new_app()
        c = TestClient(app)
        self._login(c)
        rev = c.get("/api/policies/effective").json()["revision"]
        c.put("/api/policies", json={"expected_revision": rev, "values": {"mod_fixed_assets": True}})
        y = dt.date.today().year

        # 100 / 3 months => 33.3333, 33.3333, 33.3334 -> Accum 100.0000, NBV 0.0000, FULLY_DEPRECIATED!
        fa = c.post("/api/assets", json={
            "asset_name": "أصل 100/3", "purchase_date": f"{y}-01-01",
            "acquisition_cost_base": 100.0, "salvage_value_base": 0.0, "useful_life_months": 3,
        }).json()["item"]
        aid = fa["asset_id"]
        d1 = c.post("/api/assets/depreciate", json={"period_ym": f"{y}-01", "asset_id": aid}).json()
        d2 = c.post("/api/assets/depreciate", json={"period_ym": f"{y}-02", "asset_id": aid}).json()
        d3 = c.post("/api/assets/depreciate", json={"period_ym": f"{y}-03", "asset_id": aid}).json()
        self.assertAlmostEqual(d1["total_depreciation_base"], 33.3333, places=4)
        self.assertAlmostEqual(d2["total_depreciation_base"], 33.3333, places=4)
        self.assertAlmostEqual(d3["total_depreciation_base"], 33.3334, places=4)

        fa_done = next(x for x in c.get("/api/assets").json()["items"] if x["asset_id"] == aid)
        self.assertEqual(fa_done["status"], "FULLY_DEPRECIATED")
        self.assertAlmostEqual(fa_done["accumulated_depr_base"], 100.0, places=4)
        self.assertAlmostEqual(fa_done["net_book_value_base"], 0.0, places=4)

        # Month 4 MUST post 0!
        d4 = c.post("/api/assets/depreciate", json={"period_ym": f"{y}-04", "asset_id": aid}).json()
        self.assertEqual(d4["posted_count"], 0)

        # 1,200 / 12 months with Salvage 120 => 90/month, final Accum 1,080, NBV 120!
        fa2 = c.post("/api/assets", json={
            "asset_name": "أصل 1200/12", "purchase_date": f"{y}-01-01",
            "acquisition_cost_base": 1200.0, "salvage_value_base": 120.0, "useful_life_months": 12,
        }).json()["item"]
        for m in range(1, 13):
            rm = c.post("/api/assets/depreciate", json={"period_ym": f"{y}-{m:02d}", "asset_id": fa2["asset_id"]}).json()
            self.assertAlmostEqual(rm["total_depreciation_base"], 90.0, places=4)
        fa2_done = next(x for x in c.get("/api/assets").json()["items"] if x["asset_id"] == fa2["asset_id"])
        self.assertEqual(fa2_done["status"], "FULLY_DEPRECIATED")
        self.assertAlmostEqual(fa2_done["accumulated_depr_base"], 1080.0, places=4)
        self.assertAlmostEqual(fa2_done["net_book_value_base"], 120.0, places=4)

        # Residual rounding diagnostic endpoint responds cleanly
        r_diag = c.get(f"/api/assets/residual-rounding?as_of_ym={y}-12")
        self.assertEqual(r_diag.status_code, 200, r_diag.text)
        self.assertEqual(r_diag.json()["count"], 0)
