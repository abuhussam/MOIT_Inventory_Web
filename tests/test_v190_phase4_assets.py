"""Strict Acceptance Tests for v19.0 Phase 4 — Fixed Assets & Monthly Depreciation (IAS 16)."""
from __future__ import annotations

import datetime as dt
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import AppSettings
from app.main import create_app


BASE_DIR = Path(__file__).resolve().parent.parent


class TestV190Phase4Assets(unittest.TestCase):
    def _new_client(self) -> TestClient:
        app = create_app(AppSettings(mode="demo"))
        return TestClient(app)

    def _login(self, client: TestClient, username: str = "admin", password: str = "Admin@2026") -> None:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(r.status_code, 200, r.text)

    def _enable_fixed_assets(self, client: TestClient) -> None:
        cur = client.get("/api/policies/effective").json()
        r = client.put(
            "/api/policies",
            json={"expected_revision": cur["revision"], "values": {"mod_fixed_assets": True}},
        )
        self.assertEqual(r.status_code, 200, r.text)

    def test_01_register_asset_with_acquisition_gl_and_idempotent_monthly_depreciation(self) -> None:
        client = self._new_client()
        self._login(client)
        self._enable_fixed_assets(client)

        cash_box = client.get("/api/treasury/cash-boxes").json()["items"][0]
        today = dt.date.today()
        p_date = f"{today.year}-01-01"
        ym = f"{today.year}-01"

        # Register asset: Cost 12,000, Salvage 1,200, Life 12 months => Monthly depr = (12000-1200)/12 = 900.0000
        r_add = client.post(
            "/api/assets",
            json={
                "asset_name": "مولد كهربائي رئيسي",
                "category_name": "معدات طاقة",
                "purchase_date": p_date,
                "depreciation_start_date": p_date,
                "acquisition_cost_base": 12000.0,
                "salvage_value_base": 1200.0,
                "useful_life_months": 12,
                "post_acquisition_journal": True,
                "credit_account_id": cash_box["account_id"],
            },
        )
        self.assertEqual(r_add.status_code, 200, r_add.text)
        asset = r_add.json()["item"]
        self.assertEqual(asset["status"], "ACTIVE")
        self.assertIsNotNone(asset["acquisition_journal_id"])

        # Verify Acquisition GL: DR 1201 = 12,000
        acq_jv = client.get(f"/api/gl/journals/{asset['acquisition_journal_id']}").json()["lines"]
        self.assertAlmostEqual(sum(l["debit_base"] for l in acq_jv if l["account_code"] == "1201"), 12000.0, places=4)

        # Run Depreciation #1 for YYYY-01
        r_d1 = client.post("/api/assets/depreciate", json={"period_ym": ym, "run_date": f"{today.year}-01-31"})
        self.assertEqual(r_d1.status_code, 200, r_d1.text)
        d1 = r_d1.json()
        self.assertEqual(d1["posted_count"], 1)
        self.assertAlmostEqual(d1["total_depreciation_base"], 900.0, places=4)

        # Verify Depreciation GL: DR 5205 = 900, CR 1202 = 900
        djv = client.get(f"/api/gl/journals/{d1['runs'][0]['journal_id']}").json()["lines"]
        self.assertAlmostEqual(sum(l["debit_base"] for l in djv if l["account_code"] == "5205"), 900.0, places=4)
        self.assertAlmostEqual(sum(l["credit_base"] for l in djv if l["account_code"] == "1202"), 900.0, places=4)

        # Strict Idempotency: Running YYYY-01 AGAIN MUST post 0 and skip 1!
        r_d2 = client.post("/api/assets/depreciate", json={"period_ym": ym, "run_date": f"{today.year}-01-31"})
        self.assertEqual(r_d2.status_code, 200, r_d2.text)
        self.assertEqual(r_d2.json()["posted_count"], 0)
        self.assertEqual(r_d2.json()["skipped_already_run"], 1)

    def test_02_salvage_value_floor_and_auto_fully_depreciated_status(self) -> None:
        client = self._new_client()
        self._login(client)
        self._enable_fixed_assets(client)
        y = dt.date.today().year

        # Cost 1000, Salvage 100, Life 2 months => 450/month
        r_add = client.post(
            "/api/assets",
            json={
                "asset_name": "طابعة باركود حرارية",
                "purchase_date": f"{y}-01-01",
                "acquisition_cost_base": 1000.0,
                "salvage_value_base": 100.0,
                "useful_life_months": 2,
            },
        )
        self.assertEqual(r_add.status_code, 200, r_add.text)
        aid = r_add.json()["item"]["asset_id"]

        client.post("/api/assets/depreciate", json={"period_ym": f"{y}-01", "asset_id": aid})
        client.post("/api/assets/depreciate", json={"period_ym": f"{y}-02", "asset_id": aid})

        # Check status is FULLY_DEPRECIATED and NBV == Salvage (100.0)
        assets = client.get("/api/assets").json()["items"]
        a = next(x for x in assets if x["asset_id"] == aid)
        self.assertEqual(a["status"], "FULLY_DEPRECIATED")
        self.assertAlmostEqual(a["accumulated_depr_base"], 900.0, places=4)
        self.assertAlmostEqual(a["net_book_value_base"], 100.0, places=4)

        # Month 3 MUST post 0 (never goes below salvage!)
        r3 = client.post("/api/assets/depreciate", json={"period_ym": f"{y}-03", "asset_id": aid})
        self.assertEqual(r3.json()["posted_count"], 0)

    def test_03_asset_disposal_with_gain_and_loss_ias16_gl_entries(self) -> None:
        client = self._new_client()
        self._login(client)
        self._enable_fixed_assets(client)
        cash_box = client.get("/api/treasury/cash-boxes").json()["items"][0]
        y = dt.date.today().year

        # Asset A: Cost 2000, Salvage 0, Life 10m -> 200/m; run 2 months -> Accum 400, NBV 1600
        # Sell for 1850 -> Gain = +250 (CR 4201 = 250)
        a1 = client.post(
            "/api/assets",
            json={"asset_name": "جهاز كاشير A", "purchase_date": f"{y}-01-01", "acquisition_cost_base": 2000.0, "useful_life_months": 10},
        ).json()["item"]
        client.post("/api/assets/depreciate", json={"period_ym": f"{y}-01", "asset_id": a1["asset_id"]})
        client.post("/api/assets/depreciate", json={"period_ym": f"{y}-02", "asset_id": a1["asset_id"]})

        r_disp1 = client.post(
            f"/api/assets/{a1['asset_id']}/dispose",
            json={"disposal_date": f"{y}-03-01", "proceeds_base": 1850.0, "debit_account_id": cash_box["account_id"]},
        )
        self.assertEqual(r_disp1.status_code, 200, r_disp1.text)
        self.assertAlmostEqual(r_disp1.json()["gain_or_loss_base"], 250.0, places=4)
        jv1 = client.get(f"/api/gl/journals/{r_disp1.json()['disposal_journal_id']}").json()["lines"]
        self.assertAlmostEqual(sum(l["credit_base"] for l in jv1 if l["account_code"] == "4201"), 250.0, places=4)
        self.assertAlmostEqual(sum(l["credit_base"] for l in jv1 if l["account_code"] == "1201"), 2000.0, places=4)
        self.assertAlmostEqual(sum(l["debit_base"] for l in jv1 if l["account_code"] == "1202"), 400.0, places=4)

        # Double disposal MUST fail (400)
        r_dup = client.post(
            f"/api/assets/{a1['asset_id']}/dispose",
            json={"disposal_date": f"{y}-03-02", "proceeds_base": 0.0},
        )
        self.assertEqual(r_dup.status_code, 400)

        # Asset B: Cost 1000, NBV 1000, scrapped for 0 -> Loss = -1000 (DR 5206 = 1000)
        a2 = client.post(
            "/api/assets",
            json={"asset_name": "ميزان إلكتروني تالف", "purchase_date": f"{y}-01-01", "acquisition_cost_base": 1000.0, "useful_life_months": 12},
        ).json()["item"]
        r_disp2 = client.post(
            f"/api/assets/{a2['asset_id']}/dispose",
            json={"disposal_date": f"{y}-02-01", "proceeds_base": 0.0},
        )
        self.assertEqual(r_disp2.status_code, 200, r_disp2.text)
        self.assertAlmostEqual(r_disp2.json()["gain_or_loss_base"], -1000.0, places=4)
        jv2 = client.get(f"/api/gl/journals/{r_disp2.json()['disposal_journal_id']}").json()["lines"]
        self.assertAlmostEqual(sum(l["debit_base"] for l in jv2 if l["account_code"] == "5206"), 1000.0, places=4)

    def test_04_disabled_mod_fixed_assets_blocks_writes_but_preserves_historical_reads(self) -> None:
        client = self._new_client()
        self._login(client)
        cur = client.get("/api/policies/effective").json()
        r_off = client.put(
            "/api/policies",
            json={"expected_revision": cur["revision"], "values": {"mod_fixed_assets": False}},
        )
        self.assertEqual(r_off.status_code, 200, r_off.text)

        # Writes blocked (403)
        r_w = client.post("/api/assets", json={"asset_name": "أصل محظور", "acquisition_cost_base": 500.0, "useful_life_months": 12})
        self.assertEqual(r_w.status_code, 403)

        # Historical reads preserved (200)
        self.assertEqual(client.get("/api/assets").status_code, 200)

    def test_05_sql_022_registered_and_rbac_enforced(self) -> None:
        from app.db_bootstrap import MIGRATIONS

        self.assertIn("022_FixedAssets.sql", MIGRATIONS)
        sql_txt = (BASE_DIR / "sql" / "022_FixedAssets.sql").read_text(encoding="utf-8")
        for tok in ("dbo.FixedAssets", "dbo.FixedAssetDepreciationRuns", "1202", "5205", "5206", "THROW 51022"):
            self.assertIn(tok, sql_txt)

        client = self._new_client()
        self._login(client, "store_clerk", "Clerk@2026")
        self.assertEqual(client.get("/api/assets").status_code, 403)
