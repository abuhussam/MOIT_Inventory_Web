"""FastAPI Router for v19.0 Phase 3 — Partial Sales & Purchase Returns."""
from __future__ import annotations

from typing import Callable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, field_validator

from .amounts import legacy_input_number
from .posting_transaction import PostingConflict, committed_request

from .decimal_route import DecimalJSONRoute, FinancialInput
from .permissions import enforce_permission
from .policies_store import PolicyDisabledError
from .returns_store import PartialReturnsService


class ReturnLinePayload(FinancialInput):
    original_line_id: int
    quantity: float

    @field_validator("quantity", mode="before")
    @classmethod
    def preserve_numeric_input(cls, value):
        return legacy_input_number(value)


class LotReturnRow(FinancialInput):
    item_id: int = Field(gt=0)
    batch_code: Optional[str] = Field(default=None,max_length=100)
    quantity: str = Field(max_length=20)

class SalesReturnPayload(FinancialInput):
    request_id: Optional[str] = Field(None, max_length=36)
    original_invoice_id: int
    return_date: Optional[str] = None
    refund_type: str = "CREDIT_NOTE"
    cash_box_id: Optional[int] = None
    bank_account_id: Optional[int] = None
    reason: str = ""
    lines: List[ReturnLinePayload]
    lot_returns: Optional[List[LotReturnRow]] = Field(default=None,max_length=200)


class DistributedReturnPart(FinancialInput):
    refund_type: str = Field(max_length=20)
    cash_box_id: Optional[int] = None
    bank_account_id: Optional[int] = None
    lines: List[ReturnLinePayload] = Field(min_length=1,max_length=100)
    lot_returns: Optional[List[LotReturnRow]] = Field(default=None,max_length=200)


class DistributedReturnPayload(FinancialInput):
    request_id: str = Field(min_length=36,max_length=36)
    original_invoice_id: int = Field(gt=0)
    return_date: str
    reason: str = Field(min_length=1,max_length=250)
    parts: List[DistributedReturnPart] = Field(min_length=2,max_length=10)


class ReturnReversePayload(FinancialInput):
    reversal_date: str
    reason: str


class PurchaseReturnPayload(FinancialInput):
    request_id: Optional[str] = Field(None, max_length=36)
    original_invoice_id: int
    return_date: Optional[str] = None
    refund_type: str = "DEBIT_NOTE"
    cash_box_id: Optional[int] = None
    bank_account_id: Optional[int] = None
    reason: str = ""
    lines: List[ReturnLinePayload]
    lot_returns: Optional[List[LotReturnRow]] = Field(default=None,max_length=200)


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, PostingConflict):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, PolicyDisabledError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="حدث خطأ غير متوقع في وحدة المرتجعات.")


def build_returns_router(
    returns_svc: PartialReturnsService,
    get_current_session: Callable,
) -> APIRouter:
    router = APIRouter(prefix="/api/returns", tags=["partial-returns"], route_class=DecimalJSONRoute)

    @router.get("/sales")
    def api_list_sales_returns(
        invoice_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "PartialReturns", "view")
        return {"items": returns_svc.list_sales_returns(invoice_id=invoice_id)}

    @router.get("/sales/eligible/{invoice_id}")
    def api_sales_return_eligibility(
        invoice_id: int,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "PartialReturns", "view")
        try:
            import os
            result=returns_svc.get_sales_return_eligibility(invoice_id)
            result["distributed_enabled"]=(os.environ.get("MOIT_POS_MIXED_PILOT","0")=="1" and
                os.environ.get("MOIT_POS_WORKSPACE_PILOT","0")=="1" and result["payment_type"]=="MIXED")
            return result
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/{kind}/request-status/{request_id}")
    def api_return_request_status(kind: str, request_id: str, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "PartialReturns", "add")
        operation = {"sales": "create_sales_return", "purchases": "create_purchase_return", "distributed-sales":"create_distributed_sales_return"}.get(kind)
        if operation is None:
            raise HTTPException(status_code=404, detail="نوع المرتجع غير معروف.")
        try:
            result = committed_request(returns_svc.store, operation, session.user_id, request_id)
            return {"state": "COMMITTED", "item": result} if result is not None else {"state": "UNKNOWN"}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/sales")
    def api_create_sales_return(
        body: SalesReturnPayload,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "PartialReturns", "add")
        try:
            return {"ok": True, "item": returns_svc.create_sales_return(body.model_dump(exclude={"lot_returns"} if body.lot_returns is None else set()), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/distributed-sales")
    def api_distributed_sales_return(body: DistributedReturnPayload,session=Depends(get_current_session)):
        import os
        enforce_permission(session.permissions, "PartialReturns", "add")
        if os.environ.get("MOIT_POS_MIXED_PILOT","0")!="1" or os.environ.get("MOIT_POS_WORKSPACE_PILOT","0")!="1":
            raise HTTPException(status_code=404,detail="مسار المرتجع الموزع التجريبي غير مفعّل.")
        try:
            data=body.model_dump()
            for part in data["parts"]:
                if part["lot_returns"] is None:part.pop("lot_returns")
            return {"ok":True,"item":returns_svc.create_distributed_sales_return(data,session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/purchases")
    def api_list_purchase_returns(
        invoice_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "PartialReturns", "view")
        return {"items": returns_svc.list_purchase_returns(invoice_id=invoice_id)}

    @router.get("/purchases/eligible/{invoice_id}")
    def api_purchase_return_eligibility(
        invoice_id: int,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "PartialReturns", "view")
        try:
            return returns_svc.get_purchase_return_eligibility(invoice_id)
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/purchases")
    def api_create_purchase_return(
        body: PurchaseReturnPayload,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "PartialReturns", "add")
        try:
            return {"ok": True, "item": returns_svc.create_purchase_return(body.model_dump(exclude={"lot_returns"} if body.lot_returns is None else set()), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)


    @router.post("/sales/{return_id}/reverse")
    def api_reverse_sales_return(
        return_id: int,
        body: ReturnReversePayload,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "PartialReturns", "delete")
        try:
            return {"ok": True, "item": returns_svc.reverse_sales_return(return_id, body.reversal_date, body.reason, session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/purchases/{return_id}/reverse")
    def api_reverse_purchase_return(
        return_id: int,
        body: ReturnReversePayload,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "PartialReturns", "delete")
        try:
            return {"ok": True, "item": returns_svc.reverse_purchase_return(return_id, body.reversal_date, body.reason, session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    return router
