"""Focused checks: maintenance connection isolation, not live SQL evidence."""
import sys
import unittest
from unittest.mock import Mock, patch
from app.config import AppSettings, SqlServerConfig
from app.db import SqlServerDataStore

class MaintenanceConnectionTests(unittest.TestCase):
    def test_master_connection_is_separate_and_autocommit(self):
        driver = Mock()
        driver.drivers.return_value = ['ODBC Driver 18 for SQL Server']
        cfg = AppSettings(mode='sqlserver', sql=SqlServerConfig(database='SyntheticLab'))
        with patch.dict(sys.modules, {'pyodbc': driver}):
            store = SqlServerDataStore(cfg)
            with store._connect_maintenance():
                pass
            with store._connect():
                pass
        maintenance, application = driver.connect.call_args_list
        self.assertIn('DATABASE=master;', maintenance.args[0])
        self.assertEqual(maintenance.kwargs, {'autocommit': True})
        self.assertIn('DATABASE=SyntheticLab;', application.args[0])
        self.assertEqual(application.kwargs, {'autocommit': False})
        self.assertEqual(driver.connect.return_value.close.call_count, 2)

    def test_maintenance_rejected_during_posting(self):
        driver = Mock()
        with patch.dict(sys.modules, {'pyodbc': driver}):
            store = SqlServerDataStore(AppSettings(mode='sqlserver'))
            with patch('app.db.active', return_value=object()):
                with self.assertRaisesRegex(RuntimeError, 'posting transaction'):
                    store._connect_maintenance()
        driver.connect.assert_not_called()
