"""Phase 1 release boundaries: fault handling, session isolation and real HTTP contracts."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from app.backup_store import BackupRestoreService
from app.config import AppSettings, SecurityStateStore
from app.db_bootstrap import ensure_database_initialized, MIGRATIONS
from app.main import create_app
from test_db_bootstrap_v102 import _FakePyodbc, _FakeCursor


class StartupTests(unittest.TestCase):
    cfg = AppSettings(mode="sqlserver")

    def test_partial_database_rejected_before_upgrade_ddl(self):
        driver = _FakePyodbc(True, False)
        with self.assertRaisesRegex(RuntimeError, "غير مكتمل"):
            ensure_database_initialized(self.cfg, pyodbc_mod=driver, auto_migrate=True)
        self.assertFalse(any(q.startswith(("CREATE", "INSERT", "ALTER", "DELETE")) for q, _ in driver.last_conn.cur.executed))

    def test_install_rejects_existing_database(self):
        driver = _FakePyodbc(True, True)
        with self.assertRaisesRegex(RuntimeError, "موجودة"):
            ensure_database_initialized(self.cfg, pyodbc_mod=driver, install=True)
        self.assertFalse(any(q.startswith("CREATE") for q, _ in driver.last_conn.cur.executed))

    def test_missing_database_never_created_by_check_or_upgrade(self):
        for upgrade in (True, False):
            driver = _FakePyodbc(False, False)
            with self.assertRaisesRegex(RuntimeError, "غير موجودة"):
                ensure_database_initialized(self.cfg, pyodbc_mod=driver, auto_migrate=upgrade)
            self.assertFalse(any(q.startswith("CREATE") for q, _ in driver.last_conn.cur.executed))

    def test_failed_migration_rolls_back_and_never_claims_success(self):
        driver = Mock()
        conn = driver.connect.return_value
        cur = _FakeCursor(True, True)
        cur.ledger = [name for name in MIGRATIONS if not name.startswith("016_")]
        execute = cur.execute
        def fail(query, params=None):
            if query.startswith("-- Read-only"):
                raise RuntimeError("injected schema fault")
            return execute(query, params)
        cur.execute = fail
        conn.cursor.return_value = cur
        with self.assertRaisesRegex(RuntimeError, "016"):
            ensure_database_initialized(self.cfg, pyodbc_mod=driver, auto_migrate=True)
        conn.rollback.assert_called_once()
        conn.commit.assert_not_called()
        conn.close.assert_called_once()
        self.assertNotIn("016_StartupSchemaCheck.sql", cur.ledger)

    def test_repeated_upgrade_preserves_ledger(self):
        driver = Mock()
        cur = _FakeCursor(True, True)
        cur.ledger = []
        driver.connect.return_value.cursor.return_value = cur
        first = ensure_database_initialized(self.cfg, pyodbc_mod=driver, auto_migrate=True)
        second = ensure_database_initialized(self.cfg, pyodbc_mod=driver, auto_migrate=True)
        self.assertEqual(first["applied_migrations"], list(MIGRATIONS))
        self.assertEqual(second["applied_migrations"], [])
        self.assertEqual(cur.ledger, list(MIGRATIONS))

    def test_failure_blocks_api_including_financial_writes(self):
        with patch("app.main.ensure_database_initialized", side_effect=RuntimeError("schema")), TestClient(create_app(self.cfg)) as c:
            self.assertEqual(c.get("/api/health").status_code, 503)
            for method, url in [("post", "/api/gl/journals"), ("post", "/api/sales/invoices"),
                                ("put","/api/accounting/posting-window"), ("delete","/api/archive/documents/1")]:
                self.assertEqual(c.request(method, url).status_code, 503)

    def test_restore_failure_attempts_multi_user_and_closes(self):
        store = Mock()
        conn = store._connect_maintenance.return_value
        cur = conn.cursor.return_value
        def execute(query, *args):
            if query.startswith("RESTORE DATABASE"):
                raise RuntimeError("restore fault")
        cur.execute.side_effect = execute
        # Restore is reached only after validating the approved backup media.
        cur.fetchone.return_value = ("12.0.6024.0",)
        cur.description = [(n,) for n in ("DatabaseName", "BackupType", "Position", "HasBackupChecksums", "IsDamaged", "SoftwareVersionMajor")]
        cur.fetchall.side_effect = [[(self.cfg.sql.database, 1, 1, True, False, 12)], [("data",)]]
        cur.nextset.return_value = False
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/"test.bak"
            path.touch()
            service = BackupRestoreService(self.cfg, store)
            service.backup_dir = Path(td)
            with self.assertRaisesRegex(RuntimeError, "restore fault"):
                service.restore_backup(str(path), "RESTORE", 1)
        self.assertIn("MULTI_USER", cur.execute.call_args.args[0])
        conn.close.assert_called_once()
        store.write_audit_log.assert_not_called()


class FileGrantTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(AppSettings(mode="demo"))
        self.c = TestClient(self.app)
        self.addCleanup(self.c.close)
        self.login(self.c)
        self.url = "/api/archive/files/1"
        self.pw = "PhaseOneTest19"
        self.set_password(self.pw)

    def login(self, client):
        self.assertEqual(client.post("/api/auth/login", json={"username":"admin","password":"Admin@2026"}).status_code,200)

    def set_password(self, value):
        self.assertEqual(self.c.put("/api/archive/documents/1/password", json={"password":value}).status_code,200)

    def unlock(self):
        res = self.c.post(self.url+"/unlock",json={"password":self.pw})
        self.assertEqual(res.status_code,200)
        self.assertEqual(res.json(),{"ok":True})
        self.assertIn("HttpOnly", res.headers["set-cookie"])
        self.assertIn("SameSite=strict", res.headers["set-cookie"])
        return self.c.cookies.get("archive_grant")

    def test_file_stream_contract_and_no_password_in_url(self):
        self.assertEqual(self.c.get(self.url,params={"password":self.pw}).status_code,400)
        self.unlock()
        r = self.c.get(self.url)
        self.assertEqual(r.status_code,200)
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertIn("no-store", r.headers["cache-control"])

    def test_grant_expires_server_side(self):
        self.unlock()
        with patch("app.routes_archive.time") as clock:
            clock.time.return_value=time.time()+121
            self.assertEqual(self.c.get(self.url).status_code,400)

    def test_grant_bound_to_session_even_same_user(self):
        grant=self.unlock()
        with TestClient(self.app) as other:
            self.login(other)
            other.cookies.set("archive_grant",grant,path=self.url)
            self.assertEqual(other.get(self.url).status_code,400)

    def test_lock_change_revokes_existing_file_grant(self):
        self.unlock()
        self.set_password("SecondTestPwd")
        self.assertEqual(self.c.get(self.url).status_code,400)

    def test_grant_bound_to_file(self):
        grant=self.unlock()
        doc=self.app.state.archive_svc.store.archive_files[0].copy()
        doc["file_id"]=9001
        self.app.state.archive_svc.store.archive_files.append(doc)
        self.c.cookies.set("archive_grant",grant,path="/api/archive/files/9001")
        self.assertEqual(self.c.get("/api/archive/files/9001").status_code,400)

    def test_secret_independent_per_install_and_persistent(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/"state.json"
            a = SecurityStateStore(path)
            b = SecurityStateStore(Path(td)/"other.json")
            self.assertNotEqual(a.signing_secret,b.signing_secret)
            self.assertEqual(a.signing_secret,SecurityStateStore(path).signing_secret)
            a.rotate_signing_secret()
            self.assertEqual(a.signing_secret,SecurityStateStore(path).signing_secret)


class RuntimeStateTests(unittest.TestCase):
    def test_concurrent_initialization_and_revocation(self):
        from concurrent.futures import ThreadPoolExecutor
        with tempfile.TemporaryDirectory() as td, ThreadPoolExecutor(8) as pool:
            path = Path(td)/"state.json"
            stores = list(pool.map(lambda _: SecurityStateStore(path), range(16)))
            self.assertEqual(len({s.signing_secret for s in stores}), 1)
            versions = list(pool.map(lambda s: s.bump_token_version(7), stores))
            self.assertEqual(sorted(versions), list(range(2,18)))
            stores[0].rotate_signing_secret()
            self.assertEqual(stores[1].signing_secret, stores[0].signing_secret)

    def test_scanner_outputs_treat_values_as_text(self):
        root = Path(__file__).resolve().parents[1]/"static/js"
        src = (root/"camera-scanner.js").read_text()
        self.assertIn('resCard.textContent', src)
        self.assertNotIn('resCard.innerHTML',src)
        self.assertNotIn('result.html',src)
        self.assertNotIn('${h.code}',src)
        self.assertNotIn('${h.label}',src)
        self.assertIn(".textContent = history[index].code",src)
        self.assertIn(".textContent = history[index].label",src)
