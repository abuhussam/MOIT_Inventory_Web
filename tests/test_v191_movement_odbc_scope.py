"""Prevent regression of ODBC prepared-batch local temp table scope.

The real ODBC integration is independently exercised by sql_financial_lab.py.
This focused contract models the session lifetime, not SQL execution.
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
        existing=set()
        def execute(sql,*args):
            normalized=" ".join(sql.split()).upper()
            if "CREATE TABLE #MOVEMENTBASE" in normalized:
                self.assertFalse(args,"temp creation must not use prepared parameters")
                self.assertIn("CREATE TABLE #MOVEMENTPAGE",normalized)
                self.assertFalse(existing,"previous request left temporary state")
                existing.update(("#MOVEMENTBASE","#MOVEMENTPAGE"))
            elif "DROP TABLE" in normalized:
                existing.clear()
            else:
                self.assertIn("#MOVEMENTBASE",existing)
                self.assertIn("#MOVEMENTPAGE",existing)
                self.assertNotIn("INTO #MOVEMENTBASE FROM",normalized)
                self.assertNotIn("INTO #MOVEMENTPAGE FROM",normalized)
                if fail_population and "INSERT INTO #MOVEMENTBASE" in normalized:
                    raise RuntimeError("simulated population failure")
            return cur
        cur.execute.side_effect=execute
        cur.fetchone.return_value=(0,Decimal("1.125"),Decimal("1.125"))
        cur.fetchall.return_value=[]
        return svc,existing,cur

    def test_two_requests_on_same_session_clean_up(self):
        svc,existing,cur=self.make_service()
        for _ in range(2):
            result=svc.report_item_movement(1,"2026-01-01","2026-01-02",page=1,page_size=25)
            self.assertEqual(result["opening_balance"],1.125)
            self.assertEqual(result["closing_balance"],1.125)
            self.assertEqual(result["rows"],[])
            self.assertFalse(existing)
        self.assertEqual(cur.execute.call_count,12)

    def test_population_failure_cleans_up_and_propagates(self):
        svc,existing,cur=self.make_service(fail_population=True)
        with self.assertRaisesRegex(RuntimeError,"simulated population failure"):
            svc.report_item_movement(1,"2026-01-01","2026-01-02")
        self.assertFalse(existing)
        self.assertEqual(cur.execute.call_count,3)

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
