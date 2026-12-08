import unittest
from decimal import Decimal
from types import SimpleNamespace
from app.fin_reports_store import FinancialReportsService


class ExactFinancialReports(unittest.TestCase):
    def setUp(self):
        accounts=[dict(account_id=i,account_code=str(i),account_name=str(i),root_type=kind,root_type_ar=kind,is_posting=True)
                  for i,kind in [(1,"ASSET"),(2,"EQUITY"),(3,"REVENUE"),(4,"EXPENSE")]]
        self.svc=FinancialReportsService(None,SimpleNamespace(list_accounts=lambda **kw:accounts),
                                         SimpleNamespace(get_settings=lambda:{}),None,None)
        self.lines=[]
        self.svc._fetch_posted_lines=lambda *args:self.lines

    def line(self,aid,dr,cr,date="2026-01-01"):
        self.lines.append(dict(journal_date=date,account_id=aid,debit_base=Decimal(dr),credit_base=Decimal(cr)))

    def test_balance_sheet_does_not_drop_smallest_amount(self):
        self.line(1,"0.0001","0")
        self.line(2,"0","0.0001")
        report=self.svc.get_balance_sheet("2026-01-01")
        self.assertTrue(report["is_balanced"])
        self.assertEqual(report["total_assets"],0.0001)
        self.assertEqual(report["total_equity"],0.0001)

    def test_cancellation_before_numeric_output_keeps_residual(self):
        self.line(1,"10000000000000.0001","0")
        self.line(1,"0","10000000000000")
        self.line(2,"0","0.0001")
        report=self.svc.get_balance_sheet("2026-01-01")
        self.assertEqual(report["total_assets"],0.0001)
        self.assertTrue(report["is_balanced"])

    def test_lossy_output_rejected_instead_of_rounded(self):
        self.line(1,"10000000000000.0001","0")
        self.line(2,"0","10000000000000.0001")
        with self.assertRaises(ValueError):
            self.svc.get_trial_balance("2026-01-01","2026-01-01")

    def test_small_income_visible_and_exact(self):
        self.line(3,"0","0.0003")
        self.line(4,"0.0001","0")
        self.assertEqual(self.svc.get_income_statement("2026-01-01","2026-01-01")["net_income"],0.0002)
