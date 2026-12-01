"""Proactive Alerts Engine (Phase 3 — Alerts, Audit & QR).

Strictly enforces user-approved policies:
  1. Zero-Stock Alert triggers ONLY when stock balance == 0 (no SQL schema changes to dbo.Items).
  2. Vehicle Oil-Change alerts (OVERDUE <= 0 km, SOON <= threshold_km).
  3. Open / unposted Annual Inventory sessions.
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Dict, List

from .db import DataStore
from .ops_store import OperationsService
from .reports_store import ReportsService

CLOSED_INVENTORY_STATUSES = {"POSTED", "CLOSED", "CANCELLED"}


class AlertsService:
    def __init__(self, store: DataStore, reports: ReportsService, ops: OperationsService):
        self.store = store
        self.reports = reports
        self.ops = ops

    def get_alerts_summary(self, oil_threshold_km: float = 500.0) -> Dict[str, Any]:
        # 1. Zero-stock items ONLY (balance == 0 strictly)
        zero_report = self.reports.report_stock_balances(balance_filter="ZERO")
        zero_stock: List[Dict[str, Any]] = []
        for row in zero_report.get("rows", []):
            qty = float(row.get("quantity", 0) or 0)
            if qty == 0.0:
                zero_stock.append(
                    {
                        "category": "zero_stock",
                        "severity": "critical",
                        "title": row.get("item_name", ""),
                        "subtitle": row.get("store_path", ""),
                        "meta": f"الرصيد الحالي: 0 {row.get('unit_name', '')}".strip(),
                        "store_path": row.get("store_path", ""),
                        "item_name": row.get("item_name", ""),
                        "category_path": row.get("category_path", ""),
                        "unit_name": row.get("unit_name", ""),
                        "quantity": 0.0,
                        "target_screen": "Reports",
                        "target_tab": "balances",
                    }
                )

        # 2. Vehicle oil due / soon alerts
        oil_report = self.reports.report_vehicle_oil_due(
            status_filter="ALL", search="", threshold_km=float(oil_threshold_km)
        )
        oil_alerts: List[Dict[str, Any]] = []
        oil_overdue_count = 0
        oil_soon_count = 0
        for row in oil_report.get("rows", []):
            st = str(row.get("status", "")).upper()
            if st not in ("OVERDUE", "SOON"):
                continue
            is_overdue = st == "OVERDUE"
            if is_overdue:
                oil_overdue_count += 1
            else:
                oil_soon_count += 1
            rem = row.get("remaining_km")
            rem_text = (
                f"متأخر بـ {abs(float(rem)):.0f} كم"
                if (rem is not None and float(rem) < 0)
                else (f"متبقي {float(rem):.0f} كم" if rem is not None else "يستحق التغيير")
            )
            oil_alerts.append(
                {
                    "category": "oil_due",
                    "severity": "critical" if is_overdue else "warning",
                    "title": f"{row.get('unique_no', '')} — {row.get('vehicle_type', '')}".strip(" —"),
                    "subtitle": f"{row.get('model', '')} | العداد الحالي: {row.get('current_meter', 0)} كم".strip(" |"),
                    "meta": f"{row.get('status_ar', st)} ({rem_text})",
                    "unique_no": row.get("unique_no", ""),
                    "vehicle_type": row.get("vehicle_type", ""),
                    "model": row.get("model", ""),
                    "current_meter": row.get("current_meter"),
                    "next_due_meter": row.get("next_due_meter"),
                    "remaining_km": rem,
                    "status": st,
                    "status_ar": row.get("status_ar", st),
                    "target_screen": "Reports",
                    "target_tab": "oil",
                }
            )

        # 3. Open Annual Inventory Sessions
        sessions = self.ops.list_annual_sessions()
        open_inventories: List[Dict[str, Any]] = []
        for ses in sessions:
            st = str(ses.get("status", "")).upper()
            if st in CLOSED_INVENTORY_STATUSES:
                continue
            open_inventories.append(
                {
                    "category": "annual_inventory",
                    "severity": "warning",
                    "title": f"جلسة جرد {ses.get('inventory_no', '')} ({ses.get('inventory_year', '')})",
                    "subtitle": ses.get("store_path", ""),
                    "meta": f"الحالة: {ses.get('status_ar', st)} — أصناف: {ses.get('lines_count', 0)}",
                    "inventory_id": ses.get("inventory_id"),
                    "inventory_no": ses.get("inventory_no", ""),
                    "inventory_year": ses.get("inventory_year"),
                    "store_path": ses.get("store_path", ""),
                    "status": st,
                    "status_ar": ses.get("status_ar", st),
                    "lines_count": ses.get("lines_count", 0),
                    "target_screen": "AnnualInventory",
                    "target_tab": "",
                }
            )

        critical_count = len(zero_stock) + oil_overdue_count
        warning_count = oil_soon_count + len(open_inventories)
        total_count = critical_count + warning_count

        return {
            "ok": True,
            "total_count": total_count,
            "critical_count": critical_count,
            "warning_count": warning_count,
            "oil_threshold_km": float(oil_threshold_km),
            "counts": {
                "zero_stock": len(zero_stock),
                "oil_overdue": oil_overdue_count,
                "oil_soon": oil_soon_count,
                "oil_total": len(oil_alerts),
                "open_inventories": len(open_inventories),
            },
            "zero_stock": zero_stock,
            "oil_alerts": oil_alerts,
            "open_inventories": open_inventories,
            "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        }
