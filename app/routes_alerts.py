"""FastAPI router for Proactive Alerts Center (Phase 3)."""
from __future__ import annotations

from typing import Any, Callable, Dict

from fastapi import APIRouter, Depends, Query

from .alerts_store import AlertsService
from .permissions import enforce_permission


def build_alerts_router(svc: AlertsService, get_current_session: Callable) -> APIRouter:
    router = APIRouter(prefix="/api/alerts", tags=["Alerts"])

    @router.get("/summary")
    def get_alerts_summary(
        oil_threshold_km: float = Query(default=500.0, ge=0.0, le=50000.0),
        session=Depends(get_current_session),
    ) -> Dict[str, Any]:
        enforce_permission(session.permissions, "Dashboard", "view")
        return svc.get_alerts_summary(oil_threshold_km=oil_threshold_km)

    return router
