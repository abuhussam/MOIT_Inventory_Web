"""Pass 4 Ultimate Sealed Production Tests (v6.5 Final Sealed)."""
from __future__ import annotations

import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class Pass4UltimateSealedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore()
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)

    def test_archive_upload_sanitizes_filename_and_blocks_oversized(self) -> None:
        svc = self.app.state.archive_svc
        fid = svc.list_folders()[0]["folder_id"]
        doc = svc.save_document(
            payload={"folder_id": fid, "title": "وثيقة اختبار تعقيم", "doc_type": "مذكرة", "confidentiality": 0},
            file_name="..\\..\\windows\\system32\\official_memo.pdf",
            file_bytes=b"%PDF-1.4 clean",
            actor_id=1,
        )
        # Verify stored file_name is sanitized
        frec = next(f for f in self.store.archive_files if f["document_id"] == doc["document_id"])
        self.assertEqual(frec["file_name"], "official_memo.pdf")

        with self.assertRaises(ValueError):
            svc.save_document(
                payload={"folder_id": fid, "title": "ملف ضخم", "doc_type": "مذكرة", "confidentiality": 0},
                file_name="huge.bin",
                file_bytes=b"0" * (25 * 1024 * 1024 + 1),
                actor_id=1,
            )

    def test_global_exception_handlers_registered(self) -> None:
        base = Path(__file__).resolve().parent.parent
        m = (base / "app/main.py").read_text(encoding="utf-8")
        self.assertIn("@app.exception_handler(ValueError)", m)
        self.assertIn("@app.exception_handler(KeyError)", m)
        self.assertIn("@app.exception_handler(PermissionError)", m)

    def test_windows_launchers_strict_crlf_and_arabic_path_safe(self) -> None:
        base = Path(__file__).resolve().parent.parent
        ia = (base / "install_autostart.bat").read_text(encoding="utf-8")
        self.assertIn("[char]34", ia)
        self.assertIn("Get-Location", ia)
        for ext in ("*.bat", "*.vbs"):
            for f in base.glob(ext):
                raw = f.read_bytes()
                self.assertIn(b"\r\n", raw, f"Missing CRLF in {f.name}")
                self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"Stray LF in {f.name}")


if __name__ == "__main__":
    unittest.main()
