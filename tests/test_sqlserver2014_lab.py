"""Windows Lab SQL Server 2014 (Compat 120) Live Verification Suite.
Skipped automatically when LIVE_SQLSERVER_LAB=1 is not set (e.g., Linux sandbox).
Run in Windows Lab via: acceptance\\run_sqlserver2014_lab.ps1
"""
from __future__ import annotations

import os
import unittest


@unittest.skipUnless(
    os.environ.get("LIVE_SQLSERVER_LAB") == "1",
    "PENDING: يتطلب تشغيله في مختبر Windows مع SQL Server 2014 الفعلي (توافق 120).",
)
class TestSqlServer2014LiveLab(unittest.TestCase):
    def test_01_engine_version_compat_120_and_migrations(self):
        import pyodbc  # type: ignore
        from app.config import load_settings
        from app.db_bootstrap import upgrade_database

        settings = load_settings()
        with pyodbc.connect(settings.sql.build_connection_string(), autocommit=True) as conn:
            cur = conn.cursor()
            cur.execute("SELECT @@VERSION, compatibility_level FROM sys.databases WHERE name = DB_NAME();")
            ver, compat = cur.fetchone()
            self.assertEqual(int(compat), 120, f"Expected compat 120, got {compat} ({ver})")

        # Idempotent double upgrade check
        r1 = upgrade_database(settings)
        r2 = upgrade_database(settings)
        self.assertTrue(r1.get("ok"))
        self.assertTrue(r2.get("ok"))

        with pyodbc.connect(settings.sql.build_connection_string(), autocommit=True) as conn:
            cur = conn.cursor()
            cur.execute("SELECT ScriptName FROM dbo.SchemaMigrations ORDER BY ScriptName;")
            scripts = [str(r[0]) for r in cur.fetchall()]
            self.assertIn("024_v1901_Patch.sql", scripts)


if __name__ == "__main__":
    unittest.main()
