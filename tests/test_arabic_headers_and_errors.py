"""Tests for RFC 5987 Arabic Filenames in Content-Disposition & Arabic Error Localization (v6.6)."""
from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class ArabicHeadersAndErrorLocalizationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore()
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)

    def test_archive_arabic_filename_unlock_and_stream_no_latin1_crash(self) -> None:
        svc = self.app.state.archive_svc
        fid = svc.list_folders()[0]["folder_id"]
        doc = svc.save_document(
            payload={
                "folder_id": fid,
                "title": "فققققق",
                "doc_type": "مذكرة رسمية",
                "confidentiality": 0,
                "password": "123",
            },
            file_name="فققققق.pdf",
            file_bytes=b"%PDF-1.4 arabic filename test",
            actor_id=1,
        )
        file_rec = next(f for f in self.store.archive_files if f["document_id"] == doc["document_id"])
        url = f"/api/archive/files/{file_rec['file_id']}"
        self.assertEqual(self.client.post(url + "/unlock", json={"password": "123"}).status_code, 200)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200, r.text)
        cd = r.headers.get("content-disposition", "")
        self.assertIn("filename*=UTF-8''", cd)
        # Ensure header is strictly latin-1 encodable
        cd.encode("latin-1")

    def test_transaction_attachment_arabic_filename_streams_cleanly(self) -> None:
        tx_id = self.app.state.ops_svc.list_transactions()[0]["trans_id"]
        att = self.app.state.ops_svc.add_attachment(tx_id, "فاتورة_صرف_عربية.pdf", b"%PDF-1.4 tx att", 1)
        r = self.client.get(f"/api/ops/attachments/{att['attachment_id']}")
        self.assertEqual(r.status_code, 200, r.text)
        cd = r.headers.get("content-disposition", "")
        self.assertIn("filename*=UTF-8''", cd)
        cd.encode("latin-1")

    def test_404_and_422_return_arabic_messages(self) -> None:
        r404 = self.client.get("/api/nonexistent-endpoint-check")
        self.assertEqual(r404.status_code, 404)
        self.assertIn("غير موجود", r404.json().get("detail", ""))

        r422 = self.client.post("/api/auth/login", json={})
        self.assertEqual(r422.status_code, 422)
        self.assertIn("يرجى التحقق", r422.json().get("detail", ""))


if __name__ == "__main__":
    unittest.main()
