"""Strict Acceptance Tests for v19.0 Phase 5 — Optional Maker-Checker & Simplified Accountant Guide."""
from __future__ import annotations

import datetime as dt
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings
from app.main import create_app


BASE_DIR = Path(__file__).resolve().parent.parent


class TestV190Phase5ApprovalsGuide(unittest.TestCase):
    def _new_app(self):
        return create_app(AppSettings(mode="demo"))

    def _login(self, client: TestClient, username: str = "admin", password: str = "Admin@2026") -> None:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(r.status_code, 200, r.text)

    def _sample_journal_payload(self, client: TestClient, amount: float = 5000.0):
        today = dt.date.today().strftime("%Y-%m-%d")
        br = client.get("/api/accounting/branches").json()["items"][0]
        cur = [c for c in client.get("/api/accounting/currencies").json()["items"] if c.get("is_base")][0]
        accs = client.get("/api/accounting/accounts").json()["items"]
        cash = next(a for a in accs if a["account_code"] == "1105")
        cap = next(a for a in accs if a["account_code"] == "3101")
        return {
            "journal_date": today,
            "description": f"قيد اختبار اعتماد مزدوج بمبلغ {amount}",
            "branch_id": br["branch_id"],
            "source_module": "MANUAL",
            "status": "POSTED",
            "lines": [
                {"account_id": cash["account_id"], "currency_id": cur["currency_id"], "exchange_rate": 1.0, "debit_foreign": amount, "credit_foreign": 0.0},
                {"account_id": cap["account_id"], "currency_id": cur["currency_id"], "exchange_rate": 1.0, "debit_foreign": 0.0, "credit_foreign": amount},
            ],
        }

    def test_01_maker_checker_disabled_allows_direct_posting(self) -> None:
        app = self._new_app()
        client = TestClient(app)
        self._login(client)
        # Default TRADING_SME has mod_maker_checker = False
        r = client.post("/api/gl/journals", json=self._sample_journal_payload(client, 5000.0))
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertFalse(data.get("pending_approval", False))
        self.assertEqual(data["journal"]["status"], "POSTED")

    def test_02_maker_checker_enabled_above_threshold_holds_draft_and_blocks_self_approval_403(self) -> None:
        app = self._new_app()
        maker = TestClient(app)
        self._login(maker, "admin", "Admin@2026")

        # Enable Maker-Checker with threshold 1000
        cur = maker.get("/api/policies/effective").json()
        r_pol = maker.put(
            "/api/policies",
            json={
                "expected_revision": cur["revision"],
                "values": {"mod_maker_checker": True, "maker_checker_threshold": "1000.0000"},
            },
        )
        self.assertEqual(r_pol.status_code, 200, r_pol.text)

        # Create a second authorized Checker user with ApprovalsCenter edit permission
        r_u = maker.post(
            "/api/master/users",
            json={"username": "checker_mgr", "full_name": "المدير المراجع", "password": "Checker@2026", "is_active": True},
        )
        self.assertEqual(r_u.status_code, 200, r_u.text)
        checker_uid = (r_u.json().get("item") or r_u.json())["user_id"]
        mat = maker.get(f"/api/master/users/{checker_uid}/permissions").json()["items"]
        for row in mat:
            if row["screen_name"] in ("Dashboard", "ApprovalsCenter", "GeneralJournal"):
                row["can_view"] = True
                row["can_edit"] = True
        r_perm = maker.put(f"/api/master/users/{checker_uid}/permissions", json={"permissions": mat})
        self.assertEqual(r_perm.status_code, 200, r_perm.text)

        # Maker submits manual journal of 5000 (>= threshold 1000) -> held as DRAFT + PENDING approval!
        r_j = maker.post("/api/gl/journals", json=self._sample_journal_payload(maker, 5000.0))
        self.assertEqual(r_j.status_code, 200, r_j.text)
        body = r_j.json()
        self.assertTrue(body.get("pending_approval"))
        self.assertEqual(body["journal"]["status"], "DRAFT")
        req_id = body["approval_request"]["request_id"]
        jv_id = body["journal"]["journal_id"]

        # Maker attempts self-approval -> STRICTLY BLOCKED (HTTP 403)!
        r_self = maker.post(f"/api/approvals/{req_id}/approve", json={"decision_note": "محاولة اعتماد ذاتي"})
        self.assertEqual(r_self.status_code, 403)

        # Second user (Checker) logs in and approves -> journal promoted to POSTED!
        checker = TestClient(app)
        self._login(checker, "checker_mgr", "Checker@2026")
        r_ok = checker.post(f"/api/approvals/{req_id}/approve", json={"decision_note": "معتمد بعد المراجعة"})
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        self.assertEqual(r_ok.json()["item"]["status"], "APPROVED")
        self.assertEqual(r_ok.json()["executed"]["status"], "POSTED")

        # Verify journal is now POSTED in GL
        jv_after = maker.get(f"/api/gl/journals/{jv_id}").json()
        self.assertEqual(jv_after["status"], "POSTED")

    def test_03_maker_checker_below_threshold_posts_directly_and_rejection_requires_reason(self) -> None:
        app = self._new_app()
        maker = TestClient(app)
        self._login(maker, "admin", "Admin@2026")

        cur = maker.get("/api/policies/effective").json()
        maker.put(
            "/api/policies",
            json={"expected_revision": cur["revision"], "values": {"mod_maker_checker": True, "maker_checker_threshold": "1000.0000"}},
        )

        # Amount 500 < threshold 1000 => posts directly!
        r_small = maker.post("/api/gl/journals", json=self._sample_journal_payload(maker, 500.0))
        self.assertEqual(r_small.status_code, 200, r_small.text)
        self.assertFalse(r_small.json().get("pending_approval", False))
        self.assertEqual(r_small.json()["journal"]["status"], "POSTED")

        # Amount 2000 >= threshold => held as PENDING; Checker rejecting without reason fails (400), with reason succeeds!
        r_big = maker.post("/api/gl/journals", json=self._sample_journal_payload(maker, 2000.0))
        req_id = r_big.json()["approval_request"]["request_id"]

        r_u = maker.post("/api/master/users", json={"username": "checker2", "full_name": "مراجع 2", "password": "Checker@2026", "is_active": True})
        uid2 = (r_u.json().get("item") or r_u.json())["user_id"]
        mat = maker.get(f"/api/master/users/{uid2}/permissions").json()["items"]
        for row in mat:
            if row["screen_name"] in ("Dashboard", "ApprovalsCenter"):
                row["can_view"] = True
                row["can_edit"] = True
        maker.put(f"/api/master/users/{uid2}/permissions", json={"permissions": mat})

        checker2 = TestClient(app)
        self._login(checker2, "checker2", "Checker@2026")
        self.assertEqual(checker2.post(f"/api/approvals/{req_id}/reject", json={"decision_note": ""}).status_code, 400)
        r_rej = checker2.post(f"/api/approvals/{req_id}/reject", json={"decision_note": "نقص مرفق الفاتورة"})
        self.assertEqual(r_rej.status_code, 200, r_rej.text)
        self.assertEqual(r_rej.json()["item"]["status"], "REJECTED")

    def test_04_accountant_guide_endpoint_reflects_live_policies(self) -> None:
        app = self._new_app()
        client = TestClient(app)
        self._login(client)
        r = client.get("/api/approvals/guide")
        self.assertEqual(r.status_code, 200, r.text)
        g = r.json()
        self.assertEqual(g["version"], "v19.0")
        self.assertGreaterEqual(len(g["sections"]), 6)

    def test_05_sql_023_registered_and_rbac_enforced(self) -> None:
        from app.db_bootstrap import MIGRATIONS

        self.assertIn("023_MakerChecker.sql", MIGRATIONS)
        sql_txt = (BASE_DIR / "sql" / "023_MakerChecker.sql").read_text(encoding="utf-8")
        for tok in ("dbo.ApprovalRequests", "IX_ApprovalRequests_Status", "THROW 51023"):
            self.assertIn(tok, sql_txt)

        app = self._new_app()
        client = TestClient(app)
        self._login(client, "store_clerk", "Clerk@2026")
        self.assertEqual(client.get("/api/approvals").status_code, 403)
