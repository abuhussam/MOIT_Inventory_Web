import unittest
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace

from app.fin_reports_store import FinancialReportsService


class AgingPrecisionTests(unittest.TestCase):
    def test_sql_aging_keeps_settlement_and_return_at_four_places(self):
        class Cursor:
            def execute(self, sql, params):
                self.sql = sql
                self.params = params
                return self

            def __iter__(self):
                return iter([(1, "P1", "Party", "2026-01-01", "2026-01-01",
                              Decimal("1.0000"), Decimal("0.0001"),
                              Decimal("0.0001"), Decimal("0.0001"), Decimal("0.0001"))])

        cursor = Cursor()

        @contextmanager
        def connect():
            yield SimpleNamespace(cursor=lambda: cursor)

        service = FinancialReportsService(SimpleNamespace(_connect=connect), None, None, None, None)
        for party in ("CUSTOMERS", "SUPPLIERS"):
            report = service.get_aging_report(party, "2026-01-31")
            self.assertEqual(Decimal(str(report["totals"]["total"])), Decimal("0.9998"))
            self.assertNotIn("ISNULL(A.PaidAt,0)+ISNULL(RT.RetAt,0)", cursor.sql)
