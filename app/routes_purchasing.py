"""FastAPI Router for ERP Phase 4 Suppliers, Purchase Invoices & WAC (/api/purchasing/*)."""
from __future__ import annotations

from typing import Callable, List, Optional
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, field_validator

from .amounts import legacy_input_number

from .decimal_route import DecimalJSONRoute, FinancialInput
from .permissions import enforce_permission
from .posting_transaction import PostingConflict
from .purchasing_store import PurchasingService


class SupplierPayload(FinancialInput):
    supplier_code: Optional[str] = None
    supplier_name: str
    phone: str = ""
    email: str = ""
    address: str = ""
    tax_no: str = ""
    account_id: Optional[int] = None
    supplier_group_id: Optional[int] = None
    is_active: bool = True


class SupplierUpdatePayload(SupplierPayload):
    supplier_name: Optional[str] = None


class PurchaseLinePayload(FinancialInput):
    item_id: int
    unit_id: int
    quantity: float
    unit_price_foreign: float

    @field_validator("quantity", "unit_price_foreign", "vat_rate", mode="before")
    @classmethod
    def preserve_numeric_input(cls, value):
        return None if value is None else legacy_input_number(value)

    vat_treatment: Optional[str] = None
    vat_rate: Optional[float] = None
    vat_mode: Optional[str] = None
    is_vat_recoverable: Optional[bool] = None


class LandedCostPayload(FinancialInput):
    cost_type: str
    amount_base: float

    @field_validator("amount_base", mode="before")
    @classmethod
    def preserve_numeric_input(cls, value):
        return legacy_input_number(value)

    credit_account_id: int
    notes: str = ""


class LotReceiptPayload(FinancialInput):
    item_id: int = Field(gt=0)
    batch_code: str = Field(min_length=1,max_length=100)
    expiry_date: date
    quantity: str = Field(max_length=20)

class PurchaseInvoicePayload(FinancialInput):
    @field_validator("exchange_rate", "discount_foreign", "tax_foreign", "vat_rate", mode="before")
    @classmethod
    def preserve_numeric_input(cls, value):
        return None if value is None else legacy_input_number(value)

    request_id: Optional[str] = Field(None, max_length=36)
    supplier_invoice_no: str = ""
    invoice_date: str
    due_date: Optional[str] = None
    supplier_id: int
    branch_id: Optional[int] = None
    store_id: int
    currency_id: Optional[int] = None
    exchange_rate: Optional[float] = None
    payment_type: str = "CREDIT"
    cash_box_id: Optional[int] = None
    bank_account_id: Optional[int] = None
    discount_foreign: float = 0.0
    tax_foreign: float = 0.0
    vat_mode: Optional[str] = None
    vat_treatment: Optional[str] = None
    vat_rate: Optional[float] = None
    notes: str = ""
    lines: List[PurchaseLinePayload]
    landed_costs: List[LandedCostPayload] = []
    lot_receipts: Optional[List[LotReceiptPayload]] = Field(default=None,max_length=200)


class PurchaseCancelPayload(FinancialInput):
    cancel_date: str
    reason: str


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, PostingConflict):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc).strip("'\""))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="حدث خطأ غير متوقع في وحدة المشتريات وتكاليف التوريد.")


def build_purchasing_router(
    purchasing_svc: PurchasingService,
    get_current_session: Callable,
) -> APIRouter:
    router = APIRouter(prefix="/api/purchasing", tags=["purchasing"], route_class=DecimalJSONRoute)

    # ---------- SUPPLIERS ----------
    @router.get("/suppliers")
    def api_list_suppliers(
        search: str = Query(default=""),
        include_inactive: bool = Query(default=False),
        group_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "Suppliers", "view")
        return {"items": purchasing_svc.list_suppliers(search=search, include_inactive=include_inactive, group_id=group_id)}

    @router.post("/suppliers")
    def api_create_supplier(body: SupplierPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Suppliers", "add")
        try:
            return {"ok": True, "item": purchasing_svc.create_supplier(body.dict(), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.put("/suppliers/{supplier_id}")
    def api_update_supplier(supplier_id: int, body: SupplierUpdatePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Suppliers", "edit")
        try:
            return {"ok": True, "item": purchasing_svc.update_supplier(supplier_id, body.dict(exclude_unset=True), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    # ---------- ITEM COSTS (WAC) ----------
    @router.get("/item-costs")
    def api_list_item_costs(search: str = Query(default=""), session=Depends(get_current_session)):
        enforce_permission(session.permissions, "PurchaseInvoices", "view")
        return {"items": purchasing_svc.list_item_costs(search=search)}

    # ---------- PURCHASE INVOICES ----------
    @router.get("/invoices")
    def api_list_invoices(
        supplier_id: Optional[int] = Query(default=None),
        status_filter: str = Query(default=""),
        search: str = Query(default=""),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=25, ge=1, le=200),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "PurchaseInvoices", "view")
        return purchasing_svc.list_purchase_invoices(supplier_id, status_filter, search, page, page_size,
            allowed_branches=getattr(session,"scoped_branch_ids",None),allowed_stores=getattr(session,"scoped_store_ids",None))

    @router.get("/invoices/{invoice_id}")
    def api_get_invoice(invoice_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "PurchaseInvoices", "view")
        try:
            return purchasing_svc.get_purchase_invoice(invoice_id,allowed_branches=getattr(session,"scoped_branch_ids",None),allowed_stores=getattr(session,"scoped_store_ids",None))
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/invoices")
    def api_create_invoice(body: PurchaseInvoicePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "PurchaseInvoices", "add")
        if not purchasing_svc.is_demo and not body.request_id:
            raise HTTPException(status_code=400, detail="معرف طلب الترحيل مطلوب. حدّث التطبيق.")
        try:
            data=body.model_dump(exclude={"lot_receipts"} if body.lot_receipts is None else set())
            return {"ok": True, "invoice": purchasing_svc.create_purchase_invoice(data, session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/invoices/{invoice_id}/cancel")
    def api_cancel_invoice(invoice_id: int, body: PurchaseCancelPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "PurchaseInvoices", "delete")
        try:
            return {"ok": True, "invoice": purchasing_svc.cancel_purchase_invoice(invoice_id, body.cancel_date, body.reason, session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    return router
