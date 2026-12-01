"""Release gates for the integrated financial and reporting paths."""
import io
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import openpyxl
import test_realized_fx_settlement_p2_v180 as fixtures
from app.amounts import quant, stock_quantity
from app.fin_reports_store import FinancialReportsService
from app.kpi_store import ExecutiveKPIService
from app.posting_transaction import FINANCIAL_FIELDS


class IntegratedFinancialAcceptance(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.TestRealizedFxSettlementPhase2()
        self.f.setUp()
        f = self.f
        self.store = f.store
        self.fin = FinancialReportsService(f.store, f.acct, f.gl, f.purchasing, f.sales)
        self.item = f.store.items[0]
        store = next(s for s in f.master.list_stores() if s["is_active"] and s["is_leaf"])
        self.data = dict(supplier_id=f.supplier["supplier_id"], store_id=store["store_id"],
                         invoice_date="2026-01-10", payment_type="CREDIT",
                         lines=[dict(item_id=self.item["item_id"], unit_id=self.item["unit_id"],
                                     quantity=10, unit_price_foreign=120)])

    def snapshot(self):
        return deepcopy({k:v for k,v in vars(self.store).items() if k in FINANCIAL_FIELDS or k=="audit_logs"})

    def buy(self, data=None):
        return self.f.purchasing.create_purchase_invoice(data or self.data, 1)

    def test_concurrent_replay_and_payload_conflict(self):
        self.data["request_id"] = str(uuid4())
        fields = ("purchase_invoices","transactions","journal_headers")
        counts = {field:len(getattr(self.store, field)) for field in fields}
        with ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(lambda _: self.buy(), range(20)))
        self.assertEqual(len({r["invoice_id"] for r in results}), 1)
        for field in fields:
            self.assertEqual(len(getattr(self.store, field)) - counts[field], 1, field)
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.buy(dict(self.data, notes="different"))
        self.assertEqual(before,self.snapshot())

    def test_failure_after_each_purchase_write(self):
        f = self.f
        for service,method in [(f.gl,"create_journal"), (f.ops,"save_transaction"),
                               (f.purchasing,"_update_item_wac"), (self.store,"write_audit_log")]:
            before = self.snapshot()
            original = getattr(service,method)
            def fail_after(*a, **kw):
                result = original(*a,**kw)
                if method != "write_audit_log" or a[0] == "PurchaseInvoices":
                    raise RuntimeError("injected")
                return result
            with self.subTest(method=method), patch.object(service,method,side_effect=fail_after):
                with self.assertRaisesRegex(RuntimeError,"injected"):
                    self.buy()
                self.assertEqual(before,self.snapshot())

    def test_reversal_restores_value_and_quantity(self):
        self.buy()
        second = deepcopy(self.data)
        second["lines"][0]["unit_price_foreign"] = 180
        invoice = self.buy(second)
        self.f.purchasing.cancel_purchase_invoice(invoice["invoice_id"],"2026-01-11","اختبار",1)
        cost = self.f.purchasing.get_item_cost(self.item["item_id"])
        self.assertEqual((cost["total_qty_on_hand"],cost["carrying_value_base"],cost["avg_cost_base"]),(10,1200,120))

    def receipt(self, inv):
        f = self.f
        return dict(voucher_type="RECEIPT",payment_method="CASH",voucher_date="2026-01-12",
                    cash_box_id=f.cash_box_id,counter_account_id=f.customer["account_id"],
                    currency_id=3,exchange_rate=1,amount_foreign=80,description="اختبار تسوية",
                    party_id=f.customer["customer_id"],
                    allocations=[dict(invoice_type="SALES",invoice_id=inv["invoice_id"],allocated_foreign=80)])

    def test_competing_settlements_and_historical_reversal(self):
        f = self.f
        f.today = "2026-01-10"
        inv = f._seed_credit_sales_invoice(100,1)
        def settle(_):
            try:
                return f.treasury.create_voucher(self.receipt(inv),1)["voucher_id"]
            except ValueError:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(settle,range(2)))
        self.assertEqual(result.count(None),1)
        self.assertEqual((inv["paid_amount_base"],len(f.store.journal_headers)),(80,1))
        voucher = next(x for x in result if x is not None)
        f.treasury.cancel_voucher(voucher,"2026-01-14","اختبار",1)
        for day,expected in [(9,0),(10,100),(11,100),(12,20),(13,20),(14,100)]:
            with self.subTest(day=day):
                report=self.fin.get_aging_report("CUSTOMERS",f"2026-01-{day:02}")
                self.assertEqual(report["totals"]["total"],expected)

    def test_common_account_requires_matching_party(self):
        f = self.f
        f.today = "2026-01-10"
        inv = f._seed_credit_sales_invoice(100,1)
        f.store.customers.append(dict(f.store.customers[0],customer_id=9001,customer_code="T9001"))
        for party in [None,9001]:
            payload = dict(self.receipt(inv),party_id=party)
            before = self.snapshot()
            with self.assertRaises(ValueError):
                f.treasury.create_voucher(payload,1)
            self.assertEqual(before,self.snapshot())

    def test_volume_cutoff_and_excel(self):
        f = self.f
        f.today = "2026-01-10"
        base = f._seed_credit_sales_invoice(137.25,1)
        f.store.sales_invoices.extend(dict(base,invoice_id=i) for i in range(2,5002))
        report = self.fin.get_aging_report("CUSTOMERS",f.today)
        expected = 5001*137.25
        self.assertEqual(report["totals"]["total"],expected)
        wb = openpyxl.load_workbook(io.BytesIO(self.fin.export_excel("AGING",report)),read_only=True)
        self.assertEqual(wb.active.cell(4,8).value,expected)
        wb.close()
        kpi = ExecutiveKPIService(f.store,f.acct,f.treasury,f.purchasing,f.sales,self.fin)
        sales,_,_ = kpi._activity(f.today,f.today,1)
        self.assertEqual(sum(s["net_total_base"] for s in sales),expected)

    def test_fractional_quantity_through_document_gl_and_reports(self):
        self.data["lines"][0].update(quantity=0.125,unit_price_foreign=137.25)
        inv=self.buy()
        self.assertEqual(inv["net_total_base"],17.1563)
        j=self.f.gl.get_journal_detail(inv["journal_id"])
        self.assertEqual(j["total_debit_base"],j["total_credit_base"])
        self.assertEqual(j["total_debit_base"],17.1563)
        self.assertEqual(self.fin.get_aging_report("SUPPLIERS","2026-01-11")["totals"]["total"],17.1563)
        self.assertEqual(self.f.purchasing.get_item_cost(self.item["item_id"])["carrying_value_base"],17.1563)

    def test_pos_deep_catalog_and_price(self):
        f = self.f
        original = self.store.items[0]
        self.store.items.extend(dict(original, item_id=20000+i, item_code=f"DEEP-{i:04d}") for i in range(1,202))
        for i in (121,201):
            code = f"DEEP-{i:04d}"
            found = f.master.list_items(search=code)
            scanned = f.ops.get_item_by_code(code)
            self.assertEqual([r["item_id"] for r in found],[scanned["item_id"]])
            f.sales.upsert_item_price(scanned["item_id"],scanned["unit_id"],137.25,0,1)
            self.assertEqual(f.sales.resolve_item_price(scanned["item_id"],scanned["unit_id"])["sale_price_base"],137.25)

    def test_currency_without_history_and_earliest_cutoff(self):
        f=self.f
        with self.assertRaises(ValueError):
            f.acct.get_effective_rate(3,"2000-01-01")
        self.assertEqual(f.acct.get_effective_rate(next(c["currency_id"] for c in f.acct.list_currencies() if c["is_base"]),"2000-01-01"),1)

    def test_purchase_cancel_with_subsequent_sale_is_atomic(self):
        f=self.f
        inv=self.buy()
        sale=dict(self.data, customer_id=f.customer["customer_id"], invoice_date="2026-01-11",
                  lines=[dict(self.data["lines"][0],quantity=1,unit_price_foreign=140)])
        f.sales.create_sales_invoice(sale,1)
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"بيع لاحق"):
            f.purchasing.cancel_purchase_invoice(inv["invoice_id"],"2026-01-12","اختبار",1)
        self.assertEqual(before,self.snapshot())

    def test_numeric_boundaries(self):
        self.assertEqual(quant("1.00005"),Decimal("1.0001"))
        self.assertEqual(quant("1.1234565",6),Decimal("1.123457"))
        self.assertEqual(quant("99999999999999.9999"),Decimal("99999999999999.9999"))
        for val in ("NaN","Infinity","-Infinity","99999999999999.99995"):
            with self.assertRaises(ValueError):
                quant(val)
        for qty in ("0.0001","-1","0"):
            with self.assertRaises(ValueError):
                stock_quantity(qty)
