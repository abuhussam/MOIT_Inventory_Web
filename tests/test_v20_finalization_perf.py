"""Bounded cost retrieval, date-window contracts, treasury decimal aggregation."""
import unittest
from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import Mock
from app.fin_reports_store import FinancialReportsService
from app.purchasing_store import PurchasingService
from app.treasury_store import TreasuryService
from app.record_scope import movement_allowed, movement_predicate


class TestFinalization(unittest.TestCase):
    def test_batch_cost_queries_bounded_and_exact(self):
        class Cursor:
            def __init__(self):self.calls=[];self.ids=()
            def execute(self,sql,params):
                self.calls.append((sql,params));self.ids=params
            def fetchall(self):
                return [(i,D("1.123456"),D("2"),D("1"),D("1.1235")) for i in self.ids if i%2]
            def nextset(self):return None
            def close(self):pass
        class Connection:
            def __init__(self):self.c=Cursor()
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def cursor(self):return self.c
        conn=Connection()
        svc=SimpleNamespace(is_demo=False,store=SimpleNamespace(_connect=Mock(return_value=conn)),
            master=SimpleNamespace(list_items=lambda **kw:[{"item_id":i} for i in range(1,2002)]),
            get_item_cost=Mock(side_effect=AssertionError("N+1 fallback")))
        result=PurchasingService.list_item_costs(svc)
        self.assertEqual(len(result),2001)
        self.assertEqual([len(params) for sql,params in conn.c.calls],[1000,1000,1])
        self.assertEqual([sql.count("?") for sql,params in conn.c.calls],[1000,1000,1])
        svc.store._connect.assert_called_once()
        svc.get_item_cost.assert_not_called()
        self.assertEqual(result[0]["total_value_base"],1.1235)
        self.assertEqual(result[1]["total_value_base"],0.0)
        self.assertEqual(result[-1]["avg_cost_base"],1.123456)

    def test_report_query_window_preserves_opening_balance(self):
        accounts=[dict(account_id=1,account_code="1",account_name="cash",root_type="ASSET",root_type_ar="ASSET",is_posting=True),dict(account_id=2,account_code="2",account_name="equity",root_type="EQUITY",root_type_ar="EQUITY",is_posting=True)]
        svc=FinancialReportsService(None,SimpleNamespace(list_accounts=lambda **kw:accounts),SimpleNamespace(get_settings=lambda:{}),None,None)
        svc._fetch_posted_lines=Mock(return_value=[dict(journal_date="2025-12-31",account_id=1,debit_base=D(10),credit_base=D(0)),dict(journal_date="2025-12-31",account_id=2,debit_base=D(0),credit_base=D(10))])
        result=svc.get_trial_balance("2026-01-01","2026-01-31",branch_id=7)
        svc._fetch_posted_lines.assert_called_once_with(7,None,None,"2026-01-31")
        self.assertEqual(result["totals"]["opening_debit"],10)
        svc._fetch_posted_lines.reset_mock()
        svc.get_income_statement("2026-01-01","2026-01-31",branch_id=7)
        svc._fetch_posted_lines.assert_called_once_with(7,None,"2026-01-01","2026-01-31")
        svc._fetch_posted_lines.reset_mock()
        svc.get_balance_sheet("2026-01-31",branch_id=7)
        svc._fetch_posted_lines.assert_called_once_with(7,None,None,"2026-01-31")

    def test_treasury_decimal_ticks(self):
        svc=SimpleNamespace(list_cash_boxes=lambda **kw:[{"balance_base":1000000000000.0}]+[{"balance_base":0.0001}]*4,
            list_bank_accounts=lambda **kw:[],list_cheques=lambda:[])
        result=TreasuryService.get_summary(svc)
        self.assertEqual(D(str(result["total_cash_base"])),D("1000000000000.0004"))

    def test_movement_scope_requires_every_endpoint(self):
        for source,target,ok in ((None,2,True),(2,None,True),(2,3,False),(3,2,False),(None,None,False),(3,None,False),(2,2,True)):
            self.assertEqual(movement_allowed((2,),source,target),ok)
        self.assertEqual(movement_predicate(()),(" AND 1=0",()))
        self.assertEqual(movement_predicate(None),("",()))
        sql,args=movement_predicate((2,3))
        self.assertEqual(args,(2,3,2,3))
        self.assertEqual(sql.count("?"),4)
