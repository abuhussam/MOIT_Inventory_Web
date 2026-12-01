"""Tests for Futuristic TreePro UI, Valid Demo PDFs, and Archive Password Lifecycle (v6.7)."""
from __future__ import annotations

import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class FuturisticTreeAndArchivePreviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore()
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)

    def test_demo_archive_pdfs_are_valid_renderable_pdfs(self) -> None:
        # Unprotected document 1
        r1 = self.client.get("/api/archive/files/1")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.headers.get("content-type"), "application/pdf")
        body = r1.content
        self.assertTrue(body.startswith(b"%PDF-1.4"))
        self.assertIn(b"/MediaBox", body)
        self.assertIn(b"xref", body)
        self.assertIn(b"%%EOF", body)
        self.assertGreater(len(body), 600)

    def test_document_password_set_enforce_update_and_remove_end_to_end(self) -> None:
        # 1. Initially doc 1 is unprotected -> file 1 opens without password
        self.assertEqual(self.client.get("/api/archive/files/1").status_code, 200)

        # 2. Set password 'Secret@99' on doc 1
        r_set = self.client.put("/api/archive/documents/1/password", json={"password": "Secret@99"})
        self.assertEqual(r_set.status_code, 200)
        self.assertTrue(r_set.json()["is_protected"])

        # 3. Verify list_documents shows is_protected=True and primary_file_ext='.pdf'
        docs = self.client.get("/api/archive/documents").json()["items"]
        d1 = next(d for d in docs if d["document_id"] == 1)
        self.assertTrue(d1["is_protected"])
        self.assertEqual(d1["primary_file_ext"], ".pdf")

        # 4. Opening without password or wrong password MUST fail with 400 (Arabic message)
        r_no = self.client.get("/api/archive/files/1")
        self.assertEqual(r_no.status_code, 400)
        self.assertIn("كلمة مرور", r_no.json()["detail"])

        r_bad = self.client.post("/api/archive/files/1/unlock", json={"password": "wrong"})
        self.assertEqual(r_bad.status_code, 400)

        # 5. Opening with correct password MUST succeed with 200
        self.assertEqual(self.client.post("/api/archive/files/1/unlock", json={"password": "Secret@99"}).status_code, 200)
        r_ok = self.client.get("/api/archive/files/1")
        self.assertEqual(r_ok.status_code, 200)

        # 6. Removing password (null) -> opens without password again
        r_rem = self.client.put("/api/archive/documents/1/password", json={"password": None})
        self.assertEqual(r_rem.status_code, 200)
        self.assertFalse(r_rem.json()["is_protected"])
        self.assertEqual(self.client.get("/api/archive/files/1").status_code, 200)

    def test_futuristic_tree_wired_across_archive_stores_and_categories(self) -> None:
        base = Path(__file__).resolve().parent.parent
        idx = (base / "static/index.html").read_text(encoding="utf-8")
        self.assertIn("tree-pro.js?v=", idx)
        arc = (base / "static/js/archive.js").read_text(encoding="utf-8")
        self.assertIn("window.TreePro.render", arc)
        self.assertIn("openPasswordLockModal", arc)
        ms = (base / "static/js/master.js").read_text(encoding="utf-8")
        self.assertEqual(ms.count("window.TreePro.render"), 2)


if __name__ == "__main__":
    unittest.main()
