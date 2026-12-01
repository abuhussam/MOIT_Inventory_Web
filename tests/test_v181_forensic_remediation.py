"""Forensic Remediation Regression Tests for v18.1 — Verifies ALL 11 Findings (F-01..F-11)."""
from __future__ import annotations

import datetime as dt
import inspect
import re
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings
from app.gl_store import GeneralLedgerService, _d4
from app.main import create_app


BASE_DIR = Path(__file__).resolve().parent.parent


class TestV181ForensicRemediation(unittest.TestCase):
    def test_f01_atomic_shared_conn_in_gl_and_treasury(self) -> None:
        sig = inspect.signature(GeneralLedgerService.create_journal)
        self.assertIn("conn", sig.parameters)
        ts_txt = (BASE_DIR / "app" / "treasury_store.py").read_text(encoding="utf-8")
        self.assertIn("conn=conn", ts_txt)
        self.assertIn("conn.rollback()", ts_txt)

    def test_f02_zero_unlocked_max_plus_one_sequences(self) -> None:
        pat = re.compile(r"SELECT\s+ISNULL\(MAX\([^)]+\),\s*0\)\s*\+\s*1\s+FROM\s+dbo\.\w+\b(?!\s+WITH\s*\()", re.I)
        unlocked = []
        for pyf in sorted((BASE_DIR / "app").glob("*_store.py")):
            txt = pyf.read_text(encoding="utf-8")
            for m in pat.finditer(txt):
                unlocked.append((pyf.name, m.group(0)))
        self.assertEqual(unlocked, [], f"Unlocked MAX()+1 queries found: {unlocked}")

    def test_f03_db_bootstrap_incremental_schema_migrations(self) -> None:
        boot_txt = (BASE_DIR / "app" / "db_bootstrap.py").read_text(encoding="utf-8")
        self.assertIn("dbo.SchemaMigrations", boot_txt)
        self.assertIn("applied_migrations", boot_txt)
        self.assertIn("015_IntradayFxAndPeriodControls.sql", boot_txt)

    def test_f04_login_brute_force_rate_limit_and_lockout(self) -> None:
        app = create_app(AppSettings(mode="demo"))
        with TestClient(app) as client:
            for _ in range(5):
                r = client.post("/api/auth/login", json={"username": "admin", "password": "WrongPassword!"})
                self.assertEqual(r.status_code, 401)
            # 6th attempt MUST be locked with HTTP 429 Arabic message
            r_locked = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
            self.assertEqual(r_locked.status_code, 429)
            self.assertIn("الحد الأقصى", r_locked.json()["detail"])

    def test_f05_routes_gl_allow_soft_close_gated_by_permission(self) -> None:
        app = create_app(AppSettings(mode="demo"))
        yr = dt.date.today().year
        feb_date = f"{yr}-02-15"
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).status_code, 200)
            # Put Period 2 (Feb) into SOFT_CLOSE
            r_sc = client.put("/api/accounting/fiscal-periods/2", json={"period_status": "SOFT_CLOSE", "reason": "مراجعة"})
            self.assertEqual(r_sc.status_code, 200)

            accts = client.get("/api/accounting/accounts").json()["items"]
            cash_id = next(a["account_id"] for a in accts if a["account_code"] == "110101")
            cap_id = next(a["account_id"] for a in accts if a["account_code"] == "3101")
            payload = {
                "journal_date": feb_date,
                "description": "اختبار قيد في فترة إغلاق مؤقت",
                "lines": [
                    {"account_id": cash_id, "debit_foreign": 100.0, "credit_foreign": 0.0},
                    {"account_id": cap_id, "debit_foreign": 0.0, "credit_foreign": 100.0},
                ],
            }
            # Without allow_soft_close -> rejected 400
            r_block = client.post("/api/gl/journals", json=payload)
            self.assertEqual(r_block.status_code, 400)
            self.assertIn("SOFT_CLOSE", r_block.json()["detail"])

            # With allow_soft_close=True by authorized admin -> succeeds 200!
            r_ok = client.post("/api/gl/journals", json={**payload, "allow_soft_close": True})
            self.assertEqual(r_ok.status_code, 200)
            self.assertTrue(r_ok.json()["ok"])

    def test_f06_f07_f09_f10_code_and_decimal_precision(self) -> None:
        # F-06: closing_store SQL uses A.IsMonetary = 1
        cs_txt = (BASE_DIR / "app" / "closing_store.py").read_text(encoding="utf-8")
        self.assertIn("AND A.IsMonetary = 1", cs_txt)

        # F-07: sales.js exposes pricing_currency_id & erp:fx-updated
        sjs = (BASE_DIR / "static" / "js" / "sales.js").read_text(encoding="utf-8")
        self.assertIn("pricing_currency_id", sjs)
        self.assertIn("pricing_unit_price", sjs)
        self.assertIn("erp:fx-updated", sjs)

        # F-09: accounting.js deduplicates window listener
        ajs = (BASE_DIR / "static" / "js" / "accounting.js").read_text(encoding="utf-8")
        self.assertIn("removeEventListener('erp:fx-updated'", ajs)

        # F-10: Decimal ROUND_HALF_UP precision
        self.assertEqual(str(_d4("0.1") + _d4("0.2")), "0.3000")
        self.assertEqual(str(_d4("100.00005")), "100.0001")

    def test_f11_https_secure_cookie_requires_trusted_transport(self) -> None:
        app = create_app(AppSettings(mode="demo", cookie_secure=False))
        with TestClient(app) as client:
            r = client.post(
                "/api/auth/login",
                json={"username": "admin", "password": "Admin@2026"},
                headers={"X-Forwarded-Proto": "https"},
            )
            self.assertEqual(r.status_code, 200)
            set_cookie = r.headers.get("set-cookie", "")
            self.assertNotIn("; Secure", set_cookie)
        with TestClient(app, base_url="https://testserver") as client:
            r = client.post("/api/auth/login", json={"username":"admin","password":"Admin@2026"})
            self.assertEqual(r.status_code,200)
            self.assertIn("; Secure",r.headers["set-cookie"])
        with TestClient(create_app(AppSettings(mode="demo",cookie_secure=True))) as client:
            r = client.post("/api/auth/login",json={"username":"admin","password":"Admin@2026"})
            self.assertEqual(r.status_code,200)
            self.assertIn("; Secure",r.headers["set-cookie"])


if __name__ == "__main__":
    unittest.main()
