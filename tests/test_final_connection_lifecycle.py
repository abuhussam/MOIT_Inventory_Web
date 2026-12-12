import gc
import sqlite3
import unittest
import weakref
from unittest.mock import Mock, patch
from app.login_guard import LoginGuard
from app.audit_jobs import AuditJobs


class ConnectionLifecycleTests(unittest.TestCase):
    def test_demo_guard_releases_sqlite_handle_on_collection(self):
        guard = LoginGuard()
        conn = guard.memory
        self.assertIsNotNone(guard.begin('operator', 'localhost'))
        ref = weakref.ref(guard)
        del guard
        gc.collect()
        self.assertIsNone(ref())
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute('SELECT 1')

    def test_audit_connection_closes_if_pragma_fails(self):
        jobs = object.__new__(AuditJobs)
        jobs.path = 'unused.sqlite3'
        db = Mock()
        db.execute.side_effect = sqlite3.OperationalError('synthetic failure')
        with patch('app.audit_jobs.sqlite3.connect', return_value=db):
            with self.assertRaises(sqlite3.OperationalError):
                jobs.connect()
        db.close.assert_called_once_with()
