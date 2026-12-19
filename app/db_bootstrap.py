"""SQL Server installation, explicit upgrades and read-only startup checks."""
from __future__ import annotations

import re
import hashlib
from pathlib import Path
from typing import List

from .config import AppSettings, BASE_DIR, SqlServerConfig, load_settings

_GO_LINE_RE = re.compile(r"(?im)^[ \t]*GO[ \t]*(?:--[^\r\n]*)?\r?$")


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
    "028_MigrationLedgerChecksum.sql",
    "029_PurchaseReturnExactCost.sql",
    "030_PosUnitBarcodes.sql",
    "031_PosDrafts.sql",
    "032_PosShifts.sql",
    "033_PosDraftDiscard.sql",
    "034_PosMixedPayments.sql",
    "035_PosSearch.sql",
    "036_InventoryReorderRules.sql",
    "037_InventoryLotCounts.sql",
    "038_InventoryLiveLots.sql",
    "039_InventoryLotReclassification.sql",
    "040_InventoryValuationEvidence.sql",
    "041_TreasuryApprovalState.sql",
)


def _execute_file(cur, path, database, *, source_bytes=None):
    raw = path.read_bytes() if source_bytes is None else source_bytes
    batches = split_sql_batches(raw.decode("utf-8-sig"), target_db=database)
    for index, sql in enumerate(batches, 1):
        try:
            cur.execute(sql)
            while cur.nextset():
                pass
        except Exception as exc:
            raise RuntimeError(f"فشل تنفيذ {path.name} في الدفعة {index}.") from exc
    return len(batches)


def _ledger(cur, hashes):
    cur.execute("SELECT COL_LENGTH(N'dbo.SchemaMigrations', N'ScriptChecksum')")
    has_hashes = cur.fetchone()[0] is not None
    cur.execute("SELECT ScriptName, ScriptChecksum FROM dbo.SchemaMigrations" if has_hashes else "SELECT ScriptName FROM dbo.SchemaMigrations")
    rows = cur.fetchall()
    already = {str(row[0]) for row in rows}
    if already.difference(hashes):
        raise RuntimeError("سجل الترقيات يحتوي ملفات غير معروفة لهذا الإصدار. تحقق من توافق النسخة.")
    verified = set()
    if has_hashes:
        for name, digest in rows:
            if digest is None:
                continue
            if name not in hashes or str(digest).strip().lower() != hashes[name]:
                raise RuntimeError(f"بصمة ترحيل قاعدة البيانات غير مطابقة: {name}؛ لم يتم تنفيذ أي ترحيل جديد.")
            verified.add(str(name))
    elif "028_MigrationLedgerChecksum.sql" in already:
        raise RuntimeError("سجل بصمات الترقيات غير مكتمل.")
    return already, verified, has_hashes


def ensure_database_initialized(settings=None, sql_dir=None, pyodbc_mod=None,
                                auto_migrate=False, *, install=False):
    cfg = settings or load_settings()
    if cfg.mode != "sqlserver":
        return {"status": "skipped_non_sqlserver", "mode": cfg.mode}
    if pyodbc_mod is None:
        import pyodbc as pyodbc_mod
    folder = sql_dir or BASE_DIR / "sql"
    # Freeze the exact migration bytes before executing them; hash what is executed.
    sources = {name: (folder / name).read_bytes() for name in BASE_INSTALL + MIGRATIONS}
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in sources.items()}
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
                batches += _execute_file(cur, folder / name, database, source_bytes=sources[name])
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
            already, verified, has_hashes = _ledger(cur, hashes)
            if not has_hashes or set(MIGRATIONS).difference(already):
                raise RuntimeError("سجل ترقيات النظام غير مكتمل. شغّل الترقية ثم أعد تشغيل الخادم.")
            _execute_file(cur, folder / "016_StartupSchemaCheck.sql", database, source_bytes=sources["016_StartupSchemaCheck.sql"])
            _execute_file(cur, folder / "018_PostingSchemaCheck.sql", database, source_bytes=sources["018_PostingSchemaCheck.sql"])
            cur.execute("""-- Read-only v19.3 exact return cost schema check
                IF COL_LENGTH(N'dbo.PurchaseReturnLines', N'LineInventoryCostBase') IS NULL
                    THROW 51029, N'مخطط تكلفة المرتجعات غير مكتمل.', 1;
                IF OBJECT_ID(N'dbo.PosUnitBarcodes',N'U') IS NULL OR COL_LENGTH(N'dbo.PosUnitBarcodes',N'ItemUnitId') IS NULL
                    THROW 51030, N'مخطط باركود الوحدات غير مكتمل.', 1;
                IF OBJECT_ID(N'dbo.PosDrafts',N'U') IS NULL OR COL_LENGTH(N'dbo.PosDrafts',N'ClaimId') IS NULL
                    THROW 51031, N'مخطط مسودات الكاشير غير مكتمل.', 1;
                IF OBJECT_ID(N'dbo.PosShifts',N'U') IS NULL OR COL_LENGTH(N'dbo.PosDrafts',N'ShiftId') IS NULL
                    THROW 51032, N'مخطط ورديات الكاشير غير مكتمل.', 1;
                IF OBJECT_ID(N'dbo.PosInvoicePayments',N'U') IS NULL OR OBJECT_ID(N'dbo.PosShiftInvoices',N'U') IS NULL OR COL_LENGTH(N'dbo.SalesInvoices',N'InitialPaidBase') IS NULL
                    THROW 51034, N'مخطط الدفع المختلط غير مكتمل.', 1;
                IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.Items') AND name=N'IX_Items_PosActiveName')
                    THROW 51035, N'فهرس بحث الكاشير غير مكتمل.', 1;
                IF COL_LENGTH(N'dbo.InventoryReorderRules',N'Revision') IS NULL
                    THROW 51036, N'مخطط حدود إعادة الطلب غير مكتمل.',1;
                IF COL_LENGTH(N'dbo.InventoryLotCounts',N'MovementHash') IS NULL OR OBJECT_ID(N'dbo.InventoryLotCountLines',N'U') IS NULL
                    THROW 51037,N'مخطط أدلة جرد التشغيلات غير مكتمل.',1;
                IF OBJECT_ID(N'dbo.InventoryLotMovements',N'U') IS NULL OR NOT EXISTS(SELECT 1 FROM sys.triggers WHERE object_id=OBJECT_ID(N'dbo.TR_StockBalances_LotGuard') AND is_disabled=0)
                    THROW 51038,N'مخطط ترحيل التشغيلات أو الحماية غير مكتمل.',1;
                IF OBJECT_ID(N'dbo.InventoryLotReclassifications',N'U') IS NULL
                    THROW 51039,N'مخطط إعادة تصنيف التشغيلات غير مكتمل.',1;
                IF OBJECT_ID(N'dbo.InventoryValuationSnapshots',N'U') IS NULL OR OBJECT_ID(N'dbo.InventoryValuationItems',N'U') IS NULL OR OBJECT_ID(N'dbo.InventoryValuationStores',N'U') IS NULL
                    THROW 51040,N'مخطط أدلة تقييم المخزون غير مكتمل.',1;
                IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id=OBJECT_ID(N'dbo.TreasuryVouchers')
                  AND name=N'CK_TV_ApprovalState' AND is_disabled=0 AND is_not_trusted=0)
                  OR NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id=OBJECT_ID(N'dbo.TreasuryVouchers') AND name=N'JournalId' AND is_nullable=1)
                  THROW 51041,N'قيد اعتماد سندات الخزينة مفقود أو غير موثوق.',1;""")
            while cur.nextset():
                pass
            return {"status": "already_initialized", "database": database,
                    "verified_migrations": sorted(verified), "legacy_unverified": sorted(already - verified)}
        conn.autocommit = False
        applied_migrations = []
        try:
            cur.execute("""IF OBJECT_ID(N'dbo.SchemaMigrations', N'U') IS NULL
                CREATE TABLE dbo.SchemaMigrations (ScriptName NVARCHAR(150) NOT NULL PRIMARY KEY,
                    AppliedAt DATETIME2(0) NOT NULL DEFAULT SYSDATETIME())""")
            already, verified, _ = _ledger(cur, hashes)
            for name in MIGRATIONS:
                if name not in already:
                    batches += _execute_file(cur, folder / name, database, source_bytes=sources[name])
                    cur.execute("INSERT INTO dbo.SchemaMigrations (ScriptName) VALUES (?)", (name,))
                    applied_migrations.append(name)
            # 028 creates the nullable checksum column. Only record hashes of scripts
            # actually executed in this transaction, not historical ledger entries.
            for name in applied_migrations:
                cur.execute("UPDATE dbo.SchemaMigrations SET ScriptChecksum=? WHERE ScriptName=?", (hashes[name], name))
            if "016_StartupSchemaCheck.sql" not in applied_migrations:
                _execute_file(cur, folder / "016_StartupSchemaCheck.sql", database, source_bytes=sources["016_StartupSchemaCheck.sql"])
            if "018_PostingSchemaCheck.sql" not in applied_migrations:
                _execute_file(cur, folder / "018_PostingSchemaCheck.sql", database, source_bytes=sources["018_PostingSchemaCheck.sql"])
            cur.execute("""-- Read-only v19.3 exact return cost schema check
                IF COL_LENGTH(N'dbo.PurchaseReturnLines', N'LineInventoryCostBase') IS NULL
                    THROW 51029, N'مخطط تكلفة المرتجعات غير مكتمل.', 1;
                IF OBJECT_ID(N'dbo.PosUnitBarcodes',N'U') IS NULL OR COL_LENGTH(N'dbo.PosUnitBarcodes',N'ItemUnitId') IS NULL
                    THROW 51030, N'مخطط باركود الوحدات غير مكتمل.', 1;
                IF OBJECT_ID(N'dbo.PosDrafts',N'U') IS NULL OR COL_LENGTH(N'dbo.PosDrafts',N'ClaimId') IS NULL
                    THROW 51031, N'مخطط مسودات الكاشير غير مكتمل.', 1;
                IF OBJECT_ID(N'dbo.PosShifts',N'U') IS NULL OR COL_LENGTH(N'dbo.PosDrafts',N'ShiftId') IS NULL
                    THROW 51032, N'مخطط ورديات الكاشير غير مكتمل.', 1;
                IF OBJECT_ID(N'dbo.PosInvoicePayments',N'U') IS NULL OR OBJECT_ID(N'dbo.PosShiftInvoices',N'U') IS NULL OR COL_LENGTH(N'dbo.SalesInvoices',N'InitialPaidBase') IS NULL
                    THROW 51034, N'مخطط الدفع المختلط غير مكتمل.', 1;
                IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.Items') AND name=N'IX_Items_PosActiveName')
                    THROW 51035, N'فهرس بحث الكاشير غير مكتمل.', 1;
                IF COL_LENGTH(N'dbo.InventoryReorderRules',N'Revision') IS NULL
                    THROW 51036, N'مخطط حدود إعادة الطلب غير مكتمل.',1;
                IF COL_LENGTH(N'dbo.InventoryLotCounts',N'MovementHash') IS NULL OR OBJECT_ID(N'dbo.InventoryLotCountLines',N'U') IS NULL
                    THROW 51037,N'مخطط أدلة جرد التشغيلات غير مكتمل.',1;
                IF OBJECT_ID(N'dbo.InventoryLotMovements',N'U') IS NULL OR NOT EXISTS(SELECT 1 FROM sys.triggers WHERE object_id=OBJECT_ID(N'dbo.TR_StockBalances_LotGuard') AND is_disabled=0)
                    THROW 51038,N'مخطط ترحيل التشغيلات أو الحماية غير مكتمل.',1;
                IF OBJECT_ID(N'dbo.InventoryLotReclassifications',N'U') IS NULL
                    THROW 51039,N'مخطط إعادة تصنيف التشغيلات غير مكتمل.',1;
                IF OBJECT_ID(N'dbo.InventoryValuationSnapshots',N'U') IS NULL OR OBJECT_ID(N'dbo.InventoryValuationItems',N'U') IS NULL OR OBJECT_ID(N'dbo.InventoryValuationStores',N'U') IS NULL
                    THROW 51040,N'مخطط أدلة تقييم المخزون غير مكتمل.',1;
                IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id=OBJECT_ID(N'dbo.TreasuryVouchers')
                  AND name=N'CK_TV_ApprovalState' AND is_disabled=0 AND is_not_trusted=0)
                  OR NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id=OBJECT_ID(N'dbo.TreasuryVouchers') AND name=N'JournalId' AND is_nullable=1)
                  THROW 51041,N'قيد اعتماد سندات الخزينة مفقود أو غير موثوق.',1;""")
            while cur.nextset():
                pass
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return {"status": "initialized_fresh" if fresh else "already_initialized",
                "database": database, "applied_migrations": applied_migrations,
                "scripts": scripts + applied_migrations, "batches": batches,
                "verified_migrations": sorted(verified | set(applied_migrations)),
                "legacy_unverified": sorted(already - verified)}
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
