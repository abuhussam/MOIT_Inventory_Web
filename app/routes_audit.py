"""FastAPI router for Comprehensive Audit Log & RTL Excel Export (Phase 3)."""
from __future__ import annotations

from typing import Any, Callable, Dict

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from .audit_store import AuditService
from .permissions import has_permission
from .security import build_content_disposition


def _enforce_audit_view(permissions: Dict[str, Dict[str, Any]]) -> None:
    if not has_permission(permissions, "AuditLog", "view"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="ليس لديك صلاحية استعراض سجل التدقيق الأمني الشامل.",
        )


def build_audit_router(svc: AuditService, get_current_session: Callable) -> APIRouter:
    router = APIRouter(prefix="/api/audit", tags=["Audit"])

    @router.get("/financial-integrity")
    def financial_integrity(session=Depends(get_current_session)):
        _enforce_audit_view(session.permissions)
        from .audit_center import configured_center
        return configured_center()

    @router.get("/financial-integrity/export")
    def export_integrity(session=Depends(get_current_session)):
        import json
        from datetime import datetime, timezone
        from .audit_center import configured_center
        _enforce_audit_view(session.permissions)
        if not has_permission(session.permissions,"AuditLog","print"):
            raise HTTPException(status_code=403,detail="ليس لديك صلاحية تصدير نتائج التدقيق.")
        report=configured_center()
        if report["status"]!="AVAILABLE" or not report["jobs"]:
            raise HTTPException(status_code=409,detail="لا توجد أدلة تدقيق قابلة للتصدير.")
        # The report preserves differences and pending states, not a pass certificate.
        payload={"format":"MOIT_FINANCIAL_INTEGRITY_V1","exported_at":datetime.now(timezone.utc).isoformat(),
                 "report":report}
        return Response(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False),
                        media_type="application/json",
                        headers={"Content-Disposition":build_content_disposition("attachment","MOIT_Financial_Integrity.json"),
                                 "Cache-Control":"no-store"})

    @router.get("/filters")
    def get_audit_filters(session=Depends(get_current_session)) -> Dict[str, Any]:
        _enforce_audit_view(session.permissions)
        return {"ok": True, **svc.get_filter_options()}

    @router.get("/logs")
    def list_audit_logs(
        entity_name: str = Query(default=""),
        action_type: str = Query(default=""),
        performed_by: str = Query(default=""),
        date_from: str = Query(default=""),
        date_to: str = Query(default=""),
        search: str = Query(default=""),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=50, ge=1, le=500),
        complete: bool = False,
        session=Depends(get_current_session),
    ) -> Dict[str, Any]:
        _enforce_audit_view(session.permissions)
        if complete and not has_permission(session.permissions, "AuditLog", "print"):
            raise HTTPException(status_code=403, detail="ليس لديك صلاحية طباعة سجل التدقيق الكامل.")
        try:
            return svc.list_audit_logs(
                entity_name=entity_name,
                action_type=action_type,
                performed_by=performed_by,
                date_from=date_from,
                date_to=date_to,
                search=search,
                page=1 if complete else page,
                page_size=None if complete else page_size,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    @router.get("/export/excel")
    def export_audit_excel(
        entity_name: str = Query(default=""),
        action_type: str = Query(default=""),
        performed_by: str = Query(default=""),
        date_from: str = Query(default=""),
        date_to: str = Query(default=""),
        search: str = Query(default=""),
        session=Depends(get_current_session),
    ) -> Response:
        _enforce_audit_view(session.permissions)
        if not has_permission(session.permissions, "AuditLog", "print"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ليس لديك صلاحية تصدير سجل التدقيق الأمني إلى Excel.",
            )
        try:
            data = svc.list_audit_logs(
                entity_name=entity_name,
                action_type=action_type,
                performed_by=performed_by,
                date_from=date_from,
                date_to=date_to,
                search=search,
                page=1,
                page_size=None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        parts = []
        if entity_name:
            parts.append(f"الوحدة={entity_name}")
        if action_type:
            parts.append(f"العملية={action_type}")
        if performed_by:
            parts.append(f"المستخدم={performed_by}")
        if date_from or date_to:
            parts.append(f"الفترة={date_from or '...'} إلى {date_to or '...'}")
        if search:
            parts.append(f"بحث={search}")
        xlsx = svc.export_audit_excel(data["rows"], filters_summary=" | ".join(parts))
        return Response(
            content=xlsx,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": build_content_disposition("attachment", "AuditLog_Report.xlsx")},
        )

    return router
