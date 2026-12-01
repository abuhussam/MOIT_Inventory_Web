"""Run only on a local, isolated SQL Server lab (both ODBC and SQL service see the backup path)."""
import argparse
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

    fresh = config("Fresh")
    with connection(fresh, "master") as db:
        verify_engine(db)
    result = ensure_database_initialized(fresh, install=True)
    require(result["status"] == "initialized_fresh", "fresh install")
    ensure_database_initialized(fresh)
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
    marker(11, "restored bytes after bootstrap")
    print("PASS backup / restore / marker / MULTI_USER", flush=True)

    old = config("Old")
    with connection(old, "master") as db:
        cur = db.cursor()
        cur.execute(f"CREATE DATABASE [{old.sql.database}]")
        for name in BASE_INSTALL + MIGRATIONS[:9]:
            _execute_file(cur, BASE_DIR/"sql"/name, old.sql.database)
        cur.execute(f"USE [{old.sql.database}]")
        cur.execute("CREATE TABLE dbo.PhaseOneLabMarker (Marker int NOT NULL)")
        cur.execute("INSERT dbo.PhaseOneLabMarker VALUES (33)")
    ensure_database_initialized(old, auto_migrate=True)
    with connection(old, old.sql.database) as db:
        db.cursor().execute("UPDATE dbo.PostingWindowSettings SET AllowedBackdateDays=19 WHERE SettingId=1")
    second = ensure_database_initialized(old, auto_migrate=True)
    require(second["applied_migrations"] == [], "unexpected duplicate migration")
    ensure_database_initialized(old)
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
