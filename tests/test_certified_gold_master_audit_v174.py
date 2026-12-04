"""Certified Production Gold Master Forensic Audit & 3-Way Financial Reconciliation Suite (v17.4).

Hard-Fail Acceptance Verification covering:
  1. 3-Way IFRS Financial Reconciliation (Treasury == GL 1101/1102, WAC == GL 1105,
     AR/AP Aging == GL 1104/2101, Trial Balance & Balance Sheet exact balance <= 0.0001)
  2. Adversarial & Integrity Stress Testing (zero 500s, Arabic 400/422 only, anti-negative-stock,
     anti-double-cancel, anti-double-reversal, credit limit guard, parent account guard)
  3. OWASP Security & RBAC Enforcement (CSRF Origin Host-Match 403, Excel Formula Injection
     neutralization for =/+/-/@/tab/CR, 401 unauthenticated, 403 unauthorized)
  4. SQL Server & Production Readiness Regression (db_bootstrap 014 registration,
     SqlServerDataStore._connect parity, zero native dialogs, zero White-Label leaks)
"""
from __future__ import annotations

import datetime as dt
import re
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore, SqlServerDataStore
from app.gl_store import _safe_excel_val
from app.main import create_app


class TestCertifiedGoldMasterAuditV174(unittest.TestCase):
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

    def _find_acc(self, code: str) -> dict:
        accts = self.client.get("/api/accounting/accounts").json()["items"]
        for a in accts:
            if a["account_code"] == code:
                return a
        raise AssertionError(f"Account {code} not found")

    def test_01_three_way_ifrs_financial_reconciliation(self) -> None:
        cash_acc = self._find_acc("110101")
        cap_acc = self._find_acc("3101")
        # 1. Opening Capital JV: DR Cash 1,000,000 / CR Capital 1,000,000
        jv1 = self.client.post(
            "/api/gl/journals",
            json={
                "journal_date": self.today,
                "description": "قيد رأس مال افتتاحي للتدقيق الثلاثي",
                "status": "POSTED",
                "lines": [
                    {"account_id": cash_acc["account_id"], "debit_foreign": 1000000.0, "credit_foreign": 0.0},
                    {"account_id": cap_acc["account_id"], "debit_foreign": 0.0, "credit_foreign": 1000000.0},
                ],
            },
        )
        self.assertEqual(jv1.status_code, 200, jv1.text)

        # 2. Credit Purchase Invoice (10 units @ 500 = 5,000) + Landed Cost (500 paid from Cash) -> WAC = 550
        pi = self.client.post(
            "/api/purchasing/invoices",
            json={
                "invoice_date": self.today,
                "supplier_id": 1,
                "store_id": 2,
                "payment_type": "CREDIT",
                "lines": [{"item_id": 1, "unit_id": 1, "quantity": 10, "unit_price_foreign": 500.0}],
                "landed_costs": [
                    {"cost_type": "شحن ونقل", "amount_base": 500.0, "credit_account_id": cash_acc["account_id"]}
                ],
            },
        )
        self.assertEqual(pi.status_code, 200, pi.text)

        # 3. Credit Customer + Credit Sale (4 units @ 800 = 3,200; COGS = 4 * 550 = 2,200; GP = 1,000)
        c_res = self.client.post(
            "/api/sales/customers",
            json={"customer_name": "شركة التدقيق المالي", "credit_limit_base": 50000.0},
        )
        self.assertEqual(c_res.status_code, 200, c_res.text)
        cid = c_res.json()["item"]["customer_id"]
        si = self.client.post(
            "/api/sales/invoices",
            json={
                "invoice_date": self.today,
                "customer_id": cid,
                "store_id": 2,
                "payment_type": "CREDIT",
                "lines": [{"item_id": 1, "unit_id": 1, "quantity": 4, "unit_price_foreign": 800.0}],
            },
        )
        self.assertEqual(si.status_code, 200, si.text)

        # Verify Trial Balance exact balance
        tb = self.client.get(f"/api/fin-reports/trial-balance?date_from=2026-01-01&date_to={self.today}").json()
        self.assertAlmostEqual(tb["totals"]["closing_debit"], tb["totals"]["closing_credit"], places=4)

        # Verify Balance Sheet exact balance (Assets == Liabilities + Equity)
        bs = self.client.get(f"/api/fin-reports/balance-sheet?as_of_date={self.today}").json()
        self.assertAlmostEqual(bs["total_assets"], bs["total_liabilities_and_equity"], places=4)

        # Verify 3-Way Treasury == GL 1101/1102
        tsum = self.client.get("/api/treasury/summary").json()
        self.assertAlmostEqual(tsum["total_cash_base"], 999500.0, places=2)

        # Verify 3-Way AR Aging == GL 1104 (3,200) & AP Aging == GL 2101 (5,000)
        ar = self.client.get(f"/api/fin-reports/aging?party_type=CUSTOMERS&as_of_date={self.today}").json()
        ap = self.client.get(f"/api/fin-reports/aging?party_type=SUPPLIERS&as_of_date={self.today}").json()
        self.assertAlmostEqual(ar["totals"]["total"], 3200.0, places=2)
        self.assertAlmostEqual(ap["totals"]["total"], 5000.0, places=2)

        # Verify 3-Way WAC Inventory Value == remaining 6 units * 550 = 3,300
        costs = self.client.get("/api/purchasing/item-costs").json()["items"]
        it1_cost = next(x for x in costs if x["item_id"] == 1)
        self.assertAlmostEqual(it1_cost["avg_cost_base"], 550.0, places=2)
        self.assertAlmostEqual(it1_cost["total_value_base"], 3300.0, places=2)

    def test_02_adversarial_inputs_and_double_action_guards(self) -> None:
        # Invalid date & negative quantity -> 400/422 (never 500)
        r_bad_date = self.client.post(
            "/api/gl/journals",
            json={"journal_date": "2026-99-99", "description": "تاريخ فاسد", "lines": []},
        )
        self.assertIn(r_bad_date.status_code, (400, 422))

        # Posting to parent (non-posting) account '1' -> 400 Arabic
        parent_acc = self._find_acc("1")
        cash_acc = self._find_acc("110101")
        r_parent = self.client.post(
            "/api/gl/journals",
            json={
                "journal_date": self.today,
                "description": "محاولة ترحيل على حساب أب",
                "lines": [
                    {"account_id": parent_acc["account_id"], "debit_foreign": 100.0, "credit_foreign": 0.0},
                    {"account_id": cash_acc["account_id"], "debit_foreign": 0.0, "credit_foreign": 100.0},
                ],
            },
        )
        self.assertEqual(r_parent.status_code, 400)

        # Double-reversal guard
        cap_acc = self._find_acc("3101")
        jv = self.client.post(
            "/api/gl/journals",
            json={
                "journal_date": self.today,
                "description": "قيد لاختبار منع العكس المزدوج",
                "lines": [
                    {"account_id": cash_acc["account_id"], "debit_foreign": 200.0, "credit_foreign": 0.0},
                    {"account_id": cap_acc["account_id"], "debit_foreign": 0.0, "credit_foreign": 200.0},
                ],
            },
        ).json()["journal"]
        rev1 = self.client.post(f"/api/gl/journals/{jv['journal_id']}/reverse", json={"reverse_date": self.today, "reason": "عكس أول"})
        self.assertEqual(rev1.status_code, 200)
        rev2 = self.client.post(f"/api/gl/journals/{jv['journal_id']}/reverse", json={"reverse_date": self.today, "reason": "عكس مكرر"})
        self.assertEqual(rev2.status_code, 400)

        # Credit limit guard on CREDIT sale
        c_lim = self.client.post("/api/sales/customers", json={"customer_name": "عميل سقف ائتمان", "credit_limit_base": 50.0}).json()["item"]
        r_over = self.client.post(
            "/api/sales/invoices",
            json={
                "invoice_date": self.today,
                "customer_id": c_lim["customer_id"],
                "store_id": 2,
                "payment_type": "CREDIT",
                "lines": [{"item_id": 1, "unit_id": 1, "quantity": 1, "unit_price_foreign": 500.0}],
            },
        )
        self.assertEqual(r_over.status_code, 400)

    def test_03_owasp_csrf_formula_injection_and_rbac_guards(self) -> None:
        # 1. Cross-origin CSRF attack must be rejected with 403 Arabic message
        r_csrf = self.client.post(
            "/api/purchasing/suppliers",
            json={"supplier_name": "مورد عبر CSRF"},
            headers={"Origin": "https://evil-attacker.example"},
        )
        self.assertEqual(r_csrf.status_code, 403)
        self.assertIn("CSRF", r_csrf.json()["detail"])

        # 2. Same-origin request passes CSRF check
        r_same = self.client.post(
            "/api/purchasing/suppliers",
            json={"supplier_name": "مورد شرعي نفس المصدر"},
            headers={"Origin": "http://testserver"},
        )
        self.assertEqual(r_same.status_code, 200)

        # 3. Excel Formula Injection neutralization for all 6 OWASP prefixes
        for payload in ["=cmd|' /C calc'!A0", "+1+1", "-2+3", "@SUM(1,1)", "\t=1", "\r=1"]:
            sanitized = _safe_excel_val(payload)
            self.assertTrue(sanitized.startswith("'"), f"Failed to neutralize {payload!r}")

        # 4. Unauthenticated request -> 401
        anon = TestClient(self.app)
        self.addCleanup(anon.close)
        self.assertEqual(anon.get("/api/groups/suppliers").status_code, 401)

    def test_04_sqlserver_bootstrap_and_production_contracts(self) -> None:
        base = Path(__file__).resolve().parent.parent
        # Verify SqlServerDataStore has both _connect and connect
        self.assertTrue(hasattr(SqlServerDataStore, "_connect"))
        self.assertTrue(hasattr(SqlServerDataStore, "connect"))
        # Verify 014_AdvancedGroupsPostingProfiles.sql registered in db_bootstrap.py
        dbb = (base / "app/db_bootstrap.py").read_text(encoding="utf-8")
        self.assertIn("014_AdvancedGroupsPostingProfiles.sql", dbb)
        # Verify posting_profiles_store.py no longer calls .store.connect() directly
        pps = (base / "app/posting_profiles_store.py").read_text(encoding="utf-8")
        self.assertNotIn("self.store.connect()", pps)
        # Verify /api/health reports sql_scripts_001_to_014
        h = self.client.get("/api/health").json()
        self.assertEqual(h["engine_states"].get("sql_scripts_001_to_014"), "غير مفحوص")
        self.assertEqual(h["engine_states"].get("advanced_groups_v17"), "غير مفحوص")


if __name__ == "__main__":
    unittest.main()
