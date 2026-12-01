"""SQL Server installation, explicit upgrades and read-only startup checks."""
from __future__ import annotations

import re
from pathlib import Path
from typing import List

from .config import AppSettings, BASE_DIR, SqlServerConfig, load_settings

_GO_LINE_RE = re.compile(r"(?im)^[ \t]*GO[ \t]*(?:--[^\r\n]*)?$")


def split_sql_batches(sql_text: str, target_db: str = "LocalInventoryDB") -> List[str]:
    """Split a T-SQL script into executable batches on standalone GO lines."""
    clean = sql_text.lstrip("\ufeff")
    if target_db and target_db != "LocalInventoryDB":
        safe_db = target_db.replace("]", "]]")
        clean = clean.replace("[LocalInventoryDB]", f"[{safe_db}]")
        clean = clean.replace("N'LocalInventoryDB'", f"N'{target_db.replace(chr(39), chr(39)*2)}'")
    raw_parts = _GO_LINE_RE.split(clean)
    batches: List[str] = []
    for part in raw_parts:
        stripped = part.strip()
        if not stripped:
            continue
        # Skip comment-only blocks
        no_block = re.sub(r"/\*.*?\*/", "", stripped, flags=re.S)
        no_line = re.sub(r"(?m)--.*$", "", no_block).strip()
        if not no_line:
            continue
        batches.append(stripped)
    return batches


def _build_master_conn_str(sql_cfg: SqlServerConfig) -> str:
    master_cfg = SqlServerConfig(
        server=sql_cfg.server,
        database="master",
        driver=sql_cfg.driver,
        trusted_connection=sql_cfg.trusted_connection,
        username=sql_cfg.username,
        password=sql_cfg.password,
        encrypt=sql_cfg.encrypt,
        trust_server_certificate=sql_cfg.trust_server_certificate,
        timeout_seconds=max(sql_cfg.timeout_seconds, 30),
    )
    return master_cfg.build_connection_string()


BASE_INSTALL = ("001_FullInstall_Final.sql", "003_AdminAndPermissions_Final.sql",
                "004_PerformanceIndexes_Turbo.sql")
MIGRATIONS = (
    "006_AccountingCore.sql", "007_GeneralLedger.sql", "008_TreasuryCheques.sql",
    "009_PurchasingCosting.sql", "010_SalesCustomers.sql", "011_FinancialReports.sql",
    "012_FiscalClosing.sql", "013_ExecutiveKPIs.sql", "014_AdvancedGroupsPostingProfiles.sql",
    "015_IntradayFxAndPeriodControls.sql", "016_StartupSchemaCheck.sql", "017_FinancialPosting.sql", "018_PostingSchemaCheck.sql", "019_SystemPolicies.sql",
    "020_VatEngine.sql",
    "021_PartialReturns.sql",
    "022_FixedAssets.sql",
    "023_MakerChecker.sql",
    "024_v1901_Patch.sql",
    "025_v1902_Security.sql",
    "026_InitialAdminCatalog.sql",
    "027_VatSnapshotRecorded.sql",
)


def _execute_file(cur, path, database):
    batches = split_sql_batches(path.read_text(encoding="utf-8-sig"), target_db=database)
    for index, sql in enumerate(batches, 1):
        try:
            cur.execute(sql)
            while cur.nextset():
                pass
        except Exception as exc:
            raise RuntimeError(f"فشل تنفيذ {path.name} في الدفعة {index}.") from exc
    return len(batches)


def ensure_database_initialized(settings=None, sql_dir=None, pyodbc_mod=None,
                                auto_migrate=False, *, install=False):
    cfg = settings or load_settings()
    if cfg.mode != "sqlserver":
        return {"status": "skipped_non_sqlserver", "mode": cfg.mode}
    if pyodbc_mod is None:
        import pyodbc as pyodbc_mod
    folder = sql_dir or BASE_DIR / "sql"
    database = cfg.sql.database
    quoted = "[" + database.replace("]", "]]") + "]"
    conn = pyodbc_mod.connect(_build_master_conn_str(cfg.sql), autocommit=True)
    locked = False
    try:
        cur = conn.cursor()
        if install or auto_migrate:
            # Session lock in master serializes setup even before the database exists.
            cur.execute("""DECLARE @rc int;
                EXEC @rc = sys.sp_getapplock @Resource=?, @LockMode='Exclusive',
                @LockOwner='Session', @LockTimeout=30000;
                IF @rc < 0 THROW 51016, N'تعذر حجز قفل التهيئة.', 1;""",
                        ("inventory-setup:" + database.casefold(),))
            locked = True
        cur.execute("SELECT DB_ID(?)", (database,))
        fresh = cur.fetchone()[0] is None
        scripts = []
        batches = 0
        if fresh:
            if not install:
                raise RuntimeError("قاعدة البيانات غير موجودة. شغّل إعداد قاعدة جديدة.")
            # CREATE must succeed on this connection before any legacy initializer is allowed.
            cur.execute(f"CREATE DATABASE {quoted}")
            for name in BASE_INSTALL:
                batches += _execute_file(cur, folder / name, database)
                scripts.append(name)
        elif install:
            raise RuntimeError("قاعدة البيانات موجودة. استخدم الترقية المنفصلة بعد أخذ نسخة احتياطية.")
        cur.execute(f"USE {quoted}")
        # Reject partial legacy databases before any upgrade DDL or data changes.
        cur.execute("""SELECT CASE WHEN OBJECT_ID(N'dbo.Users', N'U') IS NOT NULL
            AND OBJECT_ID(N'dbo.UserPermissions', N'U') IS NOT NULL
            AND OBJECT_ID(N'dbo.StockBalances', N'U') IS NOT NULL
            AND OBJECT_ID(N'dbo.ArchiveDocumentFiles', N'U') IS NOT NULL
            THEN 1 ELSE 0 END""")
        if not cur.fetchone()[0]:
            raise RuntimeError("مخطط قاعدة المخازن الأساسية غير مكتمل. راجع التثبيت قبل الترقية.")
        if not (auto_migrate or install):
            _execute_file(cur, folder / "016_StartupSchemaCheck.sql", database)
            _execute_file(cur, folder / "018_PostingSchemaCheck.sql", database)
            cur.execute("SELECT ScriptName FROM dbo.SchemaMigrations")
            if set(MIGRATIONS).difference(row[0] for row in cur.fetchall()):
                raise RuntimeError("سجل ترقيات النظام غير مكتمل. شغّل الترقية ثم أعد تشغيل الخادم.")
            return {"status": "already_initialized", "database": database}
        conn.autocommit = False
        applied_migrations = []
        try:
            cur.execute("""IF OBJECT_ID(N'dbo.SchemaMigrations', N'U') IS NULL
                CREATE TABLE dbo.SchemaMigrations (ScriptName NVARCHAR(150) NOT NULL PRIMARY KEY,
                    AppliedAt DATETIME2(0) NOT NULL DEFAULT SYSDATETIME())""")
            cur.execute("SELECT ScriptName FROM dbo.SchemaMigrations")
            already = {row[0] for row in cur.fetchall()}
            for name in MIGRATIONS:
                if name not in already:
                    batches += _execute_file(cur, folder / name, database)
                    cur.execute("INSERT INTO dbo.SchemaMigrations (ScriptName) VALUES (?)", (name,))
                    applied_migrations.append(name)
            if "016_StartupSchemaCheck.sql" not in applied_migrations:
                _execute_file(cur, folder / "016_StartupSchemaCheck.sql", database)
            if "018_PostingSchemaCheck.sql" not in applied_migrations:
                _execute_file(cur, folder / "018_PostingSchemaCheck.sql", database)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return {"status": "initialized_fresh" if fresh else "already_initialized",
                "database": database, "applied_migrations": applied_migrations,
                "scripts": scripts + applied_migrations, "batches": batches}
    finally:
        try:
            if locked:
                cur.execute("USE [master]")
                cur.execute("EXEC sys.sp_releaseapplock @Resource=?, @LockOwner='Session'",
                            ("inventory-setup:" + database.casefold(),))
        finally:
            conn.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", "install", "upgrade"], default="check", nargs="?")
    action = parser.parse_args().action
    print(ensure_database_initialized(auto_migrate=action == "upgrade", install=action == "install"))
