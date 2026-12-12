"""Phase 5 Backup & Restore Service (SQL Server .bak + Local PC JSON Snapshot)."""
from __future__ import annotations

import datetime as dt
import json
import hashlib
import os
import shutil
from uuid import uuid4
import logging
from threading import Lock
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from .config import AppSettings, BASE_DIR
from .backup_policy import BackupPolicy, policy_health
from .db_bootstrap import ensure_database_initialized
from .db import DataStore, DemoDataStore, SqlServerDataStore
from .permissions import enforce_permission
from .security import build_content_disposition


def backup_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_backup_manifest(path: Path, database: str, source: Dict[str, Any] | None = None) -> Dict[str, Any]:
    if not path.is_file() or path.stat().st_size <= 0:
        raise RuntimeError("لم يتم العثور على ملف نسخة احتياطية صالح في مجلد الخادم.")
    manifest = {
        "version": 1, "file_name": path.name, "database": database,
        "size_bytes": path.stat().st_size, "sha256": backup_digest(path),
        "verified_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "verification": "SQL_CHECKSUM_VERIFYONLY", "restore_tested": False,
    }
    if source is not None:
        manifest["source"] = source
    sidecar = path.with_suffix(".bak.manifest.json")
    temp = sidecar.with_name(sidecar.name + "." + uuid4().hex + ".tmp")
    try:
        with temp.open("x", encoding="utf-8") as stream:
            json.dump(manifest, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, sidecar)
    finally:
        temp.unlink(missing_ok=True)
    return manifest


def verify_backup_manifest(path: Path, database: str) -> None:
    # Legacy media without a manifest still require SQL HEADERONLY/VERIFYONLY.
    sidecar = path.with_suffix(".bak.manifest.json")
    if not sidecar.exists():
        return
    try:
        if sidecar.stat().st_size > 16384 or sidecar.is_symlink():
            raise ValueError("invalid manifest")
        data = json.loads(sidecar.read_text(encoding="utf-8"))
        if (data.get("version") != 1 or data.get("file_name") != path.name
                or str(data.get("database", "")).casefold() != database.casefold()
                or data.get("size_bytes") != path.stat().st_size
                or data.get("sha256") != backup_digest(path)):
            raise ValueError("manifest mismatch")
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise ValueError("بصمة النسخة الاحتياطية غير مطابقة أو ملف التحقق غير صالح.") from exc


class BackupBusyError(RuntimeError):
    pass


@contextmanager
def backup_operation_lock(directory: Path):
    """Shared nonblocking OS file lock for local web and scheduled processes."""
    with (directory / ".recovery-operation.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            if lock.seek(0, os.SEEK_END) == 0:
                lock.write(bytes(1))
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise BackupBusyError("توجد عملية نسخ أو استعادة قيد التنفيذ.") from exc
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise BackupBusyError("توجد عملية نسخ أو استعادة قيد التنفيذ.") from exc
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


class BackupActionPayload(BaseModel):
    backup_path: str = Field(default="", max_length=400)
    confirm_phrase: str = ""


class BackupRestoreService:
    def __init__(self, settings: AppSettings, store: DataStore):
        self.settings = settings
        self.store = store
        self.is_demo = isinstance(store, DemoDataStore)
        self.restore_lock = Lock()
        self.backup_dir = BASE_DIR / "backups"
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self._demo_backups: List[Dict[str, Any]] = []

    def get_environment_info(self) -> Dict[str, Any]:
        if self.is_demo:
            return {
                "mode": "demo",
                "server": "LOCALHOST-DEMO",
                "database": "DemoMemoryStore",
                "recovery_model": "FULL (Simulated)",
                "backup_dir": str(self.backup_dir),
                "backups": list(reversed(self._demo_backups)),
            }
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT DB_NAME(), recovery_model_desc FROM sys.databases WHERE name = DB_NAME();")
            row = cur.fetchone()
            db_name = str(row[0]) if row else self.settings.sql.database
            rec_model = str(row[1]) if row else "UNKNOWN"
        files = sorted(self.backup_dir.glob("*.bak"), key=lambda p: p.stat().st_mtime, reverse=True)
        try:
            policy = self.get_policy_health()
        except (OSError, ValueError, TypeError):
            policy = {"enabled": False, "warnings": ["POLICY_UNAVAILABLE"], "due": None}
        return {
            "mode": "sqlserver",
            "server": self.settings.sql.server,
            "database": db_name,
            "recovery_model": rec_model,
            "policy": policy,
            "backup_dir": str(self.backup_dir),
            "backups": [
                {
                    "file_name": p.name,
                    "size_kb": round(p.stat().st_size / 1024.0, 2),
                    "created_at": dt.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    "verified": None,
                }
                for p in files[:20]
            ],
        }

    def get_policy_health(self):
        health = policy_health(self.backup_dir, self.settings.sql.database,
                               BackupPolicy.load(BASE_DIR / "backup-policy.local.json"))
        from .backup_policy_cli import state_path
        try:
            target = state_path(self)
            if target.is_file():
                if target.stat().st_size > 4096 or target.is_symlink():
                    raise ValueError("Invalid schedule state")
                state = json.loads(target.read_text(encoding="utf-8"))
                if state.get("status") not in ("STARTED", "SUCCESS", "FAILED"):
                    raise ValueError("Invalid schedule state")
                health["last_scheduled_attempt"] = state
                if state["status"] in ("STARTED", "FAILED"):
                    health["warnings"].append("SCHEDULE_INCOMPLETE_OR_FAILED")
        except (OSError, ValueError, TypeError, AttributeError):
            health["warnings"].append("SCHEDULE_STATE_UNAVAILABLE")
        return health

    def create_backup(self, actor_id: int) -> Dict[str, Any]:
        if self.is_demo:
            return self._create_backup(actor_id)
        with backup_operation_lock(self.backup_dir):
            return self._create_backup(actor_id)

    def _create_backup(self, actor_id: int) -> Dict[str, Any]:
        ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        if self.is_demo:
            fname = f"LocalInventory_Demo_{ts}.json"
            snapshot = self.export_local_json_bytes()
            rec = {"file_name": fname, "size_kb": round(len(snapshot) / 1024.0, 2), "created_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "verified": True}
            self._demo_backups.append(rec)
            self.store.write_audit_log("BackupRestore", None, "BACKUP", f"إنشاء نسخة احتياطية تجريبية: {fname}", actor_id)
            return rec

        policy = BackupPolicy.load(BASE_DIR / "backup-policy.local.json")
        if shutil.disk_usage(self.backup_dir).free < policy.min_free_bytes:
            raise RuntimeError("المساحة الحرة أقل من الحد الآمن المحدد للنسخ الاحتياطي.")
        db = self.settings.sql.database.replace("]", "]]")
        fname = f"{self.settings.sql.database}_{ts}.bak"
        target = self.backup_dir / fname
        if target.resolve().parent != self.backup_dir.resolve() or target.exists():
            raise ValueError("مسار النسخة غير آمن أو الملف موجود مسبقًا.")
        sql_store: SqlServerDataStore = self.store  # type: ignore
        conn = sql_store._connect_maintenance()
        try:
            cur = conn.cursor()
            cur.execute(f"SELECT ScriptName, ScriptChecksum FROM [{db}].dbo.SchemaMigrations ORDER BY ScriptName;")
            ledger = [[str(row[0]), str(row[1]) if row[1] is not None else None] for row in cur.fetchall()]
            while cur.nextset() is True:
                pass
            cur.execute(
                f"BACKUP DATABASE [{db}] TO DISK = ? WITH COPY_ONLY, CHECKSUM, INIT, STATS = 10;",
                (str(target),),
            )
            while cur.nextset() is True:
                pass
            cur.execute("RESTORE VERIFYONLY FROM DISK = ? WITH CHECKSUM;", (str(target),))
            while cur.nextset() is True:
                pass
            cur.execute("RESTORE HEADERONLY FROM DISK = ?;", (str(target),))
            cols = [col[0] for col in cur.description]
            headers = [dict(zip(cols,row)) for row in cur.fetchall()]
            if len(headers) != 1:
                raise RuntimeError("Unexpected backup set count")
            header = headers[0]
            if (str(header.get("DatabaseName", "")).casefold() != self.settings.sql.database.casefold()
                    or header.get("BackupType") != 1 or header.get("Position") != 1
                    or not header.get("HasBackupChecksums") or not header.get("IsCopyOnly")
                    or header.get("IsDamaged")):
                raise RuntimeError("Backup media identity/type/checksum verification failed")
            source = {"backup_type":"FULL_COPY_ONLY", "organization":self.settings.org_name,
                      "engine_major":header.get("SoftwareVersionMajor"),
                      "engine_minor":header.get("SoftwareVersionMinor"),
                      "engine_build":header.get("SoftwareVersionBuild"),
                      "compatibility_level":header.get("CompatibilityLevel"),
                      "backup_set_guid":str(header["BackupSetGUID"]) if header.get("BackupSetGUID") else None,
                      "database_creation_date":str(header["DatabaseCreationDate"]) if header.get("DatabaseCreationDate") else None,
                      "backup_started_at_sql":str(header["BackupStartDate"]) if header.get("BackupStartDate") else None,
                      "backup_finished_at_sql":str(header["BackupFinishDate"]) if header.get("BackupFinishDate") else None,
                      "schema_migrations_observed_before_backup":len(ledger),
                      "schema_ledger_sha256_observed_before_backup":hashlib.sha256(
                          json.dumps(ledger,separators=(",",":"),ensure_ascii=False).encode("utf-8")).hexdigest()}
            while cur.nextset() is True:
                pass
            cur.close()
        finally:
            conn.close()
        manifest = write_backup_manifest(target, self.settings.sql.database, source)
        self.store.write_audit_log("BackupRestore", None, "BACKUP", f"إنشاء وتحقق نسخة SQL Server: {fname}", actor_id)
        return {
            "file_name": fname,
            "size_kb": round(manifest["size_bytes"] / 1024.0, 2),
            "sha256": manifest["sha256"],
            "verification": manifest["verification"],
            "restore_tested": False,
            "created_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "verified": True,
        }

    def export_local_json_bytes(self) -> bytes:
        payload = {
            "exported_at": dt.datetime.now().isoformat(timespec="seconds"),
            "mode": self.settings.mode,
            "database": self.settings.sql.database,
            "kind": "statistical_summary",
            "restorable": False,
            "summary": self.store.get_dashboard_stats(),
        }
        return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

    def restore_backup(self, backup_path: str, confirm_phrase: str, actor_id: int) -> Dict[str, Any]:
        if self.is_demo:
            return self._restore_backup(backup_path, confirm_phrase, actor_id)
        with backup_operation_lock(self.backup_dir):
            return self._restore_backup(backup_path, confirm_phrase, actor_id)

    def _restore_backup(self, backup_path: str, confirm_phrase: str, actor_id: int) -> Dict[str, Any]:
        if confirm_phrase.strip().upper() != "RESTORE":
            raise ValueError("لتأكيد الاستعادة، يجب كتابة كلمة التأكيد RESTORE بدقة.")
        if not backup_path.strip():
            raise ValueError("مسار ملف النسخة الاحتياطية مطلوب.")
        if self.is_demo:
            self.store.write_audit_log("BackupRestore", None, "RESTORE", f"استعادة تجريبية من: {backup_path}", actor_id)
            return {"ok": True, "message": f"تمت محاكاة الاستعادة بنجاح من {backup_path}"}

        # Real SQL Server restore with SINGLE_USER lock & immediate MULTI_USER recovery
        candidate = Path(backup_path)
        p = (candidate if candidate.is_absolute() else self.backup_dir / candidate).resolve()
        if p.parent != self.backup_dir.resolve() or not p.is_file() or p.suffix.lower() != ".bak":
            raise ValueError("اختر ملف .bak من مجلد النسخ الاحتياطية المعتمد.")
        verify_backup_manifest(p, self.settings.sql.database)
        sql_store: SqlServerDataStore = self.store  # type: ignore
        conn = sql_store._connect_maintenance()
        try:
            cur = conn.cursor()
            db = self.settings.sql.database.replace("]", "]]")
            # Reject foreign, differential, multi-set or unchecksummed media
            # before touching the destination database or disconnecting users.
            cur.execute("SELECT CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(128));")
            destination_major = int(str(cur.fetchone()[0]).split(".")[0])
            while cur.nextset() is True:
                pass
            cur.execute("RESTORE HEADERONLY FROM DISK = ?;", (str(p),))
            cols = [c[0] for c in cur.description]
            headers = [dict(zip(cols, row)) for row in cur.fetchall()]
            while cur.nextset() is True:
                pass
            if len(headers) != 1:
                raise ValueError("يجب أن يحتوي الملف على نسخة كاملة واحدة.")
            header = headers[0]
            if (str(header.get("DatabaseName", "")).casefold() != self.settings.sql.database.casefold()
                    or header.get("BackupType") != 1 or header.get("Position") != 1
                    or not header.get("HasBackupChecksums") or header.get("IsDamaged")
                    or not 1 <= int(header.get("SoftwareVersionMajor") or 0) <= destination_major):
                raise ValueError("النسخة غير مطابقة لقاعدة البيانات أو غير صالحة للاستعادة الآمنة.")
            cur.execute("RESTORE FILELISTONLY FROM DISK = ? WITH FILE = 1;", (str(p),))
            files = cur.fetchall()
            while cur.nextset() is True:
                pass
            if not files:
                raise ValueError("لا توجد ملفات بيانات صالحة في النسخة.")
            cur.execute("RESTORE VERIFYONLY FROM DISK = ? WITH FILE = 1, CHECKSUM;", (str(p),))
            while cur.nextset() is True:
                pass
            cur.execute(f"ALTER DATABASE [{db}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE;")
            try:
                cur.execute(f"RESTORE DATABASE [{db}] FROM DISK = ? WITH FILE = 1, REPLACE, CHECKSUM, RECOVERY;", (str(p),))
                while cur.nextset() is True:
                    pass
            finally:
                try:
                    cur.execute(f"ALTER DATABASE [{db}] SET MULTI_USER WITH ROLLBACK IMMEDIATE;")
                except Exception as recovery_error:
                    raise RuntimeError("تعذر إرجاع قاعدة البيانات إلى وضع تعدد المستخدمين. راجع سجل SQL Server.") from recovery_error
        finally:
            conn.close()
        self.store.write_audit_log("BackupRestore", None, "RESTORE", f"استعادة قاعدة البيانات من {p.name}", actor_id)
        return {"ok": True, "message": f"تمت استعادة قاعدة البيانات بنجاح من {p.name}"}


def build_backup_router(backup_svc: BackupRestoreService, get_current_session: Callable) -> APIRouter:
    router = APIRouter(prefix="/api/backup", tags=["BackupRestore"])

    @router.get("/info")
    def api_backup_info(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "BackupRestore", "view")
        return backup_svc.get_environment_info()

    @router.post("/create")
    def api_create_backup(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "BackupRestore", "add")
        try:
            return {"ok": True, "backup": backup_svc.create_backup(session.user_id)}
        except BackupBusyError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception as exc:
            logging.getLogger(__name__).error("Backup creation failed (%s)", type(exc).__name__)
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="فشل إنشاء النسخة أو التحقق منها. راجع مسؤول الخادم.") from exc

    @router.get("/download-snapshot")
    def api_download_local_snapshot(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "BackupRestore", "print")
        raw = backup_svc.export_local_json_bytes()
        fname = f"Inventory_Statistical_Summary_{dt.datetime.now().strftime('%Y%m%d_%H%M')}.json"
        return Response(
            content=raw,
            media_type="application/json",
            headers={"Content-Disposition": build_content_disposition("attachment", fname)},
        )

    @router.post("/restore")
    def api_restore_backup(body: BackupActionPayload, request: Request, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "BackupRestore", "delete")
        if not backup_svc.restore_lock.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="توجد عملية استعادة قيد التنفيذ.")
        try:
            if not backup_svc.is_demo:
                with backup_operation_lock(backup_svc.backup_dir):
                    request.app.state.schema_ready = False
                    try:
                        return backup_svc._restore_backup(body.backup_path, body.confirm_phrase, session.user_id)
                    finally:
                        try:
                            ensure_database_initialized(backup_svc.settings)
                            request.app.state.schema_ready = True
                        except Exception as exc:
                            logging.getLogger(__name__).exception("فشل التحقق بعد محاولة الاستعادة")
                            raise HTTPException(status_code=503, detail="تعذر تأكيد جاهزية القاعدة بعد محاولة الاستعادة.") from exc
            return backup_svc.restore_backup(body.backup_path, body.confirm_phrase, session.user_id)
        except HTTPException:
            raise
        except BackupBusyError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            logging.getLogger(__name__).exception("فشلت استعادة قاعدة البيانات")
            raise HTTPException(status_code=500, detail="فشلت الاستعادة. راجع سجل الخادم وحالة القاعدة.") from exc
        finally:
            backup_svc.restore_lock.release()

    return router
