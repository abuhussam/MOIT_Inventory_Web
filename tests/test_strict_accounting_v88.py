"""Strict Zero-Drift Accounting & Referential Integrity Tests (v8.8)."""

from __future__ import annotations

import io
import unittest

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import app


class TestStrictAccountingV88(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        r = cls.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        assert r.status_code == 200, r.text
        tok = r.json().get("token") or ""
        cls.headers = {"Authorization": f"Bearer {tok}"} if tok else {}

    def test_reject_parent_aggregate_store_and_missing_item_or_unit(self):
        # Store 1 is a parent/aggregate store -> MUST be rejected
        r_par = self.client.post(
            "/api/ops/transactions",
            json={"trans_type": "IN", "to_store_id": 1, "trans_date": "2026-05-01", "lines": [{"item_id": 1, "unit_id": 1, "quantity": 5}]},
            headers=self.headers,
        )
        self.assertEqual(r_par.status_code, 400, r_par.text)
        self.assertIn("تجميعي", r_par.text)

        # Missing store_id=999999 -> MUST be rejected
        r_st = self.client.post(
            "/api/ops/transactions",
            json={"trans_type": "IN", "to_store_id": 999999, "trans_date": "2026-05-01", "lines": [{"item_id": 1, "unit_id": 1, "quantity": 5}]},
            headers=self.headers,
        )
        self.assertEqual(r_st.status_code, 400, r_st.text)

        # Missing item_id=999999 -> MUST be rejected (zero ghost balances)
        r_it = self.client.post(
            "/api/ops/transactions",
            json={"trans_type": "IN", "to_store_id": 2, "trans_date": "2026-05-01", "lines": [{"item_id": 999999, "unit_id": 1, "quantity": 5}]},
            headers=self.headers,
        )
        self.assertEqual(r_it.status_code, 400, r_it.text)
        self.assertIn("غير موجود", r_it.text)

        # Missing unit_id=999999 -> MUST be rejected
        r_un = self.client.post(
            "/api/ops/transactions",
            json={"trans_type": "IN", "to_store_id": 2, "trans_date": "2026-05-01", "lines": [{"item_id": 1, "unit_id": 999999, "quantity": 5}]},
            headers=self.headers,
        )
        self.assertEqual(r_un.status_code, 400, r_un.text)

        # Annual inventory on parent store 1 -> MUST be rejected
        r_ann = self.client.post(
            "/api/ops/annual-inventory",
            json={"inventory_year": 2026, "store_id": 1, "inventory_date": "2026-12-31", "notes": ""},
            headers=self.headers,
        )
        self.assertEqual(r_ann.status_code, 400, r_ann.text)

    def test_four_way_zero_drift_accounting_reconciliation(self):
        # Create dedicated item + secondary unit (factor = 12.5)
        r_it = self.client.post(
            "/api/master/items",
            json={"item_name": "صنف_مطابقة_صارمة_V88", "category_id": 1, "unit_id": 1, "is_active": True},
            headers=self.headers,
        )
        self.assertEqual(r_it.status_code, 200, r_it.text)
        iid = r_it.json()["item"]["item_id"]

        r_iu = self.client.post(
            f"/api/master/items/{iid}/units",
            json={"unit_id": 2, "conversion_factor": 12.5, "is_default": False},
            headers=self.headers,
        )
        self.assertEqual(r_iu.status_code, 200, r_iu.text)

        s1, s2 = 2, 3  # Operational leaf stores
        # 1. Pre-period IN: 2 secondary units = 25.0 base units into s1
        self.assertEqual(self.client.post(
            "/api/ops/transactions",
            json={"trans_type": "IN", "to_store_id": s1, "trans_date": "2026-02-01", "lines": [{"item_id": iid, "unit_id": 2, "quantity": 2}]},
            headers=self.headers,
        ).status_code, 200)

        # 2. Period IEEE-754 decimal OUT: 0.1 + 0.2 = 0.3 base units from s1
        self.assertEqual(self.client.post(
            "/api/ops/transactions",
            json={"trans_type": "OUT", "from_store_id": s1, "trans_date": "2026-06-10", "lines": [{"item_id": iid, "unit_id": 1, "quantity": 0.1}]},
            headers=self.headers,
        ).status_code, 200)
        self.assertEqual(self.client.post(
            "/api/ops/transactions",
            json={"trans_type": "OUT", "from_store_id": s1, "trans_date": "2026-06-11", "lines": [{"item_id": iid, "unit_id": 1, "quantity": 0.2}]},
            headers=self.headers,
        ).status_code, 200)

        # 3. Period TRANSFER: 4.7 base units from s1 -> s2
        self.assertEqual(self.client.post(
            "/api/ops/transactions",
            json={"trans_type": "TRANSFER", "from_store_id": s1, "to_store_id": s2, "trans_date": "2026-06-15", "lines": [{"item_id": iid, "unit_id": 1, "quantity": 4.7}]},
            headers=self.headers,
        ).status_code, 200)

        # 4. Cancelled IN (must have ZERO net effect on balances & movement!)
        r_can_tx = self.client.post(
            "/api/ops/transactions",
            json={"trans_type": "IN", "to_store_id": s1, "trans_date": "2026-06-20", "lines": [{"item_id": iid, "unit_id": 1, "quantity": 100}]},
            headers=self.headers,
        )
        self.assertEqual(r_can_tx.status_code, 200)
        self.assertEqual(self.client.post(
            f"/api/ops/transactions/{r_can_tx.json()['item']['trans_id']}/cancel",
            json={"reason": "اختبار دقة الإلغاء"},
            headers=self.headers,
        ).status_code, 200)

        # === RECONCILE ALL 4 SOURCES TO EXACT 0.0000 DRIFT ===
        # Expected: s1 = 25.0 - 0.1 - 0.2 - 4.7 = 20.0 ; s2 = 4.7 ; total = 24.7
        b1 = self.client.get(f"/api/ops/stock-balance?store_id={s1}&item_id={iid}", headers=self.headers).json()["balance"]
        b2 = self.client.get(f"/api/ops/stock-balance?store_id={s2}&item_id={iid}", headers=self.headers).json()["balance"]
        self.assertAlmostEqual(b1, 20.0, places=4)
        self.assertAlmostEqual(b2, 4.7, places=4)

        sum360 = self.client.get(f"/api/master/items/{iid}/summary360", headers=self.headers).json()
        self.assertAlmostEqual(sum360["total_balance"], 24.7, places=4)

        im_s1 = self.client.get(
            f"/api/reports/item-movement?item_id={iid}&store_id={s1}&date_from=2026-06-01&date_to=2026-06-30",
            headers=self.headers,
        ).json()
        self.assertAlmostEqual(im_s1["opening_balance"], 25.0, places=4)
        self.assertAlmostEqual(im_s1["closing_balance"], 20.0, places=4)
        self.assertEqual(len(im_s1["rows"]), 3)

        im_s2 = self.client.get(
            f"/api/reports/item-movement?item_id={iid}&store_id={s2}&date_from=2026-06-01&date_to=2026-06-30",
            headers=self.headers,
        ).json()
        self.assertAlmostEqual(im_s2["opening_balance"], 0.0, places=4)
        self.assertAlmostEqual(im_s2["closing_balance"], 4.7, places=4)
        self.assertEqual(len(im_s2["rows"]), 1)

        # Reconcile Excel Export rows for StockBalances
        r_xl = self.client.get("/api/reports/export-excel/StockBalances?balance_filter=ALL&search=صنف_مطابقة_صارمة_V88", headers=self.headers)
        self.assertEqual(r_xl.status_code, 200)
        wb = load_workbook(io.BytesIO(r_xl.content))
        ws = wb.active
        self.assertEqual(ws.max_row, 3)  # 1 header + 2 store rows (s1 & s2)


if __name__ == "__main__":
    unittest.main()
