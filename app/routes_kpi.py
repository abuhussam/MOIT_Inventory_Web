"""FastAPI Router for ERP Phase 8 Executive KPIs Command Center (/api/kpi/*)."""
from __future__ import annotations

from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from .kpi_store import ExecutiveKPIService
from .permissions import enforce_permission
from .security import build_content_disposition


def build_kpi_router(
    kpi_svc: ExecutiveKPIService,
    get_current_session: Callable,
) -> APIRouter:
    router = APIRouter(prefix="/api/kpi", tags=["executive-kpi"])

    @router.get("/executive")
    def api_executive_kpi(
        year: Optional[int] = Query(default=None),
        branch_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ExecutiveKPIs", "view")
        try:
            return kpi_svc.get_executive_dashboard(year=year, branch_id=branch_id)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"تعذّر تحميل مؤشرات الأداء التنفيذية: {exc}")

    @router.get("/export-excel")
    def api_export_executive_excel(
        year: Optional[int] = Query(default=None),
        branch_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ExecutiveKPIs", "view")
        enforce_permission(session.permissions, "ExecutiveKPIs", "print")
        dash = kpi_svc.get_executive_dashboard(year=year, branch_id=branch_id)
        xlsx = kpi_svc.export_boardroom_excel(dash)
        return Response(
            content=xlsx,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": build_content_disposition("attachment", f"Executive_KPIs_{dash['year']}.xlsx")},
        )

    return router
