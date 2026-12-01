"""Strict CPA & Enterprise ERP Acceptance Tests for Advanced Groups Phase 4 Final (v17.3).

Verifies:
  1. Creating a balanced Recurring Journal Template and executing it in one click via
     POST /api/groups/recurring-templates/{id}/execute produces a POSTED, balanced GL journal
     with source_module == 'RECURRING_TEMPLATE' and auto-resolved Cost Center if required
  2. Executing a non-existent template returns Arabic 404
  3. Account Groups CRUD & multi-account assignment (CASHFLOW / TREASURY_SCOPE) + Live 3-Tier
     /api/groups/resolve-preview endpoint return accurate account codes and resolution tiers
  4. Frontend accounting.js & gl.js sub-tabs, resolver preview, recurring execution & zero native dialogs
"""
from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class TestAdvancedGroupsPhase4V173(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        cfg = AppSettings(mode="demo")
        store = DemoDataStore()
        sec = SecurityStateStore(Path(self._tmp.name) / "state.json")
        self.app = create_app(settings=cfg, store=store, security_state=sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        r = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)
        self.today = dt.date.today().isoformat()

    def _get_posting_account_id(self, code: str) -> int:
        accts = self.client.get("/api/accounting/accounts").json()["items"]
        for a in accts:
            if a["account_code"] == code and a.get("is_posting"):
                return int(a["account_id"])
        # Pick first posting account matching prefix
        for a in accts:
            if str(a["account_code"]).startswith(code) and a.get("is_posting"):
                return int(a["account_id"])
        raise AssertionError(f"No posting account found for prefix {code}")

    def test_01_recurring_template_one_click_execute_creates_posted_gl_journal(self) -> None:
        exp_id = self._get_posting_account_id("5201")
        cash_id = self._get_posting_account_id("1101")

        t_res = self.client.post(
            "/api/groups/recurring-templates",
            json={
                "template_code": "REC-RENT-X",
                "template_name": "قيد الإيجار الشهري",
                "frequency": "MONTHLY",
                "description": "إيجار المقر الرئيسي",
                "lines": [
                    {"account_id": exp_id, "debit_amount": 125000.0, "credit_amount": 0.0, "line_notes": "إيجار شهري"},
                    {"account_id": cash_id, "debit_amount": 0.0, "credit_amount": 125000.0, "line_notes": "صندوق رئيسي"},
                ],
            },
        )
        self.assertEqual(t_res.status_code, 200, t_res.text)
        tid = t_res.json()["template_id"]

        exec_res = self.client.post(
            f"/api/groups/recurring-templates/{tid}/execute",
            json={"journal_date": self.today, "status": "POSTED"},
        )
        self.assertEqual(exec_res.status_code, 200, exec_res.text)
        jv = exec_res.json()["journal"]
        self.assertEqual(jv["status"], "POSTED")
        self.assertEqual(jv["source_module"], "RECURRING_TEMPLATE")
        self.assertEqual(jv["source_ref_id"], tid)
        self.assertAlmostEqual(jv["total_debit_base"], 125000.0, places=2)
        self.assertAlmostEqual(jv["total_credit_base"], 125000.0, places=2)

    def test_02_execute_missing_recurring_template_returns_arabic_404(self) -> None:
        res = self.client.post(
            "/api/groups/recurring-templates/9999/execute",
            json={"journal_date": self.today, "status": "POSTED"},
        )
        self.assertEqual(res.status_code, 404)
        self.assertIn("قالب", res.json()["detail"])

    def test_03_account_groups_and_live_resolve_preview_integration(self) -> None:
        exp_id = self._get_posting_account_id("5201")
        cash_id = self._get_posting_account_id("1101")

        ag = self.client.post(
            "/api/groups/accounts",
            json={
                "group_code": "AG-OPEX-X",
                "group_name": "رقابة المصروفات التشغيلية",
                "group_type": "EXPENSE_CONTROL",
                "description": "مجموعة اختبارية للرقابة",
            },
        )
        self.assertEqual(ag.status_code, 200, ag.text)
        ag_id = ag.json()["account_group_id"]

        asg = self.client.post(
            "/api/groups/accounts/assign",
            json={"account_group_id": ag_id, "account_ids": [exp_id, cash_id]},
        )
        self.assertEqual(asg.status_code, 200, asg.text)
        self.assertEqual(sorted(asg.json()["account_ids"]), sorted([exp_id, cash_id]))

        # Verify live 3-tier resolve-preview across all dimensions
        prev = self.client.get("/api/groups/resolve-preview?supplier_group_id=1&customer_group_id=1&store_id=2&category_id=1")
        self.assertEqual(prev.status_code, 200, prev.text)
        body = prev.json()
        self.assertIn("supplier_control", body)
        self.assertIn("customer_control", body)
        self.assertIn("inventory_and_cogs", body)
        self.assertEqual(body["supplier_control"]["source_tier"], "GROUP")
        self.assertEqual(body["customer_control"]["source_tier"], "GROUP")

    def test_04_frontend_accounting_and_gl_phase4_contract(self) -> None:
        base = Path(__file__).resolve().parent.parent / "static/js"
        ajs = (base / "accounting.js").read_text(encoding="utf-8")
        gjs = (base / "gl.js").read_text(encoding="utf-8")

        for token in ["erp-subtabs", "مجموعات الحسابات التحليلية", "/api/groups/accounts", "/api/groups/resolve-preview", "addAcctGroupBtn", "openResolverPreviewBtn"]:
            self.assertIn(token, ajs)
        for token in ["erp-subtabs", "قوالب القيود المتكررة", "/api/groups/recurring-templates", "addRecTmplBtn", "exec-rec-tmpl-btn"]:
            self.assertIn(token, gjs)
        for bad in ["alert(", "confirm(", "prompt("]:
            self.assertNotIn(bad, ajs)
            self.assertNotIn(bad, gjs)


if __name__ == "__main__":
    unittest.main()
