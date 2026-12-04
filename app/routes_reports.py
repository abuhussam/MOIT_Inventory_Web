"""FastAPI router for Phase 4: Reports Center, Oil Due, Print Settings & Excel Export."""
from __future__ import annotations

import datetime as dt
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel

from .permissions import enforce_permission
from .security import build_content_disposition
from .reports_store import ReportsService


class PrintSettingsPayload(BaseModel):
    header: Dict[str, Any]
    signatories: List[Dict[str, Any]]


class UserColumnsPayload(BaseModel):
    report_name: str
    columns: Dict[str, bool]


def build_reports_router(reports_svc: ReportsService, get_current_session: Callable) -> APIRouter:
    router = APIRouter(prefix="/api/reports", tags=["Reports"])

    @router.get("/stock-balances")
    def api_stock_balances(
        store_id: Optional[int] = Query(default=None),
        category_id: Optional[int] = Query(default=None),
        search: str = "",
        balance_filter: str = "ALL",
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "Reports", "view")
        return reports_svc.report_stock_balances(store_id=store_id, category_id=category_id, search=search, balance_filter=balance_filter)

    @router.get("/transactions-summary")
    def api_tx_summary(
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        trans_type: str = "ALL",
        store_id: Optional[int] = Query(default=None),
        oil_only: bool = False,
        vehicle_id: Optional[int] = Query(default=None),
        driver_id: Optional[int] = Query(default=None),
        sector_id: Optional[int] = Query(default=None),
        director_id: Optional[int] = Query(default=None),
        entity_id: Optional[int] = Query(default=None),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=50, ge=1, le=10000),
        complete: bool = False,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "Reports", "view")
        if complete:
            enforce_permission(session.permissions, "Reports", "print")
        if oil_only or vehicle_id or driver_id or sector_id or director_id or entity_id:
            enforce_permission(session.permissions, "TransactionReportsAdvanced", "view")
        df = date_from or dt.date.today().replace(day=1).isoformat()
        d_to = date_to or dt.date.today().isoformat()
        return reports_svc.report_transactions_summary(
            df, d_to, trans_type, store_id, oil_only,
            vehicle_id=vehicle_id, driver_id=driver_id, sector_id=sector_id,
            director_id=director_id, entity_id=entity_id, page=1 if complete else page, page_size=None if complete else page_size,
        )

    @router.get("/item-movement")
    def api_item_movement(
        item_id: int,
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        store_id: Optional[int] = Query(default=None),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=100, ge=1, le=10000),
        complete: bool = False,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "Reports", "view")
        if complete:
            enforce_permission(session.permissions, "Reports", "print")
        df = date_from or dt.date.today().replace(day=1).isoformat()
        d_to = date_to or dt.date.today().isoformat()
        return reports_svc.report_item_movement(item_id, df, d_to, store_id, 1 if complete else page, None if complete else page_size)

    @router.get("/vehicle-oil-due")
    def api_vehicle_oil_due(
        status_filter: str = "ALL",
        search: str = "",
        threshold_km: float = Query(default=500.0, ge=0),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "Reports", "view")
        return reports_svc.report_vehicle_oil_due(status_filter=status_filter, search=search, threshold_km=threshold_km)

    @router.get("/print-settings")
    def api_get_print_settings(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Reports", "view")
        return reports_svc.get_print_settings(session.user_id)

    @router.put("/print-settings")
    def api_save_print_settings(body: PrintSettingsPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Reports", "edit")
        reports_svc.save_header_and_signatories(body.header, body.signatories, session.user_id)
        return {"ok": True}

    @router.put("/column-settings")
    def api_save_column_settings(body: UserColumnsPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Reports", "view")
        try:
            reports_svc.save_user_columns(session.user_id, body.report_name, body.columns)
            return {"ok": True}
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    @router.get("/export-excel/{report_name}")
    def api_export_excel(
        report_name: str,
        store_id: Optional[int] = Query(default=None),
        item_id: Optional[int] = Query(default=None),
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        trans_type: str = "ALL",
        status_filter: str = "ALL",
        balance_filter: str = "ALL",
        search: str = "",
        oil_only: bool = False,
        vehicle_id: Optional[int] = Query(default=None),
        driver_id: Optional[int] = Query(default=None),
        sector_id: Optional[int] = Query(default=None),
        director_id: Optional[int] = Query(default=None),
        entity_id: Optional[int] = Query(default=None),
        threshold_km: float = 500.0,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "Reports", "print")
        if report_name == "TransactionsSummary" and (oil_only or vehicle_id or driver_id or sector_id or director_id or entity_id):
            enforce_permission(session.permissions, "TransactionReportsAdvanced", "view")
        if report_name == "StockBalances":
            rows = reports_svc.report_stock_balances(
                store_id=store_id, search=search, balance_filter=balance_filter
            )["rows"]
        elif report_name == "TransactionsSummary":
            df = date_from or dt.date.today().replace(day=1).isoformat()
            d_to = date_to or dt.date.today().isoformat()
            rows = reports_svc.report_transactions_summary(
                date_from=df,
                date_to=d_to,
                trans_type=trans_type,
                store_id=store_id,
                oil_only=oil_only,
                vehicle_id=vehicle_id,
                driver_id=driver_id,
                sector_id=sector_id,
                director_id=director_id,
                entity_id=entity_id,
                page=1,
                page_size=None,
            )["rows"]
        elif report_name == "ItemMovement":
            if not item_id:
                raise HTTPException(status_code=400, detail="يرجى تحديد الصنف لتصدير حركة الصنف.")
            df = date_from or dt.date.today().replace(day=1).isoformat()
            d_to = date_to or dt.date.today().isoformat()
            rows = reports_svc.report_item_movement(
                item_id=item_id, date_from=df, date_to=d_to, store_id=store_id, page=1, page_size=None
            )["rows"]
        elif report_name == "VehicleOilDue":
            rows = reports_svc.report_vehicle_oil_due(
                status_filter=status_filter, search=search, threshold_km=threshold_km
            )["rows"]
        else:
            raise HTTPException(status_code=404, detail="تقرير غير معروف.")

        xlsx_bytes = reports_svc.export_excel_bytes(report_name, rows, session.user_id)
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": build_content_disposition("attachment", f"{report_name}.xlsx")},
        )

    return router
