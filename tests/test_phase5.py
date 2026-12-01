"""Automated verification suite for MOIT Inventory Web — Phase 5 Gold Master (DMS, Backup & Concurrency)."""
from __future__ import annotations

import base64
import concurrent.futures
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class TestPhase5GoldMasterAndConcurrency(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.state = SecurityStateStore(Path(self._tmp.name) / "state.json")
        self.store = DemoDataStore()
        self.cfg = AppSettings(mode="demo")
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.state)
        self.admin = TestClient(self.app)
        self.clerk = TestClient(self.app)
        self.assertEqual(self.admin.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).status_code, 200)
        self.assertEqual(self.clerk.post("/api/auth/login", json={"username": "store_clerk", "password": "Clerk@2026"}).status_code, 200)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_dms_folder_and_document_100k_password_and_streaming(self) -> None:
        # Protected folder 4 has password 'Vault@2026'
        self.assertEqual(self.admin.post("/api/archive/folders/4/unlock", json={"password": "WrongPassword"}).status_code, 403)
        self.assertEqual(self.admin.post("/api/archive/folders/4/unlock", json={"password": "Vault@2026"}).status_code, 200)

        # Archive new protected PDF document
        pdf_bytes = b"%PDF-1.4 gold master archive document"
        up = self.admin.post("/api/archive/documents", json={
            "title": "عقد صيانة الأسطول 2026",
            "document_type": "عقد",
            "entity_name": "إدارة الحركة",
            "folder_id": 1,
            "confidentiality": "سري",
            "password": "DocLock#2026",
            "file_name": "fleet_contract.pdf",
            "content_base64": base64.b64encode(pdf_bytes).decode("ascii"),
        })
        self.assertEqual(up.status_code, 200)
        fid = up.json()["item"]["file_id"]

        # Opening without password or wrong password fails with 400
        self.assertEqual(self.admin.get(f"/api/archive/files/{fid}").status_code, 400)
        self.assertEqual(self.admin.post(f"/api/archive/files/{fid}/unlock", json={"password": "Wrong"}).status_code, 400)

        # Opening with correct password streams exact PDF + records OPENED audit
        self.assertEqual(self.admin.post(f"/api/archive/files/{fid}/unlock", json={"password": "DocLock#2026"}).status_code, 200)
        ok = self.admin.get(f"/api/archive/files/{fid}")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.content, pdf_bytes)
        self.assertIn("ETag", ok.headers)

        rep = self.admin.get("/api/archive/reports").json()
        self.assertTrue(any(a["action_type"] == "OPENED" for a in rep["audit_log"]))

    def test_archive_secret_and_security_groups_rbac(self) -> None:
        # Clerk has no Archive permission -> 403
        self.assertEqual(self.clerk.get("/api/archive/documents").status_code, 403)

        # Create security group & add/remove member
        g = self.admin.post("/api/archive/security-groups", json={"group_name": "فريق التدقيق الخاص", "description": "وصول مؤقت"})
        self.assertEqual(g.status_code, 200)
        gid = g.json()["item"]["group_id"]
        self.assertEqual(self.admin.post(f"/api/archive/security-groups/{gid}/members", json={"user_id": 2}).status_code, 200)
        self.assertEqual(self.admin.delete(f"/api/archive/security-groups/{gid}/members/2").status_code, 200)

    def test_backup_restore_and_strict_confirmation_gate(self) -> None:
        # Clerk forbidden from BackupRestore -> 403
        self.assertEqual(self.clerk.get("/api/backup/info").status_code, 403)

        # Admin creates backup & downloads local JSON snapshot
        bk = self.admin.post("/api/backup/create")
        self.assertEqual(bk.status_code, 200)
        self.assertTrue(bk.json()["backup"]["verified"])

        snap = self.admin.get("/api/backup/download-snapshot")
        self.assertEqual(snap.status_code, 200)
        self.assertIn(b"exported_at", snap.content)

        # Restore without exact 'RESTORE' phrase rejected with 400
        bad = self.admin.post("/api/backup/restore", json={"backup_path": "demo.bak", "confirm_phrase": "yes"})
        self.assertEqual(bad.status_code, 400)

        good = self.admin.post("/api/backup/restore", json={"backup_path": "demo.bak", "confirm_phrase": "RESTORE"})
        self.assertEqual(good.status_code, 200)

    def test_multi_user_concurrent_lan_requests(self) -> None:
        def worker(i: int) -> int:
            c = TestClient(self.app)
            r1 = c.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
            if r1.status_code != 200:
                return r1.status_code
            r2 = c.get("/api/dashboard/stats")
            r3 = c.get("/api/reports/stock-balances")
            r4 = c.get("/api/archive/folders")
            return 200 if (r2.status_code == 200 and r3.status_code == 200 and r4.status_code == 200) else 500

        with concurrent.futures.ThreadPoolExecutor(max_workers=7) as ex:
            results = list(ex.map(worker, range(7)))
        self.assertEqual(results, [200] * 7)


if __name__ == "__main__":
    unittest.main()
