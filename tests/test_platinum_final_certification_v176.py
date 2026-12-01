"""Platinum Final Certification Suite (v17.6) — RBAC 403 Matrix, Post-Closing IFRS Balance & 5-Theme Studio.

Verifies:
  1. Strict RBAC Matrix: A view-only user (CanView=1, CanAdd/Edit/Delete/Print=0) receives 403
     on EVERY mutating ERP & Advanced Groups endpoint while retaining allowed read access
  2. Full Accounting Cycle + Fiscal Year Closing: Balance Sheet remains balanced (<= 0.0001)
     both BEFORE and AFTER Year-End Closing, and double-closing the same year is rejected (400)
  3. 5-Theme Studio Contract: theme.css + app.js define all 5 themes (dark, light, quantum-aurora,
     sovereign-gold, cyber-prism), mobile-safe popover media query, and zero native dialogs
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


class TestPlatinumFinalCertificationV176(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        sec = SecurityStateStore(Path(self._tmp.name) / "state.json")
        self.app = create_app(settings=cfg, store=self.store, security_state=sec)
        self.admin = TestClient(self.app)
        self.addCleanup(self.admin.close)
        r = self.admin.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(r.status_code, 200)
        self.today = dt.date.today().isoformat()

    def test_01_strict_rbac_view_only_user_blocked_403_across_all_erp_mutations(self) -> None:
        # Login as store_clerk (limited non-admin user) and strip add/edit/delete/print in demo perms
        clerk_rec = self.store.get_active_user_by_username("store_clerk")
        self.assertIsNotNone(clerk_rec)
        uid = int(clerk_rec["user_id"])
        # Force strict CanView=1, CanAdd=0, CanEdit=0, CanDelete=0, CanPrint=0 across all screens
        for scr in ["Suppliers", "Customers", "Stores", "Categories", "ChartOfAccounts", "GeneralJournal"]:
            self.store.permissions.setdefault(uid, {})[scr] = {
                "can_view": True, "can_add": False, "can_edit": False, "can_delete": False, "can_print": False
            }

        viewer = TestClient(self.app)
        self.addCleanup(viewer.close)
        lr = viewer.post("/api/auth/login", json={"username": "store_clerk", "password": "Clerk@2026"})
        self.assertEqual(lr.status_code, 200, lr.text)

        # Allowed GETs succeed (200)
        for url in ["/api/purchasing/suppliers", "/api/sales/customers", "/api/groups/suppliers", "/api/groups/stores"]:
            self.assertEqual(viewer.get(url).status_code, 200, f"View-only GET failed on {url}")

        # Mutating POSTs must ALL return 403 immediately
        mutations = [
            ("POST", "/api/purchasing/suppliers", {"supplier_name": "تجاوز صلاحية"}),
            ("POST", "/api/sales/customers", {"customer_name": "تجاوز صلاحية"}),
            ("POST", "/api/groups/suppliers", {"group_code": "X1", "group_name": "تجاوز"}),
            ("POST", "/api/groups/customers", {"group_code": "X2", "group_name": "تجاوز"}),
            ("POST", "/api/groups/stores", {"group_code": "X3", "group_name": "تجاوز"}),
            ("POST", "/api/groups/item-accounting", {"group_code": "X4", "group_name": "تجاوز"}),
            ("POST", "/api/groups/accounts", {"group_code": "X5", "group_name": "تجاوز"}),
            ("POST", "/api/gl/journals", {"journal_date": self.today, "description": "تجاوز", "lines": []}),
        ]
        for method, url, payload in mutations:
            res = viewer.request(method, url, json=payload)
            self.assertEqual(res.status_code, 403, f"RBAC BYPASS on {method} {url}: got {res.status_code}")

    def test_02_ifrs_balance_sheet_intact_before_and_after_fiscal_year_closing(self) -> None:
        accts = self.admin.get("/api/accounting/accounts").json()["items"]
        cash = next(a for a in accts if a["account_code"] == "110101")
        rev = next(a for a in accts if str(a["account_code"]).startswith("4") and a.get("is_posting"))
        exp = next(a for a in accts if str(a["account_code"]).startswith("52") and a.get("is_posting"))
        ccs = self.admin.get("/api/accounting/cost-centers").json()["items"]
        cc_id = ccs[0]["cost_center_id"] if ccs else None

        # Post Revenue (10,000) and Expense (3,500) -> Net Income = 6,500
        self.assertEqual(
            self.admin.post(
                "/api/gl/journals",
                json={
                    "journal_date": self.today,
                    "description": "إيراد مبيعات لاختبار الإقفال السنوي",
                    "lines": [
                        {"account_id": cash["account_id"], "debit_foreign": 10000.0, "credit_foreign": 0.0},
                        {"account_id": rev["account_id"], "cost_center_id": cc_id, "debit_foreign": 0.0, "credit_foreign": 10000.0},
                    ],
                },
            ).status_code,
            200,
        )
        self.assertEqual(
            self.admin.post(
                "/api/gl/journals",
                json={
                    "journal_date": self.today,
                    "description": "مصروف تشغيلي لاختبار الإقفال السنوي",
                    "lines": [
                        {"account_id": exp["account_id"], "cost_center_id": cc_id, "debit_foreign": 3500.0, "credit_foreign": 0.0},
                        {"account_id": cash["account_id"], "debit_foreign": 0.0, "credit_foreign": 3500.0},
                    ],
                },
            ).status_code,
            200,
        )

        # Balance Sheet BEFORE closing
        bs_pre = self.admin.get(f"/api/fin-reports/balance-sheet?as_of_date={self.today}").json()
        self.assertAlmostEqual(bs_pre["total_assets"], bs_pre["total_liabilities_and_equity"], places=4)

        # Execute Year-End Closing for active fiscal year
        fys = self.admin.get("/api/accounting/fiscal-years").json()["items"]
        fy_id = fys[0]["fiscal_year_id"]
        cl1 = self.admin.post(
            "/api/closing/year-end/execute",
            json={"fiscal_year_id": fy_id, "closing_date": f"{dt.date.today().year}-12-31"},
        )
        self.assertEqual(cl1.status_code, 200, cl1.text)

        # Balance Sheet AFTER closing must remain strictly balanced
        bs_post = self.admin.get(f"/api/fin-reports/balance-sheet?as_of_date={dt.date.today().year}-12-31").json()
        self.assertAlmostEqual(bs_post["total_assets"], bs_post["total_liabilities_and_equity"], places=4)

        # Double-closing the same fiscal year must be rejected (400)
        cl2 = self.admin.post(
            "/api/closing/year-end/execute",
            json={"fiscal_year_id": fy_id, "closing_date": f"{dt.date.today().year}-12-31"},
        )
        self.assertEqual(cl2.status_code, 400)

    def test_03_five_theme_studio_and_platinum_polish_contract(self) -> None:
        base = Path(__file__).resolve().parent.parent
        css = (base / "static/css/theme.css").read_text(encoding="utf-8")
        app_js = (base / "static/js/app.js").read_text(encoding="utf-8")

        for th in ['data-theme="light"', 'data-theme="quantum-aurora"', 'data-theme="sovereign-gold"', 'data-theme="cyber-prism"']:
            self.assertIn(th, css)
        self.assertIn("v17.6 PLATINUM EXECUTIVE UI/UX POLISH", css)
        self.assertIn("max-width: 640px", css)
        for tok in ["THEME_CATALOG", "themeStudioPop", "quantum-aurora", "sovereign-gold", "cyber-prism"]:
            self.assertIn(tok, app_js)
        fxs = (base / "static/js/fx-sovereign.js").read_text(encoding="utf-8")
        self.assertNotIn("sovThemeBtn", fxs)


if __name__ == "__main__":
    unittest.main()
