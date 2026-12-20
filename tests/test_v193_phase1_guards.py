"""Focused guard and SQL round-trip contracts for phase 1."""
import unittest
from contextlib import contextmanager
from decimal import Decimal
from pydantic import ValidationError
from app.amounts import positive_amount, remaining_return_amounts
from app.routes_treasury import VoucherAllocationPayload
from app.routes_returns import ReturnLinePayload
from app.ops_store import OperationsService


class FakeCursor:
    def __init__(self, inactive=(), missing=(), links=None):
        self.links = links
        self.calls = []
        self.inactive = set(inactive)
        self.missing = set(missing)
        self.closed = False

    def execute(self, sql, params):
        self.calls.append((sql, params))
        if 'dbo.Items' in sql:
            # LEFT JOIN preserves the item even if it has no active unit.
            assert 'LEFT JOIN dbo.ItemUnits' in sql and 'U.IsActive=1' in sql
            self.rows = []
            for i in params:
                if i in self.missing:
                    continue
                units = {1, i} if self.links is None else self.links.get(i, ())
                self.rows.extend((i, str(i), i not in self.inactive, u) for u in units or [None])
        else:
            self.rows = [(i,) for i in params if i not in self.missing]
        return self

    def fetchall(self):
        return self.rows

    def close(self):
        self.closed = True


class FakeStore:
    def __init__(self, cursor):
        self.c = cursor

    @contextmanager
    def _connect(self):
        yield self

    def cursor(self):
        return self.c


class Phase1Guards(unittest.TestCase):
    def test_amount_guard(self):
        for value in (None, '0', '-1', '0.00001', '99999999999999.9999'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                positive_amount(value)
        self.assertEqual(positive_amount('137.2500'), 137.25)

    def test_return_and_settlement_input_coercion(self):
        with self.assertRaises(ValidationError):
            ReturnLinePayload(original_line_id=1,quantity='0.12500000000000000001')
        with self.assertRaises(ValidationError):
            VoucherAllocationPayload(invoice_id=1,allocated_foreign='99999999999999.9999')

    def test_actual_posted_remainder(self):
        self.assertEqual(remaining_return_amounts('3.3333','0.5000','2.2222','0.3334'),
                         (Decimal('1.1111'),Decimal('0.1666'),Decimal('1.2777')))
        with self.assertRaises(ValueError):
            remaining_return_amounts('1','0.1','1','0.1001')

    def check_lines(self, lines, cursor):
        service = object.__new__(OperationsService)
        service.is_demo = False
        service.store = FakeStore(cursor)
        service._validate_lines_referential_integrity(lines)

    def test_100_lines_two_queries(self):
        cursor = FakeCursor()
        self.check_lines([dict(item_id=i, unit_id=1) for i in range(1,101)],cursor)
        self.assertEqual(len(cursor.calls),2)
        self.assertTrue(cursor.closed)

    def test_bounded_batches(self):
        cursor = FakeCursor()
        self.check_lines([dict(item_id=i,unit_id=i) for i in range(1,1002)],cursor)
        self.assertEqual(len(cursor.calls),6)
        self.assertTrue(all(len(params)<=500 for _,params in cursor.calls))

    def test_first_line_order_preserved(self):
        cursor = FakeCursor(inactive=[2],missing=[3])
        with self.assertRaisesRegex(ValueError,'موقوف'):
            self.check_lines([dict(item_id=2,unit_id=1),dict(item_id=3,unit_id=1)],cursor)
        self.assertTrue(cursor.closed)

    def test_missing_unit(self):
        with self.assertRaisesRegex(ValueError,'وحدة القياس'):
            self.check_lines([dict(item_id=1,unit_id=3)],FakeCursor(missing=[3]))

    def test_existing_unit_must_belong_to_each_item(self):
        for links in ({1: [1], 2: [2]}, {1: [1]}):
            cursor = FakeCursor(links=links)
            with self.subTest(links=links), self.assertRaisesRegex(ValueError, 'رابط نشط'):
                self.check_lines([dict(item_id=i, unit_id=1) for i in (1, 2)], cursor)
            self.assertTrue(cursor.closed)
            self.assertEqual(len(cursor.calls), 2)
