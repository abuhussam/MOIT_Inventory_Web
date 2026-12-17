"""FastAPI Router for ERP Phase 7 FX Revaluation & Fiscal Year-End Closing (/api/closing/*)."""
from __future__ import annotations

from typing import Callable, Optional

from .decimal_route import DecimalJSONRoute, FinancialInput
from fastapi import APIRouter, Depends, HTTPException, Query

from .closing_store import FiscalClosingService
from .permissions import enforce_permission


class FxRevalPayload(FinancialInput):
    currency_id: int
    reval_date: str
    closing_rate: float
    branch_id: Optional[int] = None
    notes: str = ""
    auto_reverse: bool = True
    reverse_date: Optional[str] = None


class YearClosingPayload(FinancialInput):
    fiscal_year_id: int
    notes: str = ""


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc).strip("'\""))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="حدث خطأ غير متوقع في وحدة الإقفال وإعادة التقييم.")


def build_closing_router(
    closing_svc: FiscalClosingService,
    get_current_session: Callable,
) -> APIRouter:
    router = APIRouter(route_class=DecimalJSONRoute, prefix="/api/closing", tags=["fiscal-closing"])

    @router.get("/fx-reval/preview")
    def api_fx_preview(
        currency_id: int = Query(...),
        reval_date: str = Query(...),
        closing_rate: float = Query(...),
        branch_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "FiscalClosing", "view")
        try:
            return closing_svc.preview_fx_revaluation(currency_id, reval_date, closing_rate, branch_id)
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/fx-reval/execute")
    def api_fx_execute(body: FxRevalPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "FiscalClosing", "add")
        try:
            return {"ok": True, "run": closing_svc.execute_fx_revaluation(body.currency_id, body.reval_date, body.closing_rate, session.user_id, body.branch_id, body.notes, auto_reverse=body.auto_reverse, reverse_date=body.reverse_date)}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/fx-reval/history")
    def api_fx_history(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "FiscalClosing", "view")
        return {"items": closing_svc.list_fx_revaluation_history()}

    @router.get("/year-end/preview")
    def api_year_preview(fiscal_year_id: int = Query(...), session=Depends(get_current_session)):
        enforce_permission(session.permissions, "FiscalClosing", "view")
        try:
            return closing_svc.preview_year_closing(fiscal_year_id)
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/year-end/execute")
    def api_year_execute(body: YearClosingPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "FiscalClosing", "add")
        try:
            return {"ok": True, "closing": closing_svc.execute_year_closing(body.fiscal_year_id, session.user_id, body.notes)}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/year-end/history")
    def api_year_history(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "FiscalClosing", "view")
        return {"items": closing_svc.list_year_closing_history()}

    return router
