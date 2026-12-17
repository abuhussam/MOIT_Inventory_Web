"""FastAPI Router for v19.0 Phase 2 — Value Added Tax (VAT) Return & Calculation Preview."""
from __future__ import annotations

import datetime as dt
from typing import Any, Callable, Optional

from .decimal_route import DecimalJSONRoute, FinancialInput
from fastapi import APIRouter, Depends, HTTPException, Query

from .permissions import enforce_permission, has_permission
from .vat_engine import VatReportService, compute_invoice_vat


class VatPreviewPayload(FinancialInput):
    subtotal_foreign: float = 0.0
    discount_foreign: float = 0.0
    exchange_rate: float = 1.0
    vat_mode: Optional[str] = None
    vat_treatment: Optional[str] = None
    vat_rate: Optional[float] = None


def build_vat_router(
    vat_svc: VatReportService,
    policies_svc: Any,
    get_current_session: Callable,
) -> APIRouter:
    router = APIRouter(route_class=DecimalJSONRoute, prefix="/api/vat", tags=["vat-engine"])

    @router.get("/return")
    def api_vat_return(
        date_from: str = Query(default=""),
        date_to: str = Query(default=""),
        branch_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "VatReturn", "view")
        today = dt.date.today()
        d_from = date_from.strip() or f"{today.year}-01-01"
        d_to = date_to.strip() or today.strftime("%Y-%m-%d")
        try:
            return vat_svc.get_vat_return(date_from=d_from, date_to=d_to, branch_id=branch_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.post("/preview")
    def api_vat_preview(
        body: VatPreviewPayload,
        session=Depends(get_current_session),
    ):
        # Any user with Sales, Purchases, or VatReturn view can preview server-authoritative VAT math
        allowed = any(
            has_permission(session.permissions, scr, "view")
            for scr in ("SalesInvoices", "QuickPOS", "PurchaseInvoices", "VatReturn", "OrganizationSettings")
        )
        if not allowed:
            raise HTTPException(status_code=403, detail="لا تملك صلاحية معاينة احتساب ضريبة القيمة المضافة.")
        pvals = policies_svc.get_effective_policies()["values"] if policies_svc else {}
        try:
            return compute_invoice_vat(
                subtotal_foreign=body.subtotal_foreign,
                discount_foreign=body.discount_foreign,
                exchange_rate=body.exchange_rate,
                policies_values=pvals,
                requested_vat_mode=body.vat_mode,
                requested_vat_treatment=body.vat_treatment,
                requested_vat_rate=body.vat_rate,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    return router
