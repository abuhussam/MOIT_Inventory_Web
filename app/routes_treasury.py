"""FastAPI Router for ERP Phase 3 Treasury & Post-Dated Cheques (/api/treasury/*)."""
from __future__ import annotations

from typing import Callable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, field_validator

from .amounts import legacy_input_number

from .decimal_route import DecimalJSONRoute, FinancialInput
from .permissions import enforce_permission
from .posting_transaction import PostingConflict
from .policies_store import PolicyDisabledError
from .treasury_store import TreasuryService


class CashBoxPayload(FinancialInput):
    box_code: Optional[str] = None
    box_name: str
    branch_id: Optional[int] = None
    account_id: Optional[int] = None
    currency_id: Optional[int] = None
    is_active: bool = True


class BankAccountPayload(FinancialInput):
    bank_code: Optional[str] = None
    bank_name: str
    account_number: str = ""
    iban: str = ""
    branch_id: Optional[int] = None
    account_id: Optional[int] = None
    currency_id: Optional[int] = None
    is_active: bool = True


class VoucherAllocationPayload(FinancialInput):
    invoice_type: Optional[str] = None
    invoice_id: int
    allocated_foreign: float

    @field_validator("allocated_foreign", mode="before")
    @classmethod
    def preserve_numeric_input(cls, value):
        return legacy_input_number(value)


class VoucherCreatePayload(FinancialInput):
    @field_validator("exchange_rate", "amount_foreign", mode="before")
    @classmethod
    def preserve_numeric_input(cls, value):
        return None if value is None else legacy_input_number(value)

    party_id: Optional[int] = None
    request_id: Optional[str] = Field(None, max_length=36)
    voucher_type: str
    payment_method: str = "CASH"
    voucher_date: str
    branch_id: Optional[int] = None
    cash_box_id: Optional[int] = None
    bank_account_id: Optional[int] = None
    counter_account_id: int
    cost_center_id: Optional[int] = None
    currency_id: Optional[int] = None
    exchange_rate: Optional[float] = None
    amount_foreign: float
    party_name: str = ""
    description: str
    cheque_no: str = ""
    cheque_due_date: str = ""
    cheque_bank_name: str = ""
    allocations: List[VoucherAllocationPayload] = []


class VoucherCancelPayload(FinancialInput):
    cancel_date: str
    reason: str


class ChequeClearPayload(FinancialInput):
    bank_account_id: int
    clear_date: str
    notes: str = ""


class ChequeBouncePayload(FinancialInput):
    bounce_date: str
    reason: str


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, PostingConflict):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, PolicyDisabledError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc).strip("'\""))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="حدث خطأ غير متوقع في وحدة الخزينة والبنوك.")


def build_treasury_router(
    treasury_svc: TreasuryService,
    get_current_session: Callable,
    policies_svc=None,
) -> APIRouter:
    router = APIRouter(prefix="/api/treasury", tags=["treasury"], route_class=DecimalJSONRoute)

    @router.get("/summary")
    def api_treasury_summary(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "TreasurySetup", "view")
        return treasury_svc.get_summary()

    # ---------- CASH BOXES ----------
    @router.get("/cash-boxes")
    def api_list_cash_boxes(include_inactive: bool = Query(default=False), session=Depends(get_current_session)):
        enforce_permission(session.permissions, "TreasurySetup", "view")
        return {"items": treasury_svc.list_cash_boxes(include_inactive=include_inactive)}

    @router.post("/cash-boxes")
    def api_create_cash_box(body: CashBoxPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "TreasurySetup", "add")
        try:
            return {"ok": True, "item": treasury_svc.create_cash_box(body.dict(), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.put("/cash-boxes/{cash_box_id}")
    def api_update_cash_box(cash_box_id: int, body: CashBoxPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "TreasurySetup", "edit")
        try:
            return {"ok": True, "item": treasury_svc.update_cash_box(cash_box_id, body.dict(), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    # ---------- BANK ACCOUNTS ----------
    @router.get("/bank-accounts")
    def api_list_bank_accounts(include_inactive: bool = Query(default=False), session=Depends(get_current_session)):
        enforce_permission(session.permissions, "TreasurySetup", "view")
        return {"items": treasury_svc.list_bank_accounts(include_inactive=include_inactive)}

    @router.post("/bank-accounts")
    def api_create_bank_account(body: BankAccountPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "TreasurySetup", "add")
        try:
            return {"ok": True, "item": treasury_svc.create_bank_account(body.dict(), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.put("/bank-accounts/{bank_account_id}")
    def api_update_bank_account(bank_account_id: int, body: BankAccountPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "TreasurySetup", "edit")
        try:
            return {"ok": True, "item": treasury_svc.update_bank_account(bank_account_id, body.dict(), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/open-invoices")
    def api_list_open_invoices(
        voucher_type: str = Query(...),
        counter_account_id: Optional[int] = Query(default=None),
        currency_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "TreasuryVouchers", "view")
        try:
            return {"items": treasury_svc.list_open_invoices(voucher_type, counter_account_id=counter_account_id, currency_id=currency_id)}
        except Exception as exc:
            raise _map_err(exc)

    # ---------- VOUCHERS ----------
    @router.get("/vouchers")
    def api_list_vouchers(
        voucher_type: str = Query(default=""),
        payment_method: str = Query(default=""),
        status_filter: str = Query(default=""),
        date_from: str = Query(default=""),
        date_to: str = Query(default=""),
        search: str = Query(default=""),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=25, ge=1, le=200),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "TreasuryVouchers", "view")
        try:
            return treasury_svc.list_vouchers(voucher_type, payment_method, status_filter, date_from, date_to, search, page, page_size)
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/vouchers/{voucher_id}")
    def api_get_voucher(voucher_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "TreasuryVouchers", "view")
        try:
            return treasury_svc.get_voucher(voucher_id)
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/vouchers")
    def api_create_voucher(body: VoucherCreatePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "TreasuryVouchers", "add")
        if not treasury_svc.is_demo and not body.request_id:
            raise HTTPException(status_code=400, detail="معرف طلب الترحيل مطلوب. حدّث التطبيق.")
        if policies_svc and str(body.payment_method or "").strip().upper() == "CHEQUE":
            try: policies_svc.assert_module_enabled("mod_cheques")
            except Exception as exc: raise _map_err(exc)
        try:
            res = treasury_svc.create_voucher(body.dict(), session.user_id)
            out = {"ok": True, "voucher": res}
            if isinstance(res, dict) and res.get("pending_approval"):
                out["pending_approval"] = True
                out["approval_request"] = res.get("approval_request")
            return out
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/vouchers/{voucher_id}/cancel")
    def api_cancel_voucher(voucher_id: int, body: VoucherCancelPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "TreasuryVouchers", "delete")
        try:
            return {"ok": True, "voucher": treasury_svc.cancel_voucher(voucher_id, body.cancel_date, body.reason, session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    # ---------- CHEQUES ----------
    @router.get("/cheques")
    def api_list_cheques(
        cheque_type: str = Query(default=""),
        status_filter: str = Query(default=""),
        search: str = Query(default=""),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ChequesRegister", "view")
        return {"items": treasury_svc.list_cheques(cheque_type, status_filter, search)}

    @router.post("/cheques/{cheque_id}/clear")
    def api_clear_cheque(cheque_id: int, body: ChequeClearPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ChequesRegister", "edit")
        try:
            return {"ok": True, "cheque": treasury_svc.clear_cheque(cheque_id, body.bank_account_id, body.clear_date, body.notes, session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/cheques/{cheque_id}/bounce")
    def api_bounce_cheque(cheque_id: int, body: ChequeBouncePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ChequesRegister", "edit")
        try:
            return {"ok": True, "cheque": treasury_svc.bounce_cheque(cheque_id, body.bounce_date, body.reason, session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    return router
