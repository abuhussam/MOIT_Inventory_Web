"""ODBC cursor lifecycle regressions; driver simulation, not actual SQL acceptance."""
import unittest
from unittest.mock import Mock
from app.ops_store import OperationsService
from app.posting_transaction import finish_sql_cursor

class CursorLifecycleTests(unittest.TestCase):
    def test_drain_all_sets_and_close(self):
        cursor=Mock()
        cursor.nextset.side_effect=[True,True,None]
        finish_sql_cursor(cursor)
        self.assertEqual(cursor.nextset.call_count,3)
        cursor.close.assert_called_once()

    def test_deferred_driver_failure_is_not_hidden(self):
        cursor=Mock()
        cursor.nextset.side_effect=RuntimeError('deferred server error')
        with self.assertRaisesRegex(RuntimeError,'deferred server error'):
            finish_sql_cursor(cursor)
        cursor.close.assert_called_once()

    def operation(self, *, error=False):
        store=Mock()
        service=OperationsService(store,None)
        service._validate_operational_store=Mock()
        service._validate_lines_referential_integrity=Mock()
        conn=Mock(); cur=Mock(); scope_cur=Mock()
        # Real new preflight uses its own cursor; both must close before audit.
        conn.cursor.side_effect=[cur,scope_cur]
        scope_cur.fetchall.return_value=[]
        scope_cur.nextset.return_value=None
        cur.fetchone.return_value=(123,)
        cur.nextset.side_effect=RuntimeError('late driver error') if error else [True,None]
        def verify_closed(*args,**kwargs):
            cur.close.assert_called_once()
            scope_cur.close.assert_called_once()
            self.assertIs(kwargs['conn'],conn)
        store.write_audit_log.side_effect=verify_closed
        payload={'trans_type':'IN','to_store_id':2,'trans_date':'2026-01-01',
                 'lines':[{'item_id':1,'unit_id':1,'quantity':2}]}
        if error:
            with self.assertRaisesRegex(RuntimeError,'late driver error'):
                OperationsService.save_transaction.__wrapped__(service,payload,1,conn)
            store.write_audit_log.assert_not_called()
        else:
            out=OperationsService.save_transaction.__wrapped__(service,payload,1,conn)
            self.assertEqual(out['trans_id'],123)
            store.write_audit_log.assert_called_once()
        conn.commit.assert_not_called()
        conn.close.assert_not_called()

    def test_stock_cursor_closed_before_audit_on_same_transaction(self):
        self.operation()

    def test_stock_deferred_error_prevents_audit(self):
        self.operation(error=True)
