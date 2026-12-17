"""FastAPI Router for v19.0 Phase 4 — Fixed Assets Register, Depreciation & Disposal."""
from __future__ import annotations

from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import field_validator
from .decimal_route import DecimalJSONRoute, FinancialInput
from .amounts import legacy_input_number

from .assets_store import FixedAssetsService
from .permissions import enforce_permission
from .policies_store import PolicyDisabledError


class FixedAssetCreatePayload(FinancialInput):
    asset_code: Optional[str] = None
    asset_name: str
    category_name: str = "عام"
    branch_id: Optional[int] = None
    cost_center_id: Optional[int] = None
    purchase_date: Optional[str] = None
    depreciation_start_date: Optional[str] = None
    acquisition_cost_base: float
    salvage_value_base: float = 0.0

    @field_validator('acquisition_cost_base','salvage_value_base',mode='before')
    @classmethod
    def preserve_amount(cls,value):
        return legacy_input_number(value)
    useful_life_months: int
    post_acquisition_journal: bool = False
    credit_account_id: Optional[int] = None
    notes: str = ""


class DepreciationRunPayload(FinancialInput):
    period_ym: str
    run_date: Optional[str] = None
    asset_id: Optional[int] = None


class AssetDisposalPayload(FinancialInput):
    disposal_date: str
    proceeds_base: float = 0.0

    @field_validator('proceeds_base',mode='before')
    @classmethod
    def preserve_amount(cls,value):
        return legacy_input_number(value)
    debit_account_id: Optional[int] = None


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, PolicyDisabledError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=str(exc))


def build_assets_router(
    assets_svc: FixedAssetsService,
    get_current_session: Callable,
) -> APIRouter:
    router = APIRouter(prefix="/api/assets", tags=["fixed-assets"], route_class=DecimalJSONRoute)

    @router.get("")
    def api_list_assets(
        status: Optional[str] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "FixedAssets", "view")
        return assets_svc.list_assets(status_filter=status)

    @router.post("")
    def api_create_asset(
        body: FixedAssetCreatePayload,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "FixedAssets", "add")
        try:
            return {"ok": True, "item": assets_svc.create_asset(body.dict(), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/residual-rounding")
    def api_residual_rounding_assets(
        as_of_ym: Optional[str] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "FixedAssets", "view")
        try:
            return assets_svc.list_residual_rounding_assets(as_of_ym=as_of_ym)
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/{asset_id}/runs")
    def api_asset_depr_runs(
        asset_id: int,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "FixedAssets", "view")
        return {"items": assets_svc.list_depreciation_runs(asset_id=asset_id)}

    @router.post("/depreciate")
    def api_run_depreciation(
        body: DepreciationRunPayload,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "FixedAssets", "add")
        try:
            return assets_svc.run_monthly_depreciation(
                period_ym=body.period_ym,
                actor_id=session.user_id,
                run_date=body.run_date,
                asset_id=body.asset_id,
            )
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/{asset_id}/dispose")
    def api_dispose_asset(
        asset_id: int,
        body: AssetDisposalPayload,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "FixedAssets", "edit")
        try:
            return assets_svc.dispose_asset(
                asset_id=asset_id,
                disposal_date=body.disposal_date,
                proceeds_base=body.proceeds_base,
                actor_id=session.user_id,
                debit_account_id=body.debit_account_id,
            )
        except Exception as exc:
            raise _map_err(exc)

    return router
