"""Run only on a local, isolated SQL Server lab (both ODBC and SQL service see the backup path)."""
import argparse
import hashlib
import shutil
import tempfile
from dataclasses import replace
from contextlib import closing
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import AppSettings, SqlServerConfig, BASE_DIR
from app.db_bootstrap import BASE_INSTALL, MIGRATIONS, _execute_file, ensure_database_initialized
from app.db import SqlServerDataStore
from app.backup_store import BackupRestoreService
from acceptance.lab_settings import lab_config, verify_engine


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(server):
    import pyodbc
    pyodbc.pooling = False  # laboratory only: independent connections for each assertion
    # All destinations are generated here. No production database name is accepted.
    prefix = "ERP_P1_LAB_" + uuid4().hex[:12]
    def config(suffix):
        return lab_config(server, prefix+"_"+suffix)
    def connection(cfg, database):
        return closing(pyodbc.connect(replace(cfg.sql, database=database).build_connection_string(), autocommit=True))

    def module_hashes(cfg):
        with connection(cfg, cfg.sql.database) as db:
            rows = db.cursor().execute("""
                SELECT SCHEMA_NAME(o.schema_id), o.name, o.type, m.definition,
                       m.uses_ansi_nulls, m.uses_quoted_identifier
                FROM sys.objects o JOIN sys.sql_modules m ON o.object_id=m.object_id
                WHERE o.is_ms_shipped=0 ORDER BY 1,2,3""").fetchall()
        require(rows and all(r[3] for r in rows), "missing SQL definitions")
        return {tuple(r[:3]):hashlib.sha256(repr(tuple(r[3:])).encode()).hexdigest() for r in rows}

    fresh = config("Fresh")
    with connection(fresh, "master") as db:
        verify_engine(db)
    result = ensure_database_initialized(fresh, install=True)
    require(result["status"] == "initialized_fresh", "fresh install")
    reference_modules = module_hashes(fresh)
    verified = ensure_database_initialized(fresh)
    require(verified["verified_migrations"] == sorted(MIGRATIONS) and not verified["legacy_unverified"], "fresh migration digest status")
    with connection(fresh, fresh.sql.database) as db:
        ledger = {r[0]:str(r[1]).strip() for r in db.cursor().execute("SELECT ScriptName,ScriptChecksum FROM dbo.SchemaMigrations").fetchall()}
    require(ledger == {n:hashlib.sha256((BASE_DIR/"sql"/n).read_bytes()).hexdigest() for n in MIGRATIONS}, "stored hashes match source bytes")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)/"sql"
        shutil.copytree(BASE_DIR/"sql", folder)
        changed = folder/MIGRATIONS[0]
        changed.write_bytes(changed.read_bytes()+b"\n-- isolated tamper fixture\n")
        for upgrade in (False,True):
            try:
                ensure_database_initialized(fresh, sql_dir=folder, auto_migrate=upgrade)
            except RuntimeError as exc:
                require("بصمة" in str(exc), "unexpected digest rejection")
            else:
                raise RuntimeError("modified applied migration accepted")
    require(ensure_database_initialized(fresh)["verified_migrations"] == sorted(MIGRATIONS), "failed checks preserved original ledger")
    print("PASS exact migration digests and modified script rejection before upgrade",flush=True)
    print("PASS fresh install and schema verification", fresh.sql.database, flush=True)

    with connection(fresh, fresh.sql.database) as db:
        cur = db.cursor()
        verify_engine(db, database=True)
        require(cur.execute("SELECT DB_NAME()").fetchone()[0] == fresh.sql.database, "marker connection database identity")
        cur.execute("CREATE TABLE dbo.PhaseOneLabMarker (Marker int NOT NULL)")
        cur.execute("INSERT dbo.PhaseOneLabMarker VALUES (11)")
        require(cur.execute("SELECT Marker FROM dbo.PhaseOneLabMarker").fetchone()[0] == 11, "marker inserted")
    marker_table = f"[{fresh.sql.database}].dbo.PhaseOneLabMarker"
    def marker(expected, label):
        # An independent master connection + fully qualified table avoids context ambiguity.
        with connection(fresh, "master") as db:
            cur = db.cursor()
            require(cur.execute("SELECT DB_NAME()").fetchone()[0] == "master", "diagnostic master identity")
            require(cur.execute(f"SELECT Marker FROM {marker_table}").fetchone()[0] == expected, label)
        print("PASS", label, flush=True)
    marker(11, "committed marker before backup")
    service = BackupRestoreService(fresh, SqlServerDataStore(fresh))
    backup = service.create_backup(1)
    backup_path = service.backup_dir / backup["file_name"]
    require(backup["verified"] and backup_path.is_file() and backup_path.stat().st_size > 0, "physical backup")
    marker(11, "marker after backup")
    with connection(fresh, fresh.sql.database) as db:
        db.cursor().execute("UPDATE dbo.PhaseOneLabMarker SET Marker=22")
    marker(22, "committed post-backup mutation")
    service.restore_backup(str(backup_path), "RESTORE", 1)
    marker(11, "restored bytes before bootstrap")
    with connection(fresh, "master") as db:
        row = db.cursor().execute("SELECT state_desc, user_access_desc FROM sys.databases WHERE name=?", (fresh.sql.database,)).fetchone()
        require(tuple(row) == ("ONLINE", "MULTI_USER"), "restored database online and multi-user")
    ensure_database_initialized(fresh)
    require(module_hashes(fresh) == reference_modules, "restored module drift")
    marker(11, "restored bytes after bootstrap")
    print("PASS backup / restore / marker / MULTI_USER", flush=True)

    # Real SQL audit worker: explicitly generated clone, never production.
    from app.audit_jobs import AuditJobs
    from acceptance.run_historical_audit import audit_clone
    target="ERP_AUDIT_"+uuid4().hex[:12]
    audit_cfg=replace(fresh,sql=replace(fresh.sql,database=target))
    ensure_database_initialized(audit_cfg,install=True)
    require(module_hashes(audit_cfg) == reference_modules, "independent install drift")
    with connection(audit_cfg,"master") as db:
        db.cursor().execute(f"ALTER DATABASE [{target}] SET READ_ONLY WITH ROLLBACK IMMEDIATE")
    identity=audit_clone(server,target,config=audit_cfg.sql,identity_only=True)
    with tempfile.TemporaryDirectory() as tmp:
        queue=Path(tmp)/"audit.sqlite3"
        first=AuditJobs(queue,binding=target)
        jid=first.enqueue(target)
        resumed=AuditJobs(queue,binding=target)
        evidence=resumed.run_one(target,lambda t:audit_clone(server,t,config=audit_cfg.sql,expected=identity))
        require(evidence["id"]==jid and evidence["state"]=="DONE","real read-only queue completed")
        require(evidence["result"]["status"]=="CHECKS_PASSED","real read-only clone checks")
        require(AuditJobs(queue,binding=target).get(jid)==evidence,"durable completed evidence")
    require(module_hashes(audit_cfg) == reference_modules, "independent install drift")
    with connection(audit_cfg,"master") as db:
        db.cursor().execute(f"DROP DATABASE [{target}]")
    print("PASS persistent queue restart and exact SQL read-only clone audit",flush=True)

    old = config("Old")
    with connection(old, "master") as db:
        cur = db.cursor()
        cur.execute(f"CREATE DATABASE [{old.sql.database}]")
        for name in BASE_INSTALL + MIGRATIONS[:9]:
            _execute_file(cur, BASE_DIR/"sql"/name, old.sql.database)
        cur.execute(f"USE [{old.sql.database}]")
        cur.execute("IF OBJECT_ID(N'dbo.SchemaMigrations',N'U') IS NULL CREATE TABLE dbo.SchemaMigrations(ScriptName nvarchar(150) NOT NULL PRIMARY KEY, AppliedAt datetime2(0) NOT NULL DEFAULT SYSDATETIME())")
        for name in MIGRATIONS[:9]:
            cur.execute("IF NOT EXISTS (SELECT 1 FROM dbo.SchemaMigrations WHERE ScriptName=?) INSERT dbo.SchemaMigrations(ScriptName) VALUES (?)",(name,name))
        cur.execute("CREATE TABLE dbo.PhaseOneLabMarker (Marker int NOT NULL)")
        cur.execute("INSERT dbo.PhaseOneLabMarker VALUES (33)")
    # Simulate a mid-upgrade failure without modifying any migration files.
    from unittest.mock import patch
    def interrupt(cur, path, *args, **kwargs):
        count = _execute_file(cur, path, *args, **kwargs)
        if path.name == MIGRATIONS[12]:
            raise RuntimeError("simulated upgrade interruption")
        return count
    with patch("app.db_bootstrap._execute_file", side_effect=interrupt):
        try:
            ensure_database_initialized(old, auto_migrate=True)
        except RuntimeError as exc:
            require(str(exc) == "simulated upgrade interruption", "unexpected migration failure: "+str(exc))
        else:
            raise RuntimeError("migration interruption did not fire")
    with connection(old, old.sql.database) as db:
        cur=db.cursor()
        require({r[0] for r in cur.execute("SELECT ScriptName FROM dbo.SchemaMigrations").fetchall()} == set(MIGRATIONS[:9]),"interrupted upgrade ledger changed")
        require(cur.execute("SELECT Marker FROM dbo.PhaseOneLabMarker").fetchone()[0] == 33, "interrupted upgrade changed marker")
        require(cur.execute("SELECT OBJECT_ID(N'dbo.PostingWindowSettings')").fetchone()[0] is None, "interrupted upgrade left DDL")
    print("PASS interrupted migration ledger, DDL and marker rollback",flush=True)
    def interrupt_treasury(cur, path, *args, **kwargs):
        count = _execute_file(cur, path, *args, **kwargs)
        if path.name == "041_TreasuryApprovalState.sql":
            raise RuntimeError("interrupted SQL041")
        return count
    with patch("app.db_bootstrap._execute_file", side_effect=interrupt_treasury):
        try:
            ensure_database_initialized(old, auto_migrate=True)
        except RuntimeError as exc:
            require(str(exc)=="interrupted SQL041", "unexpected SQL041 failure: "+str(exc))
        else:
            raise RuntimeError("SQL041 interruption did not fire")
    with connection(old, old.sql.database) as db:
        cur=db.cursor()
        require(cur.execute("SELECT Marker FROM dbo.PhaseOneLabMarker").fetchone()[0]==33,"SQL041 marker lost")
        require(cur.execute("SELECT OBJECT_ID(N'dbo.CK_TV_ApprovalState')").fetchone()[0] is None,"SQL041 DDL not rolled back")
        require({r[0] for r in cur.execute("SELECT ScriptName FROM dbo.SchemaMigrations").fetchall()}==set(MIGRATIONS[:9]),"SQL041 ledger changed")
    print("PASS interruption after SQL041 preserves pre-upgrade state",flush=True)
    upgraded = ensure_database_initialized(old, auto_migrate=True)
    require(upgraded["legacy_unverified"] == sorted(MIGRATIONS[:9]), "historical digests must remain unverified")
    require(upgraded["verified_migrations"] == sorted(MIGRATIONS[9:]), "only executed migrations receive digests")
    with connection(old, old.sql.database) as db:
        db.cursor().execute("UPDATE dbo.PostingWindowSettings SET AllowedBackdateDays=19 WHERE SettingId=1")
    require(module_hashes(old) == reference_modules, "upgraded module drift")
    second = ensure_database_initialized(old, auto_migrate=True)
    require(module_hashes(old) == reference_modules, "repeat upgrade drift")
    print("PASS SQL module definitions fresh/restore/second install/upgrade/repeat",
          len(reference_modules),hashlib.sha256(repr(sorted(reference_modules.items())).encode()).hexdigest(),flush=True)
    require(second["applied_migrations"] == [], "unexpected duplicate migration")
    require(ensure_database_initialized(old)["legacy_unverified"] == sorted(MIGRATIONS[:9]), "read-only check preserves unverified history")
    with connection(old, old.sql.database) as db:
        cur = db.cursor()
        require(cur.execute("SELECT Marker FROM dbo.PhaseOneLabMarker").fetchone()[0] == 33, "historical data")
        require(cur.execute("SELECT AllowedBackdateDays FROM dbo.PostingWindowSettings WHERE SettingId=1").fetchone()[0] == 19, "settings drift")
    print("PASS legacy upgrade / repeated upgrade / preserved marker and setting", old.sql.database, flush=True)

    partial = config("Partial")
    with connection(partial,"master") as db:
        cur = db.cursor()
        cur.execute(f"CREATE DATABASE [{partial.sql.database}]")
        cur.execute(f"USE [{partial.sql.database}]")
        cur.execute("CREATE TABLE dbo.PhaseOneLabMarker (Marker int NOT NULL)")
        cur.execute("INSERT dbo.PhaseOneLabMarker VALUES (44)")
    try:
        ensure_database_initialized(partial, auto_migrate=True)
    except RuntimeError as exc:
        require("غير مكتمل" in str(exc), "unexpected failure in partial database")
    else:
        raise RuntimeError("partial database incorrectly accepted")
    with connection(partial, partial.sql.database) as db:
        cur = db.cursor()
        require(cur.execute("SELECT Marker FROM dbo.PhaseOneLabMarker").fetchone()[0] == 44, "partial database changed")
        require(cur.execute("SELECT COUNT(*) FROM sys.tables WHERE is_ms_shipped=0").fetchone()[0] == 1, "unexpected DDL")
    print("PASS partial database rejection and unchanged content", partial.sql.database, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", required=True, help="Isolated local SQL lab instance")
    run(parser.parse_args().server)
