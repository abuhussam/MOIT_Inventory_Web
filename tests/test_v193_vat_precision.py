"""Financial boundary guard tests; preserve existing numeric response API."""
import unittest
from decimal import Decimal
from app.amounts import nonnegative_amount, legacy_exact_number
from app.vat_engine import compute_invoice_vat, compute_lines_vat
from app.routes_sales import SalesLinePayload
from app.routes_purchasing import PurchaseLinePayload
from pydantic import ValidationError


class VatPrecision(unittest.TestCase):
    def test_nonnegative_amount(self):
        self.assertEqual(nonnegative_amount('0'),0.0)
        for value in ('-0.00001','99999999999999.9999','NaN'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                nonnegative_amount(value)

    def test_invoice_vat_refuses_unrepresentable_result(self):
        with self.assertRaises(ValueError):
            compute_invoice_vat(subtotal_foreign='10000000000000.0001',discount_foreign=0,exchange_rate=1)

    def test_lines_vat_refuses_unrepresentable_result(self):
        with self.assertRaises(ValueError):
            compute_lines_vat(lines=[{'line_total_foreign':'10000000000000.0001'}],discount_foreign=0,exchange_rate=1)

    def test_normal_vat_exact(self):
        result=compute_invoice_vat(subtotal_foreign='137.2500',discount_foreign=0,exchange_rate=1,
                                  policies_values={'mod_vat':True,'vat_mode':'EXCLUSIVE','default_vat_rate':'15'})
        self.assertEqual(Decimal(str(result['net_total_base'])),Decimal('157.8375'))
        self.assertEqual(Decimal(str(result['taxable_base']))+Decimal(str(result['vat_amount_base'])),Decimal('157.8375'))

    def test_rate_input_guard(self):
        for cls in (SalesLinePayload,PurchaseLinePayload):
            with self.assertRaises(ValidationError):
                cls(item_id=1,unit_id=1,quantity=1,unit_price_foreign=2,vat_rate='15.0000000000000001')
            self.assertIsNone(cls(item_id=1,unit_id=1,quantity=1,unit_price_foreign=2,vat_rate=None).vat_rate)
