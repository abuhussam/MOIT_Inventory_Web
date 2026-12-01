"""Deep Accounting Regression Tests for v18.0 Phase 2 — Realized FX Settlement (IAS 21.28)."""
from __future__ import annotations

import datetime as dt
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.accounting_store import AccountingCoreService
from app.config import AppSettings
from app.db import DemoDataStore
from app.gl_store import GeneralLedgerService
from app.main import create_app
from app.master_store import MasterDataService
from app.ops_store import OperationsService
from app.purchasing_store import PurchasingService
from app.sales_store import SalesService
from app.treasury_store import TreasuryService


BASE_DIR = Path(__file__).resolve().parent.parent


class TestRealizedFxSettlementPhase2(unittest.TestCase):
    def setUp(self) -> None:
        self.store = DemoDataStore()
        self.acct = AccountingCoreService(self.store)
        self.gl = GeneralLedgerService(self.store, self.acct)
        self.treasury = TreasuryService(self.store, self.acct, self.gl)
        self.master = MasterDataService(self.store)
        self.ops = OperationsService(self.store, self.master)
        self.purchasing = PurchasingService(self.store, self.master, self.ops, self.acct, self.gl, self.treasury)
        self.sales = SalesService(self.store, self.master, self.ops, self.acct, self.gl, self.treasury, self.purchasing)
        self.today = dt.date.today().isoformat()
        self.cash_box_id = self.treasury.list_cash_boxes()[0]["cash_box_id"]
        self.customer = self.sales.list_customers()[0]
        self.supplier = self.purchasing.list_suppliers()[0]
        accts = self.acct.list_accounts(include_inactive=True)
        self.gain_acc_id = next(a["account_id"] for a in accts if a["account_code"] == "4202")
        self.loss_acc_id = next(a["account_id"] for a in accts if a["account_code"] == "5204")

    def _seed_credit_sales_invoice(self, amount_usd: float, rate: float) -> dict:
        iid = max((int(x["invoice_id"]) for x in getattr(self.store, "sales_invoices", [])), default=0) + 1
        inv = {
            "invoice_id": iid,
            "invoice_no": f"SI-TEST-{iid:04d}",
            "invoice_date": self.today,
            "due_date": self.today,
            "customer_id": int(self.customer["customer_id"]),
            "branch_id": 1,
            "store_id": 1,
            "cost_center_id": None,
            "currency_id": 3,  # USD
            "exchange_rate": rate,
            "payment_type": "CREDIT",
            "cash_box_id": None,
            "bank_account_id": None,
            "subtotal_foreign": amount_usd,
            "discount_foreign": 0.0,
            "tax_foreign": 0.0,
            "net_total_foreign": amount_usd,
            "net_total_base": round(amount_usd * rate, 4),
            "paid_amount_base": 0.0,
            "total_cogs_base": 0.0,
            "gross_profit_base": round(amount_usd * rate, 4),
            "status": "POSTED",
            "stock_trans_id": None,
            "journal_id": 1,
            "reversal_journal_id": None,
            "notes": "فاتورة اختبار",
            "created_by": 1,
        }
        self.store.sales_invoices.append(inv)  # type: ignore
        return inv

    def _seed_credit_purchase_invoice(self, amount_usd: float, rate: float) -> dict:
        iid = max((int(x["invoice_id"]) for x in getattr(self.store, "purchase_invoices", [])), default=0) + 1
        inv = {
            "invoice_id": iid,
            "invoice_no": f"PI-TEST-{iid:04d}",
            "supplier_invoice_no": f"SUP-{iid}",
            "invoice_date": self.today,
            "due_date": self.today,
            "supplier_id": int(self.supplier["supplier_id"]),
            "branch_id": 1,
            "store_id": 1,
            "currency_id": 3,  # USD
            "exchange_rate": rate,
            "payment_type": "CREDIT",
            "cash_box_id": None,
            "bank_account_id": None,
            "subtotal_foreign": amount_usd,
            "discount_foreign": 0.0,
            "tax_foreign": 0.0,
            "landed_cost_base": 0.0,
            "net_total_foreign": amount_usd,
            "net_total_base": round(amount_usd * rate, 4),
            "paid_amount_base": 0.0,
            "status": "POSTED",
            "stock_trans_id": None,
            "journal_id": 1,
            "reversal_journal_id": None,
            "notes": "فاتورة مشتريات اختبار",
            "created_by": 1,
        }
        self.store.purchase_invoices.append(inv)  # type: ignore
        return inv

    def test_01_ar_receipt_realized_fx_gain_and_zero_balance_closure(self) -> None:
        inv = self._seed_credit_sales_invoice(100.0, 1600.0)
        # Settle $100 @ 1650 -> +5,000 YER Realized FX Gain (Cr 4202)
        v = self.treasury.create_voucher(
            {
                "voucher_type": "RECEIPT",
                "payment_method": "CASH",
                "voucher_date": self.today,
                "cash_box_id": self.cash_box_id,
                "counter_account_id": int(self.customer["account_id"]),
                "currency_id": 3,
                "exchange_rate": 1650.0,
                "amount_foreign": 100.0,
                "party_name": self.customer["customer_name"],
                "description": "تحصيل فاتورة مبيعات دولارية",
                "allocations": [{"invoice_type": "SALES", "invoice_id": inv["invoice_id"], "allocated_foreign": 100.0}],
            },
            actor_id=1,
        )
        self.assertEqual(v["realized_fx_diff_base"], 5000.0)
        jv = self.gl.get_journal_detail(v["journal_id"])
        self.assertAlmostEqual(jv["total_debit_base"], 165000.0, places=4)
        self.assertAlmostEqual(jv["total_credit_base"], 165000.0, places=4)
        gain_line = next(ln for ln in jv["lines"] if ln["account_id"] == self.gain_acc_id)
        self.assertAlmostEqual(gain_line["credit_base"], 5000.0, places=4)

        # Invoice PaidAmountBase equals exact historical NetTotalBase & no longer appears in open_invoices
        self.assertAlmostEqual(inv["paid_amount_base"], 160000.0, places=4)
        open_ids = [x["invoice_id"] for x in self.treasury.list_open_invoices("RECEIPT", currency_id=3)]
        self.assertNotIn(inv["invoice_id"], open_ids)

    def test_02_ar_partial_multi_installment_loss_then_gain_and_cancellation_reversal(self) -> None:
        inv = self._seed_credit_sales_invoice(100.0, 1600.0)
        # Installment 1: $40 @ 1550 -> -2,000 YER Loss (Dr 5204)
        v1 = self.treasury.create_voucher(
            {
                "voucher_type": "RECEIPT",
                "payment_method": "CASH",
                "voucher_date": self.today,
                "cash_box_id": self.cash_box_id,
                "counter_account_id": int(self.customer["account_id"]),
                "currency_id": 3,
                "exchange_rate": 1550.0,
                "amount_foreign": 40.0,
                "description": "دفعة أولى",
                "allocations": [{"invoice_type": "SALES", "invoice_id": inv["invoice_id"], "allocated_foreign": 40.0}],
            },
            actor_id=1,
        )
        self.assertEqual(v1["realized_fx_diff_base"], -2000.0)
        jv1 = self.gl.get_journal_detail(v1["journal_id"])
        loss_line = next(ln for ln in jv1["lines"] if ln["account_id"] == self.loss_acc_id)
        self.assertAlmostEqual(loss_line["debit_base"], 2000.0, places=4)

        # Remaining must be exactly $60
        open_inv = next(x for x in self.treasury.list_open_invoices("RECEIPT", currency_id=3) if x["invoice_id"] == inv["invoice_id"])
        self.assertAlmostEqual(open_inv["remaining_foreign"], 60.0, places=4)

        # Installment 2: $60 @ 1620 -> +1,200 YER Gain (Cr 4202)
        v2 = self.treasury.create_voucher(
            {
                "voucher_type": "RECEIPT",
                "payment_method": "CASH",
                "voucher_date": self.today,
                "cash_box_id": self.cash_box_id,
                "counter_account_id": int(self.customer["account_id"]),
                "currency_id": 3,
                "exchange_rate": 1620.0,
                "amount_foreign": 60.0,
                "description": "دفعة ختامية",
                "allocations": [{"invoice_type": "SALES", "invoice_id": inv["invoice_id"], "allocated_foreign": 60.0}],
            },
            actor_id=1,
        )
        self.assertEqual(v2["realized_fx_diff_base"], 1200.0)
        self.assertAlmostEqual(inv["paid_amount_base"], 160000.0, places=4)

        # Cancel v2 -> restores $60 open balance & reverses allocation + GL journal
        self.treasury.cancel_voucher(v2["voucher_id"], self.today, "خطأ في التخصيص", actor_id=1)
        self.assertAlmostEqual(inv["paid_amount_base"], 64000.0, places=4)
        reopened = next(x for x in self.treasury.list_open_invoices("RECEIPT", currency_id=3) if x["invoice_id"] == inv["invoice_id"])
        self.assertAlmostEqual(reopened["remaining_foreign"], 60.0, places=4)

    def test_03_ap_payment_realized_fx_loss_and_gain(self) -> None:
        # Case A: AP Paid at higher rate (1640 vs 1600) => FX LOSS (-4,000 -> Dr 5204)
        pi1 = self._seed_credit_purchase_invoice(100.0, 1600.0)
        pv1 = self.treasury.create_voucher(
            {
                "voucher_type": "PAYMENT",
                "payment_method": "CASH",
                "voucher_date": self.today,
                "cash_box_id": self.cash_box_id,
                "counter_account_id": int(self.supplier["account_id"]),
                "currency_id": 3,
                "exchange_rate": 1640.0,
                "amount_foreign": 100.0,
                "description": "سداد مورد بسعر أعلى",
                "allocations": [{"invoice_type": "PURCHASE", "invoice_id": pi1["invoice_id"], "allocated_foreign": 100.0}],
            },
            actor_id=1,
        )
        self.assertEqual(pv1["realized_fx_diff_base"], -4000.0)
        jv1 = self.gl.get_journal_detail(pv1["journal_id"])
        self.assertAlmostEqual(jv1["total_debit_base"], 164000.0, places=4)
        self.assertAlmostEqual(jv1["total_credit_base"], 164000.0, places=4)
        loss_line = next(ln for ln in jv1["lines"] if ln["account_id"] == self.loss_acc_id)
        self.assertAlmostEqual(loss_line["debit_base"], 4000.0, places=4)

        # Case B: AP Paid at lower rate (1560 vs 1600) => FX GAIN (+4,000 -> Cr 4202)
        pi2 = self._seed_credit_purchase_invoice(100.0, 1600.0)
        pv2 = self.treasury.create_voucher(
            {
                "voucher_type": "PAYMENT",
                "payment_method": "CASH",
                "voucher_date": self.today,
                "cash_box_id": self.cash_box_id,
                "counter_account_id": int(self.supplier["account_id"]),
                "currency_id": 3,
                "exchange_rate": 1560.0,
                "amount_foreign": 100.0,
                "description": "سداد مورد بسعر أقل",
                "allocations": [{"invoice_type": "PURCHASE", "invoice_id": pi2["invoice_id"], "allocated_foreign": 100.0}],
            },
            actor_id=1,
        )
        self.assertEqual(pv2["realized_fx_diff_base"], 4000.0)
        jv2 = self.gl.get_journal_detail(pv2["journal_id"])
        self.assertAlmostEqual(jv2["total_debit_base"], 160000.0, places=4)
        self.assertAlmostEqual(jv2["total_credit_base"], 160000.0, places=4)
        gain_line = next(ln for ln in jv2["lines"] if ln["account_id"] == self.gain_acc_id)
        self.assertAlmostEqual(gain_line["credit_base"], 4000.0, places=4)

    def test_04_guards_over_allocation_and_mismatched_invoice_type(self) -> None:
        inv = self._seed_credit_sales_invoice(100.0, 1600.0)
        # Exceeds remaining invoice amount
        with self.assertRaises(ValueError):
            self.treasury.create_voucher(
                {
                    "voucher_type": "RECEIPT",
                    "payment_method": "CASH",
                    "voucher_date": self.today,
                    "cash_box_id": self.cash_box_id,
                    "counter_account_id": int(self.customer["account_id"]),
                    "currency_id": 3,
                    "exchange_rate": 1600.0,
                    "amount_foreign": 120.0,
                    "description": "تجاوز متبقي الفاتورة",
                    "allocations": [{"invoice_type": "SALES", "invoice_id": inv["invoice_id"], "allocated_foreign": 120.0}],
                },
                actor_id=1,
            )
        # Exceeds voucher amount
        with self.assertRaises(ValueError):
            self.treasury.create_voucher(
                {
                    "voucher_type": "RECEIPT",
                    "payment_method": "CASH",
                    "voucher_date": self.today,
                    "cash_box_id": self.cash_box_id,
                    "counter_account_id": int(self.customer["account_id"]),
                    "currency_id": 3,
                    "exchange_rate": 1600.0,
                    "amount_foreign": 50.0,
                    "description": "تجاوز مبلغ السند",
                    "allocations": [{"invoice_type": "SALES", "invoice_id": inv["invoice_id"], "allocated_foreign": 80.0}],
                },
                actor_id=1,
            )
        # Mismatched invoice type
        with self.assertRaises(ValueError):
            self.treasury.create_voucher(
                {
                    "voucher_type": "RECEIPT",
                    "payment_method": "CASH",
                    "voucher_date": self.today,
                    "cash_box_id": self.cash_box_id,
                    "counter_account_id": int(self.customer["account_id"]),
                    "currency_id": 3,
                    "exchange_rate": 1600.0,
                    "amount_foreign": 50.0,
                    "description": "نوع فاتورة مخالف",
                    "allocations": [{"invoice_type": "PURCHASE", "invoice_id": inv["invoice_id"], "allocated_foreign": 50.0}],
                },
                actor_id=1,
            )

    def test_05_api_open_invoices_and_sql_ui_artifacts(self) -> None:
        cfg = AppSettings(mode="demo")
        app = create_app(cfg)
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).status_code, 200)
            res = client.get("/api/treasury/open-invoices?voucher_type=RECEIPT")
            self.assertEqual(res.status_code, 200)
            self.assertIn("items", res.json())

        sql_txt = (BASE_DIR / "sql" / "015_IntradayFxAndPeriodControls.sql").read_text(encoding="utf-8")
        self.assertIn("InvoiceSettlementAllocations", sql_txt)
        self.assertIn("IX_InvoiceSettlementAllocations_Inv", sql_txt)
        trs_js = (BASE_DIR / "static" / "js" / "treasury.js").read_text(encoding="utf-8")
        self.assertIn("vchAllocBox", trs_js)
        self.assertIn("vchFxPreviewBadge", trs_js)


if __name__ == "__main__":
    unittest.main()
