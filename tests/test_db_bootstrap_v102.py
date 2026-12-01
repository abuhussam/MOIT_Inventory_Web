import unittest
from pathlib import Path
from app.config import AppSettings, SqlServerConfig
from app.db_bootstrap import BASE_INSTALL, MIGRATIONS, ensure_database_initialized, split_sql_batches


class _FakeCursor:
    def __init__(self, db_exists: bool, users_exists: bool):
        self.db_exists = db_exists
        self.users_exists = users_exists
        self.executed = []
        self._last = None
        self.ledger = list(MIGRATIONS) if db_exists else []
        self.checksums = {}
        self.has_hashes = db_exists
        self.select_hashes = False

    def fetchall(self):
        return [(name,self.checksums.get(name)) for name in self.ledger] if self.select_hashes else [(name,) for name in self.ledger]

    def execute(self, sql, params=None):
        self.executed.append((sql.strip()[:80], params))
        if "SELECT DB_ID" in sql:
            self._last = (7,) if self.db_exists else (None,)
        elif "CREATE DATABASE" in sql:
            self.users_exists = True
        elif sql.startswith("SELECT COL_LENGTH(N'dbo.SchemaMigrations'"):
            self._last = (64 if self.has_hashes else None,)
        elif sql.startswith("SELECT ScriptName"):
            self.select_hashes = "ScriptChecksum" in sql
        elif sql.startswith("UPDATE dbo.SchemaMigrations SET ScriptChecksum"):
            self.checksums[params[1]] = params[0]
        elif "ALTER TABLE dbo.SchemaMigrations ADD ScriptChecksum" in sql:
            self.has_hashes = True
        elif sql.startswith("INSERT INTO dbo.SchemaMigrations"):
            self.ledger.append(params[0])
        elif "OBJECT_ID(N'dbo.Users'" in sql:
            self._last = (99,) if self.users_exists else (None,)
        else:
            self._last = None

    def fetchone(self):
        return self._last

    def nextset(self):
        return False


class _FakeConn:
    def __init__(self, db_exists: bool, users_exists: bool):
        self.cur = _FakeCursor(db_exists, users_exists)
        self.closed = False

    def cursor(self):
        return self.cur

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        self.closed = True


class _FakePyodbc:
    def __init__(self, db_exists: bool, users_exists: bool):
        self.db_exists = db_exists
        self.users_exists = users_exists
        self.last_conn = None
        self.last_cs = None

    def connect(self, cs, autocommit=False):
        self.last_cs = cs
        self.last_conn = _FakeConn(self.db_exists, self.users_exists)
        return self.last_conn


class TestDbBootstrapV102(unittest.TestCase):
    def setUp(self):
        self.sql_dir = Path(__file__).resolve().parent.parent / "sql"

    def test_split_sql_batches_all_five_scripts(self):
        for name in [
            "001_FullInstall_Final.sql",
            "002_UpgradeExistingDatabase_Final.sql",
            "003_AdminAndPermissions_Final.sql",
            "004_PerformanceIndexes_Turbo.sql",
            "005_ResetToCleanProduction_EmptyData.sql",
            "006_AccountingCore.sql",
            "007_GeneralLedger.sql",
            "008_TreasuryCheques.sql",
            "009_PurchasingCosting.sql",
            "010_SalesCustomers.sql",
            "011_FinancialReports.sql",
            "012_FiscalClosing.sql",
            "013_ExecutiveKPIs.sql",
            "014_AdvancedGroupsPostingProfiles.sql",
            "015_IntradayFxAndPeriodControls.sql",
        ]:
            txt = (self.sql_dir / name).read_text(encoding="utf-8-sig")
            batches = split_sql_batches(txt, target_db="CustomInvDB")
            self.assertGreater(len(batches), 0, f"Empty batches for {name}")
            for b in batches:
                self.assertNotIn("[LocalInventoryDB]", b, f"DB rename missed in {name}")
                self.assertNotIn("N'LocalInventoryDB'", b, f"DB rename missed in {name}")

    def test_fresh_clean_sql_server_auto_initializes_all_scripts(self):
        fake = _FakePyodbc(db_exists=False, users_exists=False)
        cfg = AppSettings(mode="sqlserver", sql=SqlServerConfig(database="LocalInventoryDB"))
        res = ensure_database_initialized(cfg, sql_dir=self.sql_dir, pyodbc_mod=fake, install=True)
        self.assertEqual(res["status"], "initialized_fresh")
        self.assertEqual(res["scripts"], list(BASE_INSTALL + MIGRATIONS))
        self.assertFalse(any(name.startswith("005") for name in res["scripts"]))
        self.assertGreater(res["batches"], 100)
        self.assertTrue(fake.last_conn.closed)

    def test_hash_mismatch_rejects_read_only_startup(self):
        from unittest.mock import Mock
        driver = Mock()
        conn = _FakeConn(True, True)
        driver.connect.return_value = conn
        conn.cur.checksums[MIGRATIONS[0]] = "0" * 64
        with self.assertRaisesRegex(RuntimeError, "بصمة"):
            ensure_database_initialized(AppSettings(mode="sqlserver"),sql_dir=self.sql_dir,pyodbc_mod=driver)
        self.assertFalse(any(q.startswith(("UPDATE", "INSERT", "ALTER", "CREATE")) for q,_ in conn.cur.executed))

    def test_fresh_hashes_cover_exact_executed_bytes(self):
        import hashlib
        fake = _FakePyodbc(False, False)
        res = ensure_database_initialized(AppSettings(mode="sqlserver"),sql_dir=self.sql_dir,pyodbc_mod=fake,install=True)
        self.assertEqual(res["legacy_unverified"], [])
        self.assertEqual(fake.last_conn.cur.checksums, {n:hashlib.sha256((self.sql_dir/n).read_bytes()).hexdigest() for n in MIGRATIONS})

    def test_existing_database_is_never_wiped_or_modified(self):
        fake = _FakePyodbc(db_exists=True, users_exists=True)
        cfg = AppSettings(mode="sqlserver", sql=SqlServerConfig(database="LocalInventoryDB"))
        res = ensure_database_initialized(cfg, sql_dir=self.sql_dir, pyodbc_mod=fake)
        self.assertEqual(res["status"], "already_initialized")
        self.assertTrue(all(q.startswith(("SELECT", "USE", "-- Read-only")) for q, _ in fake.last_conn.cur.executed))
        self.assertTrue(fake.last_conn.closed)


if __name__ == "__main__":
    unittest.main()
