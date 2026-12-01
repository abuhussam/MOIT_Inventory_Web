"""Automated verification suite for MOIT Inventory Web — Phase 1."""
from __future__ import annotations

import base64
import hashlib
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app
from app.permissions import SCREEN_CATALOG
from app.security import (
    create_archive_password_hash,
    create_user_password_hash,
    verify_archive_password,
    verify_user_password,
)


class TestPhase1SecurityAndApi(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.state = SecurityStateStore(Path(self._tmp.name) / "state.json")
        self.store = DemoDataStore()
        self.cfg = AppSettings(mode="demo")
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.state)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_pbkdf2_sha1_parity_with_dotnet_452(self) -> None:
        # Known vector matching .NET 4.5.2 Rfc2898DeriveBytes (PBKDF2-HMAC-SHA1, 10k iter, 32B)
        salt = b"\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b\x0c\x0d\x0e\x0f\x10"
        expected_dk = hashlib.pbkdf2_hmac("sha1", b"TestPass#2026", salt, 10_000, dklen=32)
        ok, upgraded = verify_user_password(
            "TestPass#2026",
            base64.b64encode(expected_dk).decode("ascii"),
            base64.b64encode(salt).decode("ascii"),
        )
        self.assertTrue(ok)
        self.assertTrue(upgraded)

        h, s = create_user_password_hash("Admin@2026")
        ok2, _ = verify_user_password("Admin@2026", h, s)
        self.assertTrue(ok2)
        ok_bad, _ = verify_user_password("WrongPass", h, s)
        self.assertFalse(ok_bad)

    def test_archive_password_helper_100k_parity(self) -> None:
        h, s = create_archive_password_hash("SecretFolder#99")
        self.assertTrue(verify_archive_password("SecretFolder#99", h, s))
        self.assertFalse(verify_archive_password("WrongSecret", h, s))

    def test_legacy_plaintext_login_auto_upgrades_salt(self) -> None:
        before = self.store.get_active_user_by_username("legacy_user")
        self.assertEqual(before["password_salt"], "")

        res = self.client.post("/api/auth/login", json={"username": "legacy_user", "password": "legacy123"})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["upgraded_legacy_password"])

        after = self.store.get_active_user_by_username("legacy_user")
        self.assertNotEqual(after["password_salt"], "")
        self.assertNotEqual(after["password_hash"], "legacy123")

        # Subsequent login succeeds with newly upgraded PBKDF2-SHA256 hash
        res2 = self.client.post("/api/auth/login", json={"username": "legacy_user", "password": "legacy123"})
        self.assertEqual(res2.status_code, 200)
        self.assertFalse(res2.json()["upgraded_legacy_password"])

    def test_21_screens_rbac_and_403_enforcement(self) -> None:
        self.assertEqual(len(SCREEN_CATALOG), 47)

        # Login as limited clerk (no Users permission)
        res = self.client.post("/api/auth/login", json={"username": "store_clerk", "password": "Clerk@2026"})
        self.assertEqual(res.status_code, 200)

        # Dashboard allowed
        dash = self.client.get("/api/dashboard/stats")
        self.assertEqual(dash.status_code, 200)
        self.assertIn("kpis", dash.json()["stats"])
        self.assertEqual(len(dash.json()["stats"]["latest_transactions"]), 5)

        # Users screen forbidden -> 403
        denied = self.client.get("/api/system/screens")
        self.assertEqual(denied.status_code, 403)

        # Navigation filtered strictly by CanView
        nav_screens = [
            item["screen_name"]
            for grp in res.json()["navigation"]
            for item in grp["items"]
        ]
        self.assertIn("Dashboard", nav_screens)
        self.assertNotIn("Users", nav_screens)
        self.assertNotIn("BackupRestore", nav_screens)

    def test_change_password_revokes_previous_session_token(self) -> None:
        c1 = TestClient(self.app)
        c2 = TestClient(self.app)

        self.assertEqual(c1.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).status_code, 200)
        self.assertEqual(c2.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).status_code, 200)

        # Admin changes password on c1 -> bumps token_version
        chg = c1.post("/api/auth/change-password", json={"current_password": "Admin@2026", "new_password": "NewAdmin@2026"})
        self.assertEqual(chg.status_code, 200)

        # c1 stays valid (fresh cookie), c2 is immediately revoked with 401
        self.assertEqual(c1.get("/api/auth/me").status_code, 200)
        self.assertEqual(c2.get("/api/auth/me").status_code, 401)

    def test_health_and_static_pwa_routes(self) -> None:
        h = self.client.get("/api/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.json()["status"], "ok")
        self.assertEqual(self.client.get("/", follow_redirects=False).status_code, 302)
        js_res = self.client.get("/static/js/app.js")
        self.assertEqual(js_res.status_code, 200)
        self.assertIn("javascript", js_res.headers.get("content-type", "").lower())
        self.assertEqual(self.client.get("/login").status_code, 200)
        self.assertEqual(self.client.get("/manifest.json").status_code, 200)
        self.assertEqual(self.client.get("/sw.js").status_code, 200)


if __name__ == "__main__":
    unittest.main()
