"""FastAPI Router for v19.0 Phase 5 — Optional Dual Approval (Maker-Checker) & Accountant Guide."""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from .decimal_route import DecimalJSONRoute, FinancialInput
from fastapi import APIRouter, Depends, HTTPException, Query

from .approvals_store import ApprovalsAndGuideService
from .permissions import enforce_permission


class ApprovalSubmitPayload(FinancialInput):
    module_code: str = "MANUAL"
    entity_type: str = "CUSTOM"
    entity_id: Optional[int] = None
    document_no: str = ""
    amount_base: float = 0.0
    summary_ar: str
    payload: Dict[str, Any] = {}


class ApprovalDecisionPayload(FinancialInput):
    decision_note: str = ""


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=str(exc))


def build_approvals_router(
    approvals_svc: ApprovalsAndGuideService,
    get_current_session: Callable,
) -> APIRouter:
    router = APIRouter(route_class=DecimalJSONRoute, prefix="/api/approvals", tags=["maker-checker-and-guide"])

    @router.get("")
    def api_list_approvals(
        status: Optional[str] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ApprovalsCenter", "view")
        return approvals_svc.list_requests(status=status)

    @router.post("/submit")
    def api_submit_approval(
        body: ApprovalSubmitPayload,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ApprovalsCenter", "add")
        # Executable requests must be created by the document service itself.
        if body.entity_type.strip().upper() in {"GL_JOURNAL", "TREASURY_VOUCHER"}:
            raise HTTPException(status_code=403, detail="يجب تقديم هذا الطلب من شاشة المستند الأصلية.")
        try:
            item = approvals_svc.submit_request(
                module_code=body.module_code,
                entity_type=body.entity_type,
                entity_id=body.entity_id,
                document_no=body.document_no,
                amount_base=body.amount_base,
                summary_ar=body.summary_ar,
                maker_user_id=session.user_id,
                payload=body.payload,
            )
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/{request_id}/approve")
    def api_approve_request(
        request_id: int,
        body: ApprovalDecisionPayload,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ApprovalsCenter", "edit")
        try:
            return approvals_svc.approve_request(request_id, session.user_id, body.decision_note)
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/{request_id}/reject")
    def api_reject_request(
        request_id: int,
        body: ApprovalDecisionPayload,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ApprovalsCenter", "edit")
        try:
            return approvals_svc.reject_request(request_id, session.user_id, body.decision_note)
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/guide")
    def api_accountant_guide(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "AccountantGuide", "view")
        return approvals_svc.get_accountant_guide()

    return router
