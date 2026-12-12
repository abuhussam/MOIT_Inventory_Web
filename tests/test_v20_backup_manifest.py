import json
import tempfile
import unittest
from pathlib import Path
from app.backup_store import backup_digest, write_backup_manifest, verify_backup_manifest


class BackupManifestTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"ERP_LAB.bak"

    def test_missing_or_empty_never_verified(self):
        for exists in (False, True):
            if exists:
                self.path.touch()
            with self.assertRaises(RuntimeError):
                write_backup_manifest(self.path,"ERP_LAB")
        self.assertFalse(self.path.with_suffix(".bak.manifest.json").exists())

    def test_manifest_roundtrip_and_tamper(self):
        self.path.write_bytes(b"abc")
        result=write_backup_manifest(self.path,"ERP_LAB")
        self.assertEqual(result["sha256"],"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        self.assertEqual(result["size_bytes"],3)
        self.assertFalse(result["restore_tested"])
        verify_backup_manifest(self.path,"erp_lab")
        self.path.write_bytes(b"abd")
        with self.assertRaises(ValueError):
            verify_backup_manifest(self.path,"ERP_LAB")

    def test_legacy_media_still_allowed_to_sql_preflight(self):
        self.path.write_bytes(b"legacy fixture, not SQL media")
        verify_backup_manifest(self.path,"ERP_LAB")

    def test_wrong_identity_and_corrupt_sidecar(self):
        self.path.write_bytes(b"abc")
        write_backup_manifest(self.path,"ERP_LAB")
        with self.assertRaises(ValueError):
            verify_backup_manifest(self.path,"OTHER_DB")
        self.path.with_suffix(".bak.manifest.json").write_text("[]",encoding="utf-8")
        with self.assertRaises(ValueError):
            verify_backup_manifest(self.path,"ERP_LAB")
