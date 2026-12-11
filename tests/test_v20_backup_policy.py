import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.backup_policy import BackupPolicy, policy_health, recorded_backups, retention_plan, UTC
from app.backup_store import write_backup_manifest, backup_operation_lock, BackupBusyError
from app.backup_policy_cli import run_due, state_path


class BackupPolicyTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.now=dt.datetime(2026,12,9,12,tzinfo=UTC)

    def media(self, name, age):
        p=self.root/name
        p.write_bytes(b"backup fixture")
        m=write_backup_manifest(p,"ERP_LAB")
        m["verified_at"]=(self.now-dt.timedelta(days=age)).isoformat()
        p.with_suffix(".bak.manifest.json").write_text(json.dumps(m),encoding="utf-8")
        return p

    def test_disabled_default_and_invalid_policy(self):
        p=self.root/"policy.json"
        self.assertFalse(BackupPolicy.load(p).enabled)
        p.write_text('{"enabled":"yes"}',encoding="utf-8")
        with self.assertRaises(ValueError):
            BackupPolicy.load(p)

    def test_health_age_space_external_and_retention_without_deletion(self):
        newest=self.media("new.bak",2)
        older=self.media("old.bak",2.25)
        legacy=self.root/"legacy.bak"
        legacy.write_bytes(b"legacy")
        policy=BackupPolicy(keep_daily=1,keep_weekly=1,keep_monthly=1,
                            min_free_bytes=10**30)
        health=policy_health(self.root,"ERP_LAB",policy,self.now)
        self.assertTrue(health["due"])
        self.assertIn("BACKUP_OVERDUE",health["warnings"])
        self.assertIn("LOW_DISK_SPACE",health["warnings"])
        self.assertIn("EXTERNAL_COPY_NOT_CONFIRMED",health["warnings"])
        self.assertEqual(health["retention"]["review_candidates"],["old.bak"])
        self.assertFalse(health["retention"]["automatic_delete"])
        self.assertTrue(all(p.is_file() for p in (newest,older,legacy)))
        self.assertEqual(health["verification_scope"],"RECORDED_ONLY_NOT_REHASHED")

    def test_newest_never_retention_candidate_and_wrong_db_ignored(self):
        p=self.media("new.bak",0)
        records=recorded_backups(self.root,"ERP_LAB",self.now)
        self.assertEqual(retention_plan(records,BackupPolicy()),[])
        self.assertEqual(recorded_backups(self.root,"OTHER",self.now),[])
        self.assertTrue(p.is_file())

    def test_local_lock_excludes_second_process_handle(self):
        with backup_operation_lock(self.root):
            with self.assertRaises(BackupBusyError):
                with backup_operation_lock(self.root):
                    self.fail("unexpected concurrent recovery")
        with backup_operation_lock(self.root):
            pass

    def test_schedule_off_and_actor_denied(self):
        service=Mock(is_demo=False)
        self.assertEqual(run_due(service,BackupPolicy(),1),"DISABLED")
        service._create_backup.assert_not_called()
        service.store.get_active_user_by_id.return_value=None
        with self.assertRaises(ValueError):
            run_due(service,BackupPolicy(enabled=True),1)
        service._create_backup.assert_not_called()

    def test_due_failure_is_recorded_and_no_existing_media_deleted(self):
        svc=Mock(is_demo=False,backup_dir=self.root,
                 settings=SimpleNamespace(sql=SimpleNamespace(server="LAB",database="ERP_LAB")))
        svc.store.get_active_user_by_id.return_value={"user_id":1}
        svc._create_backup.side_effect=RuntimeError("injected")
        media=self.root/"old.bak"
        media.write_bytes(b"old")
        with patch("app.backup_policy_cli.has_permission",return_value=True):
            with self.assertRaises(RuntimeError):
                run_due(svc,BackupPolicy(enabled=True,min_free_bytes=1),1)
        self.assertEqual(json.loads(state_path(svc).read_text(encoding="utf-8"))["status"],"FAILED")
        self.assertEqual(media.read_bytes(),b"old")
