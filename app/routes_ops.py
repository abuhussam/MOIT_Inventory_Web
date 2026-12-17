"""FastAPI router for Phase 3: Transactions, Attachments, A4 Invoice & Annual Inventory."""
from __future__ import annotations

import base64
import hashlib
from datetime import date
from typing import Any, Callable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import Field, field_validator

from .amounts import stock_quantity, exact_stock_input

from .ops_store import OperationsService
from .inventory_lot_live import annual_lot_template
from .decimal_route import DecimalJSONRoute, FinancialInput
from .permissions import enforce_permission, has_permission
from .security import build_content_disposition
from .posting_transaction import PostingConflict, committed_request, transaction
from .record_scope import require_transfer_payload


class TransactionLineIn(FinancialInput):
    item_id: int
    unit_id: int
    quantity: float = Field(..., gt=0)

    @field_validator("quantity", mode="before")
    @classmethod
    def validate_quantity(cls, value):
        return stock_quantity(value)


class SaveTransactionPayload(FinancialInput):
    request_id: Optional[str] = Field(None, max_length=36)
    trans_type: str
    from_store_id: Optional[int] = None
    to_store_id: Optional[int] = None
    trans_date: Optional[str] = None
    ordered_by: str = ""
    director_id: Optional[int] = None
    directed_entity_id: Optional[int] = None
    driver_id: Optional[int] = None
    sector_id: Optional[int] = None
    vehicle_id: Optional[int] = None
    is_oil_change: bool = False
    current_meter: Optional[float] = Field(default=None, ge=0)
    next_oil_change_meter: Optional[float] = Field(default=None, ge=0)
    notes: str = ""
    lines: List[TransactionLineIn] = Field(..., min_items=1)


class QuickAddLookupPayload(FinancialInput):
    name: str = Field(..., min_length=1, max_length=200)


class CancelPayload(FinancialInput):
    reason: str = Field(..., min_length=2, max_length=500)


class AttachmentUploadPayload(FinancialInput):
    file_name: str = Field(..., min_length=1, max_length=260)
    content_base64: str = Field(..., min_length=1)


class CreateAnnualSessionPayload(FinancialInput):
    inventory_year: int = Field(..., ge=2000, le=2100)
    store_id: int
    inventory_date: str
    notes: str = ""


class SaveAnnualLinePayload(FinancialInput):
    counted_quantity: float = Field(..., ge=0)

    @field_validator("counted_quantity", mode="before")
    @classmethod
    def validate_count(cls, value):
        return exact_stock_input(value, nonnegative=True)
    notes: str = ""


class ScanIncrementPayload(FinancialInput):
    item_code: str = Field(..., min_length=1, max_length=100)
    delta: Optional[float] = None
    set_qty: Optional[float] = None

    @field_validator("delta", "set_qty", mode="before")
    @classmethod
    def validate_quantity(cls, value):
        return None if value is None else exact_stock_input(value)


class AnnualLotCountRow(FinancialInput):
    item_id: int = Field(gt=0)
    batch_code: Optional[str] = Field(default=None,max_length=100)
    expiry_date: Optional[date] = None
    quantity: str = Field(max_length=20)

class TransitionSessionPayload(FinancialInput):
    notes: str = ""
    lot_counts: Optional[List[AnnualLotCountRow]] = Field(default=None,max_length=1000)
    lot_evidence: Optional[str] = Field(default=None,max_length=200)


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, PostingConflict):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, KeyError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc).strip("'\""))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


def build_ops_router(ops_svc: OperationsService, get_current_session: Callable) -> APIRouter:
    router = APIRouter(prefix="/api/ops", tags=["Operations"], route_class=DecimalJSONRoute)

    @router.get("/lookups")
    def api_ops_lookups(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Transactions", "view")
        return ops_svc.get_ops_lookups()

    @router.get("/stock-balance")
    def api_stock_balance(store_id: int, item_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Transactions", "view")
        return {"store_id": store_id, "item_id": item_id, "balance": ops_svc.get_stock_balance(store_id, item_id)}

    @router.get("/transactions")
    def api_list_transactions(
        trans_type: str = "",
        store_id: Optional[int] = Query(default=None),
        search: str = "",
        include_cancelled: bool = True,
        oil_only: bool = False,
        cancelled_only: bool = False,
        page: Optional[int] = Query(default=None, ge=1),
        page_size: int = Query(default=25, ge=1, le=500),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "Transactions", "view")
        scope=getattr(session,'scoped_store_ids',None)
        if page is not None or scope is not None:
            return ops_svc.list_transactions_paged(
                trans_type=trans_type, store_id=store_id, search=search,
                include_cancelled=include_cancelled, oil_only=oil_only, cancelled_only=cancelled_only, page=page or 1, page_size=page_size, allowed_stores=scope,
            )
        rows = ops_svc.list_transactions(trans_type=trans_type, store_id=store_id, search=search, include_cancelled=include_cancelled)
        return {"items": rows, "total_count": len(rows), "page": 1, "page_size": len(rows) or page_size, "total_pages": 1}

    @router.get("/transactions/{trans_id}")
    def api_get_transaction(trans_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Transactions", "view")
        try:
            return {"item": ops_svc.get_transaction_detail(trans_id,allowed_stores=getattr(session,'scoped_store_ids',None))}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/transactions")
    def api_save_transaction(body: SaveTransactionPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Transactions", "add")
        if not ops_svc.is_demo and not body.request_id:
            raise HTTPException(status_code=400, detail="معرف طلب الحركة مطلوب. حدّث التطبيق.")
        try:
            payload=body.dict()
            scope=getattr(session,"scoped_store_ids",None)
            if scope is None:
                item=ops_svc.save_transaction(payload,session.user_id)
            else:
                require_transfer_payload(scope,payload)
                if not body.request_id:
                    raise HTTPException(status_code=400,detail="معرف طلب الحركة مطلوب.")
                # Same serializable unit as posting and request replay. Recheck
                # current record before returning any cached success.
                with transaction(ops_svc.store):
                    item=ops_svc.save_transaction(payload,session.user_id)
                    current=ops_svc.get_transaction_detail(item["trans_id"],allowed_stores=scope,include_link_ids=True)
                    require_transfer_payload(scope,current)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _map_err(exc)

    @router.put("/transactions/{trans_id}")
    def api_update_transaction(trans_id: int, body: SaveTransactionPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Transactions", "edit")
        if not ops_svc.is_demo and not body.request_id:
            raise HTTPException(status_code=400, detail="معرف طلب الحركة مطلوب. حدّث التطبيق.")
        try:
            item = ops_svc.update_transaction(trans_id, body.dict(), session.user_id)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/transaction-requests/{request_id}")
    def api_transaction_request_status(request_id: str, operation: str = Query("create"), session=Depends(get_current_session)):
        if operation not in ("create", "update"):
            raise HTTPException(status_code=400, detail="نوع العملية غير صالح.")
        enforce_permission(session.permissions, "Transactions", "add" if operation == "create" else "edit")
        try:
            scope=getattr(session,"scoped_store_ids",None)
            if scope is None:
                result = committed_request(ops_svc.store, "save_transaction" if operation == "create" else "update_transaction",
                                           session.user_id, request_id)
            else:
                # Re-authorize recovered results under the current grant in the
                # same transaction; never expose a stale cached document ID.
                with transaction(ops_svc.store):
                    result=committed_request(ops_svc.store,"save_transaction",session.user_id,request_id)
                    if result is not None:
                        current=ops_svc.get_transaction_detail(result["trans_id"],allowed_stores=scope,include_link_ids=True)
                        require_transfer_payload(scope,current)
            return {"status": "COMMITTED", "trans_id": result["trans_id"]} if result is not None else {"status": "NOT_FOUND"}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/transactions/{trans_id}/nav")
    def api_transaction_nav(trans_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Transactions", "view")
        return ops_svc.get_transaction_nav(trans_id)

    @router.post("/quick-add/{kind}")
    def api_quick_add_lookup(kind: str, body: QuickAddLookupPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Transactions", "add")
        try:
            return {"ok": True, "item": ops_svc.master.create_lookup(kind, body.name, session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/transactions/{trans_id}/cancel")
    def api_cancel_transaction(trans_id: int, body: CancelPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Transactions", "delete")
        try:
            ops_svc.cancel_transaction(trans_id, body.reason, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/transactions/{trans_id}/attachments")
    def api_upload_attachment(trans_id: int, body: AttachmentUploadPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Transactions", "edit")
        try:
            raw = base64.b64decode(body.content_base64, validate=True)
            if len(raw) > 15 * 1024 * 1024:
                raise ValueError("الحد الأقصى لحجم المرفق هو 15 ميجابايت.")
            att = ops_svc.add_attachment(trans_id, body.file_name, raw, session.user_id)
            return {"ok": True, "attachment": att}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/attachments/{attachment_id}")
    def api_stream_attachment(attachment_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Transactions", "view")
        try:
            fname, mime, raw = ops_svc.get_attachment_content(attachment_id,allowed_stores=getattr(session,'scoped_store_ids',None))
            etag = hashlib.sha256(raw).hexdigest()[:16]
            return Response(
                content=raw,
                media_type=mime,
                headers={
                    "Content-Disposition": build_content_disposition("inline" if mime in ("application/pdf","image/jpeg","image/png","image/gif","image/webp") else "attachment", fname),
                    "Content-Security-Policy": "sandbox; default-src 'none'",
                    "X-Content-Type-Options": "nosniff",
                    "ETag": f'"{etag}"',
                    "Cache-Control": "private, no-store",
                },
            )
        except Exception as exc:
            raise _map_err(exc)

    # ---------- ANNUAL INVENTORY ----------
    @router.get("/annual-inventory")
    def api_list_annual(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "AnnualInventory", "view")
        return {
            "items": ops_svc.list_annual_sessions(),
            "operational_stores": ops_svc.get_ops_lookups()["operational_stores"],
        }

    @router.post("/annual-inventory")
    def api_create_annual(body: CreateAnnualSessionPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "AnnualInventory", "add")
        try:
            return {"ok": True, "item": ops_svc.create_annual_session(body.inventory_year, body.store_id, body.inventory_date, body.notes, session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/annual-inventory/{inventory_id}")
    def api_get_annual(inventory_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "AnnualInventory", "view")
        try:
            return {"item": ops_svc.get_annual_session_detail(inventory_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/annual-inventory/{inventory_id}/lot-template")
    def api_annual_lot_template(inventory_id:int,session=Depends(get_current_session)):
        enforce_permission(session.permissions,"AnnualInventory","view")
        enforce_permission(session.permissions,"AnnualInventory","edit")
        if ops_svc.is_demo:return {"items":[],"rows":[],"posting":False}
        try:return annual_lot_template(ops_svc.store,inventory_id)
        except Exception as exc:raise _map_err(exc)

    @router.put("/annual-inventory/lines/{line_id}")
    def api_save_annual_line(line_id: int, body: SaveAnnualLinePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "AnnualInventory", "edit")
        try:
            ops_svc.save_annual_line(line_id, body.counted_quantity, body.notes, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/annual-inventory/{inventory_id}/{action}")
    def api_transition_annual(inventory_id: int, action: str, body: TransitionSessionPayload, session=Depends(get_current_session)):
        req_perm = "delete" if action == "cancel" else "edit"
        enforce_permission(session.permissions, "AnnualInventory", req_perm)
        try:
            extra={}
            if body.lot_counts is not None:
                extra={"lot_counts":[r.model_dump() for r in body.lot_counts],"lot_evidence":body.lot_evidence}
            return {"ok": True, "item": ops_svc.transition_annual_session(inventory_id, action, body.notes, session.user_id,**extra)}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/items/by-code/{code}")
    def api_item_by_code(code: str, store_id: Optional[int] = Query(default=None), session=Depends(get_current_session)):
        if not (
            has_permission(session.permissions, "Transactions", "view")
            or has_permission(session.permissions, "AnnualInventory", "view")
            or has_permission(session.permissions, "Items", "view")
        ):
            enforce_permission(session.permissions, "Transactions", "view")
        try:
            return {"item": ops_svc.get_item_by_code(code, store_id=store_id)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc).strip("'\""))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.post("/inventory/{inventory_id}/scan-increment")
    def api_scan_increment(inventory_id: int, body: ScanIncrementPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "AnnualInventory", "edit")
        try:
            res = ops_svc.scan_increment_annual_line(
                inventory_id, body.item_code, delta=body.delta, set_qty=body.set_qty, actor_id=session.user_id
            )
            return {"ok": True, "line": res}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc).strip("'\""))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    return router
