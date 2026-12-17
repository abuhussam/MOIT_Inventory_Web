"""FastAPI Router for ERP Phase 5 Customers, Pricing, Sales Invoices & POS (/api/sales/*)."""
from __future__ import annotations

from typing import Callable, List, Optional
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, field_validator

from .amounts import legacy_input_number

from .decimal_route import DecimalJSONRoute, FinancialInput
from .permissions import enforce_permission
from .pos_barcodes import lookup_unit_barcode
from .inventory_lot_live import pos_plan
from .pos_workspace import register_workspace, enabled as pos_workspace_enabled
from .posting_transaction import PostingConflict, committed_request
from .policies_store import PolicyDisabledError
from .sales_store import SalesService


class CustomerPayload(FinancialInput):
    customer_code: Optional[str] = None
    customer_name: str
    phone: str = ""
    email: str = ""
    address: str = ""
    tax_no: str = ""
    credit_limit_base: Decimal = Decimal("0")
    account_id: Optional[int] = None
    customer_group_id: Optional[int] = None
    is_active: bool = True


class CustomerUpdatePayload(CustomerPayload):
    # PUT retains compatibility with existing complete forms; omitted fields stay unchanged.
    customer_name: Optional[str] = None


class ItemPricePayload(FinancialInput):
    item_id: int
    unit_id: int
    sale_price_base: float
    min_price_base: float = 0.0
    pricing_currency_id: Optional[int] = None
    pricing_unit_price: Optional[float] = None


class SalesLinePayload(FinancialInput):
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


class MixedTenderPayload(FinancialInput):
    method: str = Field(max_length=8)
    target_id: int = Field(gt=0)
    amount: str = Field(max_length=40)


class SalesInvoicePayload(FinancialInput):
    @field_validator("exchange_rate", "discount_foreign", "tax_foreign", "vat_rate", mode="before")
    @classmethod
    def preserve_numeric_input(cls, value):
        return None if value is None else legacy_input_number(value)

    request_id: Optional[str] = Field(None, max_length=36)
    invoice_date: str
    due_date: Optional[str] = None
    customer_id: int
    branch_id: Optional[int] = None
    store_id: int
    cost_center_id: Optional[int] = None
    currency_id: Optional[int] = None
    exchange_rate: Optional[float] = None
    payment_type: str = "CASH"
    cash_box_id: Optional[int] = None
    bank_account_id: Optional[int] = None
    discount_foreign: float = 0.0
    tax_foreign: float = 0.0
    vat_mode: Optional[str] = None
    vat_treatment: Optional[str] = None
    vat_rate: Optional[float] = None
    notes: str = ""
    is_pos: bool = False
    payments: Optional[List[MixedTenderPayload]] = Field(default=None,max_length=20)
    cash_received: Optional[str] = Field(default=None,max_length=40)
    lot_confirmation: Optional[str] = Field(default=None,pattern=r'^[0-9a-f]{64}$')
    lines: List[SalesLinePayload]


class PosLotPlanBody(FinancialInput):
    store_id: int = Field(gt=0)
    lines: List[SalesLinePayload] = Field(min_length=1,max_length=100)

class SalesCancelPayload(FinancialInput):
    cancel_date: str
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
    return HTTPException(status_code=500, detail="حدث خطأ غير متوقع في وحدة المبيعات والعملاء.")


def build_sales_router(
    sales_svc: SalesService,
    get_current_session: Callable,
) -> APIRouter:
    router = APIRouter(prefix="/api/sales", tags=["sales"], route_class=DecimalJSONRoute)

    # ---------- CUSTOMERS ----------
    @router.get("/customers")
    def api_list_customers(
        search: str = Query(default=""),
        include_inactive: bool = Query(default=False),
        group_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "Customers", "view")
        return {"items": sales_svc.list_customers(search=search, include_inactive=include_inactive, group_id=group_id)}

    @router.post("/customers")
    def api_create_customer(body: CustomerPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Customers", "add")
        try:
            return {"ok": True, "item": sales_svc.create_customer(body.dict(), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.put("/customers/{customer_id}")
    def api_update_customer(customer_id: int, body: CustomerUpdatePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Customers", "edit")
        try:
            return {"ok": True, "item": sales_svc.update_customer(customer_id, body.dict(exclude_unset=True), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    # ---------- HYBRID MULTI-UNIT PRICING ----------
    @router.get("/prices")
    def api_list_prices(item_id: Optional[int] = Query(default=None), session=Depends(get_current_session)):
        enforce_permission(session.permissions, "SalesInvoices", "view")
        return {"items": sales_svc.list_item_prices(item_id=item_id)}

    @router.post("/prices")
    def api_upsert_price(body: ItemPricePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "SalesInvoices", "edit")
        try:
            return {"ok": True, "item": sales_svc.upsert_item_price(body.item_id, body.unit_id, body.sale_price_base, body.min_price_base, session.user_id, pricing_currency_id=body.pricing_currency_id, pricing_unit_price=body.pricing_unit_price)}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/pos-search")
    def search_pos_items(search: str = Query(default="",max_length=100), contains: bool = False,
                         limit:int=Query(default=40,ge=1,le=40),session=Depends(get_current_session)):
        enforce_permission(session.permissions,"QuickPOS","view")
        enforce_permission(session.permissions,"Items","view")
        from .pos_search import search as find
        try:
            return {"items":find(sales_svc.store,search,limit,contains=contains),"limit":limit,
                    "mode":"CONTAINS" if contains else "PREFIX"}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/pos-item/{code}")
    def lookup_pos_item(code: str, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "SalesInvoices", "view")
        try:
            return {"item": lookup_unit_barcode(sales_svc.store,code) or sales_svc.ops.get_item_by_code(code)}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/invoice-rate")
    def api_invoice_rate(currency_id: int, on_date: str, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "SalesInvoices", "view")
        try:
            return {"currency_id": currency_id, "on_date": on_date,
                    "exchange_rate": sales_svc.invoice_exchange_rate(currency_id, on_date)}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/prices/resolve")
    def api_resolve_price(item_id: int = Query(...), unit_id: int = Query(...),
                          currency_id: Optional[int] = None, on_date: Optional[str] = None,
                          session=Depends(get_current_session)):
        enforce_permission(session.permissions, "SalesInvoices", "view")
        try:
            if currency_id is not None or on_date is not None:
                if currency_id is None or not on_date:
                    raise ValueError("يجب تحديد عملة المستند وتاريخه معاً.")
                return sales_svc.resolve_document_price(item_id, unit_id, currency_id, on_date)
            return sales_svc.resolve_item_price(item_id, unit_id)
        except Exception as exc:
            raise _map_err(exc)

    # ---------- SALES INVOICES & POS ----------
    @router.get("/invoices")
    def api_list_sales_invoices(
        customer_id: Optional[int] = Query(default=None),
        status_filter: str = Query(default=""),
        search: str = Query(default=""),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=25, ge=1, le=200),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "SalesInvoices", "view")
        return sales_svc.list_sales_invoices(customer_id, status_filter, search, page, page_size,
            allowed_branches=getattr(session,"scoped_branch_ids",None),allowed_stores=getattr(session,"scoped_store_ids",None))

    @router.get("/invoices/request-status/{request_id}")
    def api_sales_request_status(request_id: str, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "SalesInvoices", "add")
        try:
            result = committed_request(sales_svc.store, "create_sales_invoice", session.user_id, request_id)
            return {"state": "COMMITTED", "invoice": result} if result is not None else {"state": "UNKNOWN"}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/invoices/{invoice_id}")
    def api_get_sales_invoice(invoice_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "SalesInvoices", "view")
        try:
            return sales_svc.get_sales_invoice(invoice_id,allowed_branches=getattr(session,"scoped_branch_ids",None),allowed_stores=getattr(session,"scoped_store_ids",None))
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/pos/lot-plan")
    def plan_pos_lots(body:PosLotPlanBody,session=Depends(get_current_session)):
        enforce_permission(session.permissions,"QuickPOS","add")
        enforce_permission(session.permissions,"SalesInvoices","add")
        try:return pos_plan(sales_svc,body.store_id,[r.model_dump() for r in body.lines])
        except Exception as exc:raise _map_err(exc)

    @router.post("/invoices")
    def api_create_sales_invoice(body: SalesInvoicePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "SalesInvoices", "add")
        if body.is_pos and pos_workspace_enabled():
            raise HTTPException(status_code=409,detail="استخدم مسار البيع المرتبط بالوردية المفتوحة.")
        if not sales_svc.is_demo and not body.request_id:
            raise HTTPException(status_code=400, detail="معرف طلب الترحيل مطلوب. حدّث التطبيق.")
        try:
            return {"ok": True, "invoice": sales_svc.create_sales_invoice(body.model_dump(exclude=({"payments","cash_received"} if body.payments is None and body.cash_received is None else set()) | ({"lot_confirmation"} if body.lot_confirmation is None else set())), session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/invoices/{invoice_id}/cancel")
    def api_cancel_sales_invoice(invoice_id: int, body: SalesCancelPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "SalesInvoices", "delete")
        try:
            return {"ok": True, "invoice": sales_svc.cancel_sales_invoice(invoice_id, body.cancel_date, body.reason, session.user_id)}
        except Exception as exc:
            raise _map_err(exc)

    register_workspace(router,sales_svc,get_current_session,SalesInvoicePayload,_map_err)
    return router
