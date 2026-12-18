"""Prevent regression of ODBC prepared-batch local temp table scope.

The real ODBC integration is independently exercised by sql_financial_lab.py.
This focused contract checks the single-batch lifetime, not SQL execution.
"""
import unittest
from contextlib import nullcontext
from decimal import Decimal
from unittest.mock import Mock
from app.reports_store import ReportsService


class MovementScopeTests(unittest.TestCase):
    def make_service(self, fail_population=False):
        cur=Mock()
        conn=Mock()
        conn.cursor.return_value=cur
        store=Mock()
        store._connect.return_value=nullcontext(conn)
        master=Mock()
        master.list_item_units.return_value=[]
        svc=ReportsService(store,master,Mock())
        def execute(sql,params):
            normalized=" ".join(sql.split()).upper()
            self.assertNotIn("#MOVEMENT",normalized)
            self.assertIn("DECLARE @MOVEMENTBASE TABLE",normalized)
            self.assertIn("DECLARE @MOVEMENTPAGE TABLE",normalized)
            self.assertIn("INSERT INTO @MOVEMENTBASE",normalized)
            self.assertIn("INSERT INTO @MOVEMENTPAGE",normalized)
            self.assertIn("LEFT JOIN @MOVEMENTPAGE",normalized)
            self.assertEqual(normalized.count("?"),len(params))
            if fail_population:
                raise RuntimeError("simulated population failure")
            return cur
        cur.execute.side_effect=execute
        cur.nextset.return_value=None
        cur.fetchall.return_value=[(None,)*12+(0,Decimal("1.125"),Decimal("1.125"))]
        return svc,conn,cur

    def test_two_requests_on_same_session_clean_up(self):
        svc,conn,cur=self.make_service()
        for n in (1,2):
            result=svc.report_item_movement(1,"2026-01-01","2026-01-02",page=n,page_size=25)
            self.assertEqual(result["opening_balance"],1.125)
            self.assertEqual(result["closing_balance"],1.125)
            self.assertEqual(result["rows"],[])
            self.assertEqual(cur.execute.call_args.args[1][-2:],((n-1)*25,25))
            self.assertEqual(cur.execute.call_count,n)
            self.assertEqual(cur.close.call_count,n)

    def test_population_failure_cleans_up_and_propagates(self):
        svc,conn,cur=self.make_service(fail_population=True)
        with self.assertRaisesRegex(RuntimeError,"simulated population failure"):
            svc.report_item_movement(1,"2026-01-01","2026-01-02")
        self.assertEqual(cur.execute.call_count,1)
        cur.close.assert_called_once()

    def test_reference_and_export_do_not_depend_on_cross_batch_temp_tables(self):
        for size in (None,25):
            svc,_,cur=self.make_service()
            cur.execute.side_effect=None
            cur.nextset.return_value=None
            cur.fetchall.return_value=[(None,)*12+(0,Decimal("1.125"),Decimal("1.125"))]
            result=svc.report_item_movement(2,"2026-01-01","2026-01-02",page=2,page_size=size,_reference=True)
            sql,params=cur.execute.call_args.args
            self.assertEqual(cur.execute.call_count,1)
            self.assertIn("DECLARE @ReportMovement TABLE",sql)
            self.assertIn("EXEC dbo.usp_Report_ItemMovementWithOpeningBalance",sql)
            self.assertNotIn("#ReportMovement",sql)
            self.assertEqual(params,(2,None,"2026-01-01","2026-01-02")+(() if size is None else (25,50)))
            self.assertEqual(result['closing_balance'],1.125)
            cur.close.assert_called_once()

    def test_export_propagates_delayed_errors_instead_of_returning_partial_rows(self):
        svc,_,cur=self.make_service()
        cur.execute.side_effect=None
        cur.nextset.side_effect=[True,RuntimeError("deferred ODBC error")]
        with self.assertRaisesRegex(RuntimeError,"deferred ODBC"):
            svc.report_item_movement(1,"2026-01-01","2026-01-02",page_size=None)
        cur.close.assert_called_once()
