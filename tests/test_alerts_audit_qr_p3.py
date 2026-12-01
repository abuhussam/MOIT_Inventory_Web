"""Phase 3 Integration Tests: Proactive Alerts (Zero-Stock==0, Oil, Annual Inventory),
Comprehensive Audit Log + RTL Excel Export, and Offline QR Print Integration.
"""
from __future__ import annotations

import io
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class Phase3AlertsAuditQrTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AppSettings(mode="demo")
        self.store = DemoDataStore()
        self.sec = SecurityStateStore()
        self.app = create_app(settings=self.cfg, store=self.store, security_state=self.sec)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

        res = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(res.status_code, 200)

    def test_proactive_alerts_zero_stock_strict_and_open_inventory(self) -> None:
        # 1. Initial alerts: INV-02 oil soon alert, zero_stock empty
        r0 = self.client.get("/api/alerts/summary")
        self.assertEqual(r0.status_code, 200)
        d0 = r0.json()
        self.assertTrue(d0["ok"])
        self.assertEqual(d0["counts"]["zero_stock"], 0)
        self.assertGreaterEqual(d0["counts"]["oil_soon"], 1)

        # 2. Find an item with positive balance in Demo store and issue its exact full balance -> balance == 0
        (store_id, item_id), bal = next(iter(self.store.stock_balances.items()))
        item_obj = next(i for i in self.app.state.master_svc.list_items() if i["item_id"] == item_id)

        tx_payload = {
            "trans_type": "OUT",
            "trans_date": "2026-11-28",
            "from_store_id": store_id,
            "notes": "صرف كامل الرصيد لاختبار تنبيه الرصيد الصفري",
            "lines": [
                {
                    "item_id": item_id,
                    "unit_id": item_obj["unit_id"],
                    "quantity": float(bal),
                }
            ],
        }
        r_tx = self.client.post("/api/ops/transactions", json=tx_payload)
        self.assertEqual(r_tx.status_code, 200, r_tx.text)

        # 3. Attempting to issue 1 more unit MUST still be blocked (strict negative stock prevention)
        tx_over = {**tx_payload, "lines": [{"item_id": item_id, "unit_id": item_obj["unit_id"], "quantity": 1.0}]}
        r_over = self.client.post("/api/ops/transactions", json=tx_over)
        self.assertEqual(r_over.status_code, 400)

        # 4. Alerts summary must immediately report this exact item as zero_stock (== 0)
        r1 = self.client.get("/api/alerts/summary")
        self.assertEqual(r1.status_code, 200)
        d1 = r1.json()
        self.assertEqual(d1["counts"]["zero_stock"], 1)
        self.assertEqual(d1["zero_stock"][0]["quantity"], 0.0)
        self.assertEqual(d1["zero_stock"][0]["severity"], "critical")

        # 5. Open an annual inventory session -> appears in open_inventories alert
        r_inv = self.client.post(
            "/api/ops/annual-inventory",
            json={"inventory_year": 2026, "store_id": store_id, "inventory_date": "2026-11-28", "notes": "جرد اختبار"},
        )
        self.assertEqual(r_inv.status_code, 200, r_inv.text)
        r2 = self.client.get("/api/alerts/summary")
        d2 = r2.json()
        self.assertGreaterEqual(d2["counts"]["open_inventories"], 1)

    def test_audit_log_filters_pagination_and_rtl_excel_export(self) -> None:
        # Filters endpoint
        rf = self.client.get("/api/audit/filters")
        self.assertEqual(rf.status_code, 200)
        fdata = rf.json()
        self.assertIn("Users", fdata["entities"])
        self.assertIn("LOGIN", fdata["actions"])

        # Filtered logs query
        rl = self.client.get("/api/audit/logs", params={"entity_name": "Users", "action_type": "LOGIN", "page": 1, "page_size": 20})
        self.assertEqual(rl.status_code, 200)
        ldata = rl.json()
        self.assertTrue(ldata["ok"])
        self.assertGreaterEqual(ldata["total_count"], 1)
        self.assertTrue(all(row["entity_name"] == "Users" and row["action_type"] == "LOGIN" for row in ldata["rows"]))
        self.assertIn("kpis", ldata)

        # RTL Excel Export
        rx = self.client.get("/api/audit/export/excel", params={"entity_name": "Users"})
        self.assertEqual(rx.status_code, 200)
        self.assertIn("spreadsheetml", rx.headers.get("content-type", ""))
        wb = load_workbook(io.BytesIO(rx.content))
        ws = wb.active
        self.assertTrue(ws.views.sheetView[0].rightToLeft)
        self.assertGreaterEqual(ws.max_row, 4)

    def test_offline_qr_and_frontend_sql_contracts(self) -> None:
        base = Path(__file__).resolve().parent.parent
        idx_html = (base / "static/index.html").read_text(encoding="utf-8")
        self.assertIn("qr-offline.js?v=", idx_html)
        self.assertIn("alerts.js?v=", idx_html)
        self.assertIn("audit.js?v=", idx_html)
        self.assertIn("alertsBellBtn", idx_html)
        self.assertIn("proactiveAlertsSection", idx_html)

        ops_js = (base / "static/js/ops.js").read_text(encoding="utf-8")
        rep_js = (base / "static/js/reports.js").read_text(encoding="utf-8")
        self.assertIn("OfflineQR.buildVerificationBadge", ops_js)
        self.assertIn("OfflineQR.buildVerificationBadge", rep_js)

        audit_py = (base / "app/audit_store.py").read_text(encoding="utf-8")
        for col in ("vw_AuditLogDetailed", "AuditId", "EntityName", "EntityId", "ActionType", "ActionDescription", "PerformedByName", "PerformedAt"):
            self.assertIn(col, audit_py)


if __name__ == "__main__":
    unittest.main()
