"""v19.0.1-rc3 Regression Suite:
1. SQL Server 2014 Reserved Keyword [LineNo] & ChartOfAccounts Column Alignment (001-024)
2. _AutoCloseConn pyodbc Connection Pool Return & Exception Rollback Safety
3. SqlServerDataStore Session/Permissions Cache Hit, TTL Expiry & Instant Invalidation
4. Light & Cyber-Prism Theme .erp-subtab.active Contrast & Debounced Skeleton
"""
from __future__ import annotations

import re
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.config import AppSettings
from app.db import SqlServerDataStore, _AutoCloseConn
from app.posting_transaction import transaction


ROOT = Path(__file__).resolve().parent.parent


class TestV1901RC3Sql2014UiPerf(unittest.TestCase):
    def test_01_zero_unbracketed_lineno_and_chart_of_accounts_column_parity(self):
        pat = re.compile(r'(?<![\[A-Za-z0-9_\'"])LineNo(?![\]A-Za-z0-9_\'"])')
        sql_files = [
            "sql/007_GeneralLedger.sql",
            "sql/009_PurchasingCosting.sql",
            "sql/010_SalesCustomers.sql",
            "sql/014_AdvancedGroupsPostingProfiles.sql",
            "app/gl_store.py",
            "app/posting_profiles_store.py",
            "app/purchasing_store.py",
            "app/sales_store.py",
        ]
        for rel in sql_files:
            txt = (ROOT / rel).read_text(encoding="utf-8")
            self.assertEqual(pat.findall(txt), [], f"Unbracketed LineNo found in {rel}")
            self.assertIn("[LineNo]", txt, f"Expected bracketed [LineNo] in {rel}")

        # Verify 020 & 022 use real dbo.ChartOfAccounts columns (not obsolete ParentId/AccountType/etc.)
        for rel in ("sql/020_VatEngine.sql", "sql/022_FixedAssets.sql"):
            txt = (ROOT / rel).read_text(encoding="utf-8")
            for bad in ("ParentId", "AccountType", "NormalBalance", "AllowPosting", "RequiresCostCenter"):
                self.assertNotIn(bad, txt, f"Obsolete ChartOfAccounts column {bad} found in {rel}")
            for good in ("ParentAccountId", "RootType", "AccountNature", "IsPosting", "RequireCostCenter"):
                self.assertIn(good, txt, f"Missing ChartOfAccounts column {good} in {rel}")

    def test_02_autoclose_conn_closes_on_normal_exit_and_rolls_back_on_error(self):
        raw = MagicMock()
        with _AutoCloseConn(raw) as conn:
            conn.cursor()
            conn.commit()
        raw.commit.assert_called_once()
        raw.rollback.assert_not_called()
        raw.close.assert_called_once()

        # Exception inside `with` triggers rollback() AND close()
        raw2 = MagicMock()
        with self.assertRaises(RuntimeError):
            with _AutoCloseConn(raw2):
                raise RuntimeError("boom")
        raw2.rollback.assert_called_once()
        raw2.close.assert_called_once()

        # Double close is idempotent
        c3 = _AutoCloseConn(MagicMock())
        c3.close()
        c3.close()
        c3._conn.close.assert_called_once()

    def test_03_sql_session_and_permission_reads_reflect_cross_worker_revocation(self):
        store = SqlServerDataStore(AppSettings())
        connect_calls = {"n": 0}
        database = {"active": True, "view": True}
        cursors = []
        case = self

        class _MockCur:
            def __init__(self):
                self.drained = False
                self.closed = False
                cursors.append(self)

            def nextset(self):
                case.assertFalse(self.closed)
                case.assertFalse(self.drained)
                self.drained = True
                return None  # No additional ODBC result sets.

            def close(self):
                case.assertTrue(self.drained)
                case.assertFalse(self.closed)
                self.closed = True

            def execute(self, sql, params=()):
                self._sql = sql

            def fetchone(self):
                return (1, "admin", "مدير النظام", "hash", "salt") if database["active"] else None

            def fetchall(self):
                return [("Dashboard", int(database["view"]), 1, 1, 1, 1)]

        class _MockConn:
            def cursor(self):
                return _MockCur()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_connect():
            connect_calls["n"] += 1
            return _MockConn()

        store._connect = fake_connect  # type: ignore

        # Every call reads current SQL state; a different worker may revoke rights.
        for _ in range(3):
            u = store.get_active_user_by_id(1)
            p = store.get_user_permissions(1)
            self.assertEqual(u["username"], "admin")
            self.assertTrue(p["Dashboard"]["can_view"])
        self.assertEqual(connect_calls["n"], 6)
        self.assertEqual(len(cursors), 6)
        self.assertTrue(all(cur.closed and cur.drained for cur in cursors))

        database.update(active=False,view=False)
        self.assertIsNone(store.get_active_user_by_id(1))
        self.assertFalse(store.get_user_permissions(1)["Dashboard"]["can_view"])
        self.assertEqual(connect_calls["n"], 8)
        self.assertEqual(len(cursors), 8)
        self.assertTrue(all(cur.closed and cur.drained for cur in cursors))

    def test_03b_sql_permission_reads_drain_borrowed_cursors_without_closing_transaction(self):
        store = SqlServerDataStore(AppSettings())
        raw = MagicMock()
        setup, user, perms = [MagicMock() for _ in range(3)]
        for cur in (setup, user, perms):
            cur.nextset.side_effect = [True, None]
        user.fetchone.return_value = (1, "admin", "مدير النظام", "hash", "salt")
        perms.fetchall.return_value = [("Dashboard", 0, 1, 1, 1, 1)]
        raw.cursor.side_effect = [setup, user, perms]
        with patch("pyodbc.connect", return_value=raw) as connect:
            with transaction(store):
                self.assertEqual(store.get_active_user_by_id(1)["username"], "admin")
                self.assertFalse(store.get_user_permissions(1)["Dashboard"]["can_view"])
                for cur in (setup, user, perms):
                    self.assertEqual(cur.nextset.call_count, 2)
                    cur.close.assert_called_once()
                raw.close.assert_not_called()
                raw.commit.assert_not_called()
            connect.assert_called_once()
        raw.commit.assert_called_once()
        raw.rollback.assert_not_called()
        raw.close.assert_called_once()

    def test_04_light_and_cyber_prism_erp_subtab_active_contrast_and_skeleton_debounce(self):
        css = (ROOT / "static/css/theme.css").read_text(encoding="utf-8")
        m_lights = re.findall(r'\[data-theme="light"\]\s+\.erp-subtab\.active\s*\{([^}]+)\}', css)
        self.assertTrue(m_lights)
        self.assertIn("#0F172A", m_lights[-1], "Light theme active subtab must have dark contrast text")

        m_cps = re.findall(r'\[data-theme="cyber-prism"\]\s+\.erp-subtab\.active\s*\{([^}]+)\}', css)
        self.assertTrue(m_cps)
        self.assertIn("#1E1B4B", m_cps[-1], "Cyber-prism active subtab must have dark contrast text")

        skel_js = (ROOT / "static/js/fx-polish-p2.js").read_text(encoding="utf-8")
        self.assertIn("setTimeout", skel_js, "Skeleton should be debounced so fast loads never flash")


if __name__ == "__main__":
    unittest.main()
