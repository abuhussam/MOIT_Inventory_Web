"""One-shot scheduled backup entry point, only when explicitly enabled locally.

Run from a Windows Scheduled Task under the approved service identity.
Never stores a password or registers a task, deletes media, or restores.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
from uuid import uuid4

from .backup_policy import BackupPolicy, policy_health, recorded_backups, UTC
from .backup_store import BackupRestoreService, BackupBusyError, backup_operation_lock, verify_backup_manifest
from .config import BASE_DIR, load_settings
from .db import SqlServerDataStore
from .permissions import has_permission


def state_path(service):
    identity = (service.settings.sql.server+"|"+service.settings.sql.database).encode("utf-8")
    return service.backup_dir / (".scheduled-"+hashlib.sha256(identity).hexdigest()[:24]+".json")


def write_state(service, status):
    target = state_path(service)
    temp = target.with_name(target.name+"."+uuid4().hex+".tmp")
    try:
        with temp.open("x",encoding="utf-8") as stream:
            json.dump({"time":dt.datetime.now(UTC).isoformat(),"status":status},stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp,target)
    finally:
        temp.unlink(missing_ok=True)


def run_due(service, policy, actor_id):
    if service.is_demo or not policy.enabled:
        return "DISABLED"
    if not service.store.get_active_user_by_id(actor_id) or not has_permission(
            service.store.get_user_permissions(actor_id),"BackupRestore","add"):
        raise ValueError("Scheduled backup actor not authorized")
    with backup_operation_lock(service.backup_dir):
        now=dt.datetime.now(UTC)
        health=policy_health(service.backup_dir,service.settings.sql.database,policy,now)
        if not health["due"]:
            records=recorded_backups(service.backup_dir,service.settings.sql.database,now)
            try:
                if records:
                    verify_backup_manifest(records[0][1],service.settings.sql.database)
                    return "NOT_DUE"
            except ValueError:
                # Same-size corruption: preserve old media and create a new backup.
                pass
        try:
            if health["free_bytes"] < policy.min_free_bytes:
                raise RuntimeError("LOW_DISK_SPACE")
            write_state(service,"STARTED")
            service._create_backup(actor_id)
            write_state(service,"SUCCESS")
            return "SUCCESS"
        except Exception:
            write_state(service,"FAILED")
            raise


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--run-due",action="store_true",required=True)
    parser.add_argument("--expected-server",required=True)
    parser.add_argument("--expected-database",required=True)
    parser.add_argument("--actor-id",required=True,type=int)
    args=parser.parse_args()
    try:
        settings=load_settings()
        if (settings.mode != "sqlserver" or settings.sql.server != args.expected_server
                or settings.sql.database != args.expected_database or args.actor_id <= 0):
            raise ValueError("Target identity mismatch")
        policy=BackupPolicy.load(BASE_DIR/"backup-policy.local.json")
        if not policy.enabled:
            print("DISABLED")
            return 0
        service=BackupRestoreService(settings,SqlServerDataStore(settings))
        print(run_due(service,policy,args.actor_id))
        return 0
    except BackupBusyError:
        print("BUSY")
        return 3
    except Exception as exc:
        print("BACKUP_POLICY_FAILURE",type(exc).__name__)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
