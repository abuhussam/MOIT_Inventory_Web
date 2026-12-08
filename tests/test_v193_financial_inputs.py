"""v19.3: preserve input precision before coercion and safe aggregation."""
import unittest
from decimal import Decimal
from pydantic import ValidationError
from app.amounts import add_amount, invoice_unit_price, legacy_input_number, stock_quantity
from app.routes_sales import SalesLinePayload, SalesInvoicePayload
from app.routes_purchasing import PurchaseLinePayload, PurchaseInvoicePayload, LandedCostPayload


class FinancialInputTests(unittest.TestCase):
    def test_legacy_numeric_input_rejects_coercion_loss(self):
        for value in ('100000000000000.001', '99999999999999.9999', '0.12500000000000000001', 'NaN', 'Infinity', '1e999'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                legacy_input_number(value)

    def test_normal_input_preserves_numeric_type_and_value(self):
        for value in ('137.2500', '0.125', '0.00005', 12, Decimal('1.234567')):
            with self.subTest(value=value):
                result = legacy_input_number(value)
                self.assertIsInstance(result, float)
                self.assertEqual(Decimal(str(result)), Decimal(str(value)))

    def test_invoice_line_models_reject_loss_before_float_conversion(self):
        for model in (SalesLinePayload, PurchaseLinePayload):
            for field, value in [('quantity', '0.12500000000000000001'), ('unit_price_foreign', '99999999999999.9999')]:
                data = dict(item_id=1, unit_id=1, quantity='0.125', unit_price_foreign='137.2500')
                data[field] = value
                with self.subTest(model=model.__name__, field=field), self.assertRaises(ValidationError):
                    model(**data)

    def test_invoice_line_models_keep_existing_float_payload_contract(self):
        for model in (SalesLinePayload, PurchaseLinePayload):
            payload = model(item_id=1, unit_id=1, quantity='0.125', unit_price_foreign='137.2500').model_dump()
            self.assertEqual(payload['quantity'], 0.125)
            self.assertEqual(payload['unit_price_foreign'], 137.25)
            self.assertIsInstance(payload['unit_price_foreign'], float)

    def test_invoice_header_guards_loss(self):
        for model, party in [(SalesInvoicePayload, 'customer_id'), (PurchaseInvoicePayload, 'supplier_id')]:
            for field in ('exchange_rate', 'discount_foreign', 'tax_foreign'):
                data = dict(invoice_date='2026-01-01', store_id=1, lines=[], **{party: 1})
                data[field] = '99999999999999.9999'
                with self.subTest(model=model.__name__, field=field), self.assertRaises(ValidationError):
                    model(**data)

    def test_landed_cost_guard(self):
        with self.assertRaises(ValidationError):
            LandedCostPayload(cost_type='FREIGHT', amount_base='99999999999999.9999', credit_account_id=1)

    def test_price_rounding_and_missing_price(self):
        self.assertEqual(Decimal(str(invoice_unit_price('137.2500'))), Decimal('137.2500'))
        self.assertEqual(Decimal(str(invoice_unit_price('1.23445'))), Decimal('1.2345'))
        for value in (None, '', '-0.00001', '99999999999999.9999'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                invoice_unit_price(value)

    def test_direct_quantity_guard(self):
        for value in ('0.12500000000000000001', '100000000000000.001', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                stock_quantity(value)

    def test_exact_aggregation(self):
        total = 0.0
        for _ in range(1000):
            total = add_amount(total, '0.0001')
        self.assertEqual(Decimal(str(total)), Decimal('0.1000'))

    def test_aggregation_rejects_unrepresentable_result(self):
        with self.assertRaises(ValueError):
            add_amount('10000000000000', '0.0001')
