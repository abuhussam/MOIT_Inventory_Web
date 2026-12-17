"""FastAPI Router for ERP Phase 1 Financial Core (/api/accounting/*)."""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import field_validator
from .decimal_route import DecimalJSONRoute, FinancialInput
from .amounts import legacy_input_number

from .accounting_store import AccountingCoreService
from .permissions import enforce_permission
from .policies_store import PolicyDisabledError


class BranchPayload(FinancialInput):
    branch_code: str = ""
    branch_name: str
    address: str = ""
    phone: str = ""
    is_main: bool = False
    is_active: bool = True
    store_ids: List[int] = []


class CurrencyPayload(FinancialInput):
    currency_code: str
    currency_name: str
    symbol: str = ""
    decimal_places: int = 2
    is_active: bool = True
    min_rate: Optional[float] = None
    max_rate: Optional[float] = None
    max_deviation_pct: Optional[float] = None


class ExchangeRatePayload(FinancialInput):
    currency_id: int
    rate_date: str
    exchange_rate: float
    notes: str = ""
    effective_at: Optional[str] = None
    buy_rate: Optional[float] = None
    sell_rate: Optional[float] = None
    rate_source: str = "MANUAL"
    force_override: bool = False

    @field_validator("exchange_rate", "buy_rate", "sell_rate", mode="before")
    @classmethod
    def preserve_rate_input(cls,value):
        return None if value is None else legacy_input_number(value)


class QuickFxUpdatePayload(FinancialInput):
    currency_id: int
    exchange_rate: float
    buy_rate: Optional[float] = None
    sell_rate: Optional[float] = None
    notes: str = ""
    rate_source: str = "QUICK_TICKER"
    force_override: bool = False

    @field_validator("exchange_rate", "buy_rate", "sell_rate", mode="before")
    @classmethod
    def preserve_rate_input(cls,value):
        return None if value is None else legacy_input_number(value)


class FiscalYearPayload(FinancialInput):
    year_code: str
    year_name: str
    start_date: str
    end_date: str


class PeriodTogglePayload(FinancialInput):
    is_closed: Optional[bool] = None
    period_status: Optional[str] = None
    reason: str = ""


class PostingWindowPayload(FinancialInput):
    allowed_backdate_days: Optional[int] = None
    allowed_future_days: Optional[int] = None


class AccountPayload(FinancialInput):
    is_monetary: Optional[bool] = None
    account_code: str = ""
    account_name: str
    parent_account_id: Optional[int] = None
    root_type: str = ""
    account_nature: str = ""
    is_posting: bool = True
    currency_id: Optional[int] = None
    require_cost_center: bool = False
    is_active: bool = True


class CostCenterPayload(FinancialInput):
    center_code: str = ""
    center_name: str
    parent_center_id: Optional[int] = None
    branch_id: Optional[int] = None
    is_active: bool = True


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, PolicyDisabledError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc).strip("'\""))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="حدث خطأ غير متوقع في وحدة النظام المحاسبي.")


def build_accounting_router(
    acct_svc: AccountingCoreService,
    get_current_session: Callable,
    policies_svc=None,
) -> APIRouter:
    router = APIRouter(prefix="/api/accounting", tags=["accounting-core"], route_class=DecimalJSONRoute)

    # ---------------- BRANCHES ----------------
    @router.get("/branches")
    def api_list_branches(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Branches", "view")
        return {"items": acct_svc.list_branches()}

    @router.post("/branches")
    def api_create_branch(body: BranchPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Branches", "add")
        try:
            return {"ok": True, "item": acct_svc.save_branch(body.dict(), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.put("/branches/{branch_id}")
    def api_update_branch(branch_id: int, body: BranchPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Branches", "edit")
        try:
            return {"ok": True, "item": acct_svc.save_branch(body.dict(), session.user_id, branch_id=branch_id)}
        except Exception as exc:
            raise _map_err(exc)

    # ---------------- CURRENCIES & RATES ----------------
    @router.get("/currencies")
    def api_list_currencies(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Currencies", "view")
        return {"items": acct_svc.list_currencies()}

    @router.post("/currencies")
    def api_create_currency(body: CurrencyPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Currencies", "add")
        try:
            return {"ok": True, "item": acct_svc.save_currency(body.dict(), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.put("/currencies/{currency_id}")
    def api_update_currency(currency_id: int, body: CurrencyPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Currencies", "edit")
        try:
            return {"ok": True, "item": acct_svc.save_currency(body.dict(), session.user_id, currency_id=currency_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/currencies/{currency_id}/set-base")
    def api_set_base_currency(currency_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Currencies", "edit")
        try:
            return {"ok": True, "item": acct_svc.set_base_currency(currency_id, session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/exchange-rates")
    def api_list_rates(currency_id: Optional[int] = Query(default=None), session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Currencies", "view")
        return {"items": acct_svc.list_exchange_rates(currency_id=currency_id)}

    @router.post("/exchange-rates")
    def api_add_rate(body: ExchangeRatePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Currencies", "add")
        if policies_svc:
            try: policies_svc.assert_module_enabled("mod_multi_currency")
            except Exception as exc: raise _map_err(exc)
        if body.force_override:
            enforce_permission(session.permissions, "Currencies", "edit")
        try:
            return {
                "ok": True,
                "item": acct_svc.add_exchange_rate(
                    body.currency_id,
                    body.rate_date,
                    body.exchange_rate,
                    body.notes,
                    session.user_id,
                    effective_at=body.effective_at,
                    buy_rate=body.buy_rate,
                    sell_rate=body.sell_rate,
                    rate_source=body.rate_source,
                    force_override=body.force_override,
                ),
            }
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/fx-live-ticker")
    def api_fx_live_ticker(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Currencies", "view")
        return {"ok": True, **acct_svc.get_live_fx_ticker()}

    @router.post("/fx-quick-update")
    def api_fx_quick_update(body: QuickFxUpdatePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Currencies", "add")
        if policies_svc:
            try: policies_svc.assert_module_enabled("mod_multi_currency")
            except Exception as exc: raise _map_err(exc)
        if body.force_override:
            enforce_permission(session.permissions, "Currencies", "edit")
        try:
            item = acct_svc.quick_update_exchange_rate(
                currency_id=body.currency_id,
                exchange_rate=body.exchange_rate,
                actor_id=session.user_id,
                buy_rate=body.buy_rate,
                sell_rate=body.sell_rate,
                notes=body.notes,
                rate_source=body.rate_source,
                force_override=body.force_override,
            )
            return {"ok": True, "item": item, "ticker": acct_svc.get_live_fx_ticker()}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/effective-rate")
    def api_effective_rate(
        currency_id: int = Query(...),
        on_date: str = Query(...),
        at_datetime: Optional[str] = Query(default=None),
        rate_type: str = Query(default="MID"),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "Currencies", "view")
        try:
            rate = acct_svc.get_effective_rate(currency_id, on_date, at_datetime=at_datetime, rate_type=rate_type)
            return {"ok": True, "currency_id": currency_id, "on_date": on_date, "at_datetime": at_datetime, "rate_type": rate_type.upper(), "exchange_rate": rate}
        except Exception as exc:
            raise _map_err(exc)

    # ---------------- FISCAL YEARS & PERIODS ----------------
    @router.get("/fiscal-years")
    def api_list_fiscal_years(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "FiscalPeriods", "view")
        return {"items": acct_svc.list_fiscal_years()}

    @router.post("/fiscal-years")
    def api_create_fiscal_year(body: FiscalYearPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "FiscalPeriods", "add")
        try:
            return {
                "ok": True,
                "item": acct_svc.create_fiscal_year(body.year_code, body.year_name, body.start_date, body.end_date, session.user_id),
            }
        except Exception as exc:
            raise _map_err(exc)

    @router.put("/fiscal-periods/{period_id}")
    def api_toggle_period(period_id: int, body: PeriodTogglePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "FiscalPeriods", "edit")
        try:
            if body.period_status:
                item = acct_svc.set_period_status(period_id, body.period_status, session.user_id, reason=body.reason)
            else:
                item = acct_svc.toggle_period_closed(period_id, bool(body.is_closed), session.user_id)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/posting-window")
    def api_get_posting_window(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "FiscalPeriods", "view")
        return {"ok": True, **acct_svc.get_posting_window()}

    @router.put("/posting-window")
    def api_save_posting_window(body: PostingWindowPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "FiscalPeriods", "edit")
        try:
            return {"ok": True, **acct_svc.save_posting_window(body.allowed_backdate_days, body.allowed_future_days, session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    # ---------------- CHART OF ACCOUNTS ----------------
    @router.get("/accounts")
    def api_list_accounts(
        search: str = Query(default=""),
        root_type: str = Query(default=""),
        include_inactive: bool = Query(default=True),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ChartOfAccounts", "view")
        return {"items": acct_svc.list_accounts(search=search, root_type=root_type, include_inactive=include_inactive)}

    @router.post("/accounts")
    def api_create_account(body: AccountPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ChartOfAccounts", "add")
        try:
            return {"ok": True, "item": acct_svc.create_account(body.dict(), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.put("/accounts/{account_id}")
    def api_update_account(account_id: int, body: AccountPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ChartOfAccounts", "edit")
        try:
            acct_svc.update_account(account_id, body.dict(), session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _map_err(exc)

    @router.delete("/accounts/{account_id}")
    def api_delete_account(account_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ChartOfAccounts", "delete")
        try:
            acct_svc.delete_account(account_id, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _map_err(exc)

    # ---------------- COST CENTERS ----------------
    @router.get("/cost-centers")
    def api_list_cost_centers(
        search: str = Query(default=""),
        include_inactive: bool = Query(default=True),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "CostCenters", "view")
        return {"items": acct_svc.list_cost_centers(search=search, include_inactive=include_inactive)}

    @router.post("/cost-centers")
    def api_create_cost_center(body: CostCenterPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "CostCenters", "add")
        if policies_svc:
            try: policies_svc.assert_module_enabled("mod_cost_centers")
            except Exception as exc: raise _map_err(exc)
        try:
            return {"ok": True, "item": acct_svc.save_cost_center(body.dict(), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.put("/cost-centers/{cost_center_id}")
    def api_update_cost_center(cost_center_id: int, body: CostCenterPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "CostCenters", "edit")
        if policies_svc:
            try: policies_svc.assert_module_enabled("mod_cost_centers")
            except Exception as exc: raise _map_err(exc)
        try:
            return {"ok": True, "item": acct_svc.save_cost_center(body.dict(), session.user_id, cost_center_id=cost_center_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.delete("/cost-centers/{cost_center_id}")
    def api_delete_cost_center(cost_center_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "CostCenters", "delete")
        if policies_svc:
            try: policies_svc.assert_module_enabled("mod_cost_centers")
            except Exception as exc: raise _map_err(exc)
        try:
            acct_svc.delete_cost_center(cost_center_id, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _map_err(exc)

    return router
