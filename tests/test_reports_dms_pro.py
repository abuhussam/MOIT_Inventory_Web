"""Automated verification tests for Reports & DMS Pro (Operational Phase 2)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class TestReportsAndDmsProPhase2(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.state = SecurityStateStore(Path(self._tmp.name) / "state.json")
        self.store = DemoDataStore()
        self.cfg = AppSettings(mode="demo")
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.state)
        self.admin = TestClient(self.app)
        self.assertEqual(self.admin.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).status_code, 200)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_logo_persistence_and_advanced_tx_summary_filters(self) -> None:
        sample_logo = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        put = self.admin.put("/api/reports/print-settings", json={
            "header": {"company_name": "وزارة الصناعة", "logo_data_url": sample_logo},
            "signatories": [{"title": "المدير", "person_name": "أحمد"}],
        })
        self.assertEqual(put.status_code, 200)
        got = self.admin.get("/api/reports/print-settings").json()
        self.assertEqual(got["header"]["logo_data_url"], sample_logo)

        # Advanced filter: vehicle_id=1 & oil_only=true returns only the oil-change transaction
        res = self.admin.get("/api/reports/transactions-summary?date_from=2026-01-01&date_to=2026-12-31&vehicle_id=1&oil_only=true")
        self.assertEqual(res.status_code, 200)
        self.assertGreaterEqual(res.json()["total_count"], 1)
        self.assertIn("total_lines", res.json())

    def test_dms_move_document_password_lifecycle_and_folder_group_perms(self) -> None:
        # Move document 1 from folder 2 to folder 3
        mv = self.admin.put("/api/archive/documents/1/move", json={"folder_id": 3})
        self.assertEqual(mv.status_code, 200)
        docs = self.admin.get("/api/archive/documents?folder_id=3").json()["items"]
        self.assertTrue(any(d["document_id"] == 1 for d in docs))

        # Set password on document 1 -> verify locked -> remove password -> verify open
        lk = self.admin.put("/api/archive/documents/1/password", json={"password": "TempLock#1"})
        self.assertEqual(lk.status_code, 200)
        self.assertTrue(lk.json()["is_protected"])
        self.assertEqual(self.admin.get("/api/archive/files/1").status_code, 400)
        self.assertEqual(self.admin.post("/api/archive/files/1/unlock", json={"password":"TempLock#1"}).status_code, 200)

        unlk = self.admin.put("/api/archive/documents/1/password", json={"password": None})
        self.assertEqual(unlk.status_code, 200)
        self.assertFalse(unlk.json()["is_protected"])
        self.assertEqual(self.admin.get("/api/archive/files/1").status_code, 200)

        # Folder-to-Group permissions
        gp = self.admin.post("/api/archive/folders/3/permissions", json={"group_id": 2, "can_view": True, "can_upload": True, "can_delete": False})
        self.assertEqual(gp.status_code, 200)
        lst = self.admin.get("/api/archive/folders/3/permissions").json()["items"]
        self.assertEqual(len(lst), 1)
        self.assertTrue(lst[0]["can_upload"])


if __name__ == "__main__":
    unittest.main()
