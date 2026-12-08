"""Strict stock input and SQL reference batching boundaries."""
import unittest
from decimal import Decimal
from pydantic import ValidationError
from app.amounts import exact_stock_input, add_amount, subtract_amount
from app.routes_ops import TransactionLineIn, SaveAnnualLinePayload, ScanIncrementPayload


class StockPrecision(unittest.TestCase):
    def test_exact_quantities(self):
        self.assertEqual(exact_stock_input('0.125'), .125)
        self.assertEqual(exact_stock_input('-0.125'), -.125)
        self.assertEqual(exact_stock_input(0, nonnegative=True), 0)
        for value in ('0.0001','100000000000000.001','NaN'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                exact_stock_input(value)

    def test_exact_stock_arithmetic(self):
        self.assertEqual(Decimal(str(add_amount('0.1','0.2',3))), Decimal('0.3'))
        self.assertEqual(subtract_amount('0.3','0.2',3),.1)
        with self.assertRaises(ValueError):
            add_amount('100000000000000','0.001',3)

    def test_api_before_coercion(self):
        for model,kwargs in (
            (TransactionLineIn,dict(item_id=1,unit_id=1,quantity='0.0001')),
            (SaveAnnualLinePayload,dict(counted_quantity='0.0001')),
            (ScanIncrementPayload,dict(item_code='A',delta='0.0001')),
        ):
            with self.assertRaises(ValidationError):
                model(**kwargs)
        self.assertEqual(TransactionLineIn(item_id=1,unit_id=1,quantity='0.125').quantity,.125)
