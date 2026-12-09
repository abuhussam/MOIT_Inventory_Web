"""Regression: no silent rounding at the legacy numeric boundary."""
import unittest
from decimal import Decimal
from app.amounts import allocate_amount, stock_quantity


class DecimalBoundaryTests(unittest.TestCase):
    def test_quantity_rejects_precision_loss_inside_sql_range(self):
        with self.assertRaises(ValueError):
            stock_quantity('100000000000000.001')

    def test_quantity_rejects_float_overflow_at_sql_limit(self):
        with self.assertRaises(ValueError):
            stock_quantity('999999999999999.999')

    def test_quantity_preserves_normal_fraction(self):
        self.assertEqual(Decimal(str(stock_quantity('0.125'))), Decimal('0.125'))

    def test_quantity_still_rejects_invalid_values(self):
        for value in ('0', '-1', '0.1251', None, 'NaN'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                stock_quantity(value)

    def test_allocation_rejects_precision_loss_inside_sql_range(self):
        with self.assertRaises(ValueError):
            list(allocate_amount('10000000000000.0001', [1]))

    def test_allocation_rejects_float_overflow_at_sql_limit(self):
        with self.assertRaises(ValueError):
            list(allocate_amount('99999999999999.9999', [1]))

    def test_allocation_preserves_total_and_sign(self):
        for total in ('137.2500', '0.0001', '-0.0001', '0'):
            with self.subTest(total=total):
                values = list(allocate_amount(total, [1, 2, 3]))
                self.assertEqual(len(values), 3)
                self.assertEqual(sum(Decimal(str(v)) for v in values), Decimal(total))

    def test_allocation_preserves_zero_weight_fallback(self):
        values = list(allocate_amount('1.0000', [0, 0, 0]))
        self.assertEqual([Decimal(str(v)) for v in values], [Decimal('0.3333'), Decimal('0.3334'), Decimal('0.3333')])
