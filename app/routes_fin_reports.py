"""FastAPI Router for ERP Phase 6 Financial Statements & AR/AP Aging (/api/fin-reports/*)."""
from __future__ import annotations

from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from .fin_reports_store import FinancialReportsService
from .permissions import enforce_permission
from .security import build_content_disposition


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc).strip("'\""))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="حدث خطأ غير متوقع في وحدة القوائم المالية.")


def build_fin_reports_router(
    fin_svc: FinancialReportsService,
    get_current_session: Callable,
) -> APIRouter:
    router = APIRouter(prefix="/api/fin-reports", tags=["financial-reports"])

    @router.get("/trial-balance")
    def api_trial_balance(
        date_from: str = Query(...),
        date_to: str = Query(...),
        branch_id: Optional[int] = Query(default=None),
        cost_center_id: Optional[int] = Query(default=None),
        hide_zero: bool = Query(default=True),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "FinancialStatements", "view")
        try:
            return fin_svc.get_trial_balance(date_from, date_to, branch_id, cost_center_id, hide_zero)
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/income-statement")
    def api_income_statement(
        date_from: str = Query(...),
        date_to: str = Query(...),
        branch_id: Optional[int] = Query(default=None),
        cost_center_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "FinancialStatements", "view")
        try:
            return fin_svc.get_income_statement(date_from, date_to, branch_id, cost_center_id)
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/balance-sheet")
    def api_balance_sheet(
        as_of_date: str = Query(...),
        branch_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "FinancialStatements", "view")
        try:
            return fin_svc.get_balance_sheet(as_of_date, branch_id)
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/aging")
    def api_aging_report(
        party_type: str = Query(default="CUSTOMERS"),
        as_of_date: str = Query(default=""),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "AgingReports", "view")
        try:
            return fin_svc.get_aging_report(party_type, as_of_date)
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/export-excel")
    def api_export_fin_excel(
        report_type: str = Query(...),
        date_from: str = Query(default=""),
        date_to: str = Query(default=""),
        as_of_date: str = Query(default=""),
        party_type: str = Query(default="CUSTOMERS"),
        branch_id: Optional[int] = Query(default=None),
        cost_center_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        rt = report_type.strip().lower()
        screen = "AgingReports" if rt == "aging" else "FinancialStatements"
        enforce_permission(session.permissions, screen, "view")
        enforce_permission(session.permissions, screen, "print")
        try:
            if rt == "trial_balance":
                data = fin_svc.get_trial_balance(date_from, date_to, branch_id, cost_center_id)
            elif rt == "income_statement":
                data = fin_svc.get_income_statement(date_from, date_to, branch_id, cost_center_id)
            elif rt == "balance_sheet":
                data = fin_svc.get_balance_sheet(as_of_date or date_to, branch_id)
            elif rt == "aging":
                data = fin_svc.get_aging_report(party_type, as_of_date)
            else:
                raise ValueError("نوع التقرير غير مدعوم.")
            xlsx = fin_svc.export_excel(rt, data)
            return Response(
                content=xlsx,
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={"Content-Disposition": build_content_disposition("attachment", f"Financial_{rt}.xlsx")},
            )
        except Exception as exc:
            raise _map_err(exc)

    return router
