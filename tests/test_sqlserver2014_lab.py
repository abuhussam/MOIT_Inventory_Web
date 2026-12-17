"""Opt-in Windows SQL Server 2014 Express acceptance on a fresh synthetic DB only."""
import os
import unittest


@unittest.skipUnless(
    os.environ.get("LIVE_SQLSERVER_LAB") == "1",
    "PENDING: يتطلب تشغيله في مختبر Windows مع SQL Server 2014 الفعلي (توافق 120).",
)
class TestSqlServer2014LiveLab(unittest.TestCase):
    def test_01_engine_version_compat_120_and_migrations(self):
        from contextlib import closing
        from dataclasses import replace
        from uuid import uuid4
        import pyodbc
        from app.db_bootstrap import ensure_database_initialized, MIGRATIONS
        from acceptance.lab_settings import lab_config, verify_engine

        self.assertEqual(os.name, "nt")
        self.assertEqual(os.environ.get("MOIT_SQL_LAB_KIND"), "windows2014")
        server=os.environ["MOIT_LAB_SERVER"]
        self.assertTrue(server and not any(c in server for c in ";{}\r\n"))
        cfg=lab_config(server,"ERP_P23_LAB_"+uuid4().hex[:12])
        self.assertEqual(cfg.sql.resolve_driver(),"ODBC Driver 17 for SQL Server")
        def connect(sql):
            return closing(pyodbc.connect(sql.build_connection_string(),autocommit=True))
        with connect(replace(cfg.sql,database="master")) as db:
            verify_engine(db)
        created=ensure_database_initialized(cfg,install=True)
        self.assertEqual(created["status"],"initialized_fresh")
        with connect(cfg.sql) as db:
            verify_engine(db,database=True)
        for _ in range(2):
            result=ensure_database_initialized(cfg,auto_migrate=True)
            self.assertEqual(result["applied_migrations"],[])
            self.assertEqual(result["verified_migrations"],sorted(MIGRATIONS))
        with connect(cfg.sql) as db:
            rows=db.cursor().execute("SELECT ScriptName FROM dbo.SchemaMigrations ORDER BY ScriptName").fetchall()
            scripts=[str(row[0]) for row in rows]
            self.assertIn("024_v1901_Patch.sql",scripts)
            self.assertEqual(scripts,sorted(MIGRATIONS))


if __name__ == "__main__":
    unittest.main()
