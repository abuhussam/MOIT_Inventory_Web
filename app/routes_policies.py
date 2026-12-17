"""FastAPI Router for v19.0 Phase 1 — Organization Settings & Policy Engine (/api/policies/*)."""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from .decimal_route import FinancialInput

from .permissions import enforce_permission
from .policies_store import PolicyConflictError, PolicyDisabledError, SystemPoliciesService


class PoliciesUpdatePayload(FinancialInput):
    values: Dict[str, Any]
    expected_revision: Optional[int] = None


class PresetApplyPayload(FinancialInput):
    expected_revision: Optional[int] = None


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, PolicyConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, PolicyDisabledError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc).strip("'\""))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="حدث خطأ غير متوقع في محرك إعدادات المنشأة.")


def build_policies_router(
    policies_svc: SystemPoliciesService,
    get_current_session: Callable,
) -> APIRouter:
    router = APIRouter(prefix="/api/policies", tags=["organization-policies"])

    @router.get("/effective")
    def api_get_effective_policies(session=Depends(get_current_session)):
        return {"ok": True, **policies_svc.get_effective_policies()}

    @router.get("/preset-diff/{preset_code}")
    def api_preset_diff(preset_code: str, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "OrganizationSettings", "view")
        try:
            return {"ok": True, **policies_svc.preview_preset_diff(preset_code)}
        except Exception as exc:
            raise _map_err(exc)

    @router.put("")
    def api_update_policies(body: PoliciesUpdatePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "OrganizationSettings", "edit")
        try:
            res = policies_svc.update_policies(
                body.values,
                actor_id=session.user_id,
                expected_revision=body.expected_revision,
            )
            return {"ok": True, **res}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/apply-preset/{preset_code}")
    def api_apply_preset(
        preset_code: str,
        body: Optional[PresetApplyPayload] = None,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "OrganizationSettings", "edit")
        try:
            exp_rev = body.expected_revision if body else None
            return policies_svc.apply_preset(preset_code, actor_id=session.user_id, expected_revision=exp_rev)
        except Exception as exc:
            raise _map_err(exc)

    return router
