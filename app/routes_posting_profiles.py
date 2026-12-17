"""FastAPI Router for ERP Phase 9 Advanced Groups & Hierarchical Posting Profiles (/api/groups/*)."""
from __future__ import annotations

from typing import Any, Callable, List, Optional

from .decimal_route import DecimalJSONRoute, FinancialInput
from fastapi import APIRouter, Depends, HTTPException, Query

from .permissions import enforce_permission
from .posting_profiles_store import PostingProfilesService


class SupplierGroupPayload(FinancialInput):
    group_code: str
    group_name: str
    parent_payable_account_id: Optional[int] = None
    default_currency_id: Optional[int] = None
    payment_terms_days: int = 30
    default_landed_cost_account_id: Optional[int] = None
    is_active: bool = True


class CustomerGroupPayload(FinancialInput):
    group_code: str
    group_name: str
    parent_receivable_account_id: Optional[int] = None
    default_credit_limit: float = 0.0
    default_discount_pct: float = 0.0
    price_tier_code: str = "STANDARD"
    is_active: bool = True


class StoreGroupPayload(FinancialInput):
    group_code: str
    group_name: str
    inventory_account_id: Optional[int] = None
    internal_issue_expense_account_id: Optional[int] = None
    variance_account_id: Optional[int] = None
    auto_post_internal_issue: bool = False
    is_active: bool = True


class StoreAssignPayload(FinancialInput):
    store_id: int
    group_id: int


class ItemAccountingGroupPayload(FinancialInput):
    group_code: str
    group_name: str
    inventory_account_id: Optional[int] = None
    sales_revenue_account_id: Optional[int] = None
    cogs_account_id: Optional[int] = None
    variance_account_id: Optional[int] = None
    is_active: bool = True


class CategoryAssignPayload(FinancialInput):
    category_id: int
    group_id: int


class AccountGroupPayload(FinancialInput):
    group_code: str
    group_name: str
    group_type: str = "REPORTING"
    description: str = ""
    is_active: bool = True


class AccountGroupAssignPayload(FinancialInput):
    account_group_id: int
    account_ids: List[int] = []


class RecurringLinePayload(FinancialInput):
    account_id: int
    cost_center_id: Optional[int] = None
    debit_amount: float = 0.0
    credit_amount: float = 0.0
    line_notes: str = ""


class RecurringTemplatePayload(FinancialInput):
    template_code: str
    template_name: str
    description: str = ""
    frequency: str = "MONTHLY"
    default_branch_id: Optional[int] = None
    lines: List[RecurringLinePayload]


class ExecuteRecurringPayload(FinancialInput):
    journal_date: str
    description: Optional[str] = None
    branch_id: Optional[int] = None
    status: str = "POSTED"


def build_posting_profiles_router(
    svc: PostingProfilesService,
    get_current_session: Callable,
    gl_svc: Any = None,
) -> APIRouter:
    router = APIRouter(route_class=DecimalJSONRoute, prefix="/api/groups", tags=["Advanced Groups & Posting Profiles"])

    # 1. Supplier Groups
    @router.get("/suppliers")
    def list_supplier_groups(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Suppliers", "view")
        return svc.list_supplier_groups()

    @router.post("/suppliers")
    def create_supplier_group(payload: SupplierGroupPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Suppliers", "add")
        try:
            return svc.create_supplier_group(payload.dict())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.put("/suppliers/{group_id}")
    def update_supplier_group(group_id: int, payload: SupplierGroupPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Suppliers", "edit")
        try:
            return svc.update_supplier_group(group_id, payload.dict(), actor_id=session.user_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # 2. Customer Groups
    @router.get("/customers")
    def list_customer_groups(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Customers", "view")
        return svc.list_customer_groups()

    @router.post("/customers")
    def create_customer_group(payload: CustomerGroupPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Customers", "add")
        try:
            return svc.create_customer_group(payload.dict())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.put("/customers/{group_id}")
    def update_customer_group(group_id: int, payload: CustomerGroupPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Customers", "edit")
        try:
            return svc.update_customer_group(group_id, payload.dict(), actor_id=session.user_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # 3. Store Groups
    @router.get("/stores")
    def list_store_groups(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Stores", "view")
        return svc.list_store_groups()

    @router.post("/stores")
    def create_store_group(payload: StoreGroupPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Stores", "add")
        try:
            return svc.create_store_group(payload.dict())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.put("/stores/{group_id}")
    def update_store_group(group_id: int, payload: StoreGroupPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Stores", "edit")
        try:
            return svc.update_store_group(group_id, payload.dict(), actor_id=session.user_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.post("/stores/assign")
    def assign_store_group(payload: StoreAssignPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Stores", "edit")
        try:
            return svc.assign_store_group(payload.store_id, payload.group_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # 4. Item Accounting Groups
    @router.get("/item-accounting")
    def list_item_accounting_groups(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Categories", "view")
        return svc.list_item_accounting_groups()

    @router.post("/item-accounting")
    def create_item_accounting_group(payload: ItemAccountingGroupPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Categories", "add")
        try:
            return svc.create_item_accounting_group(payload.dict())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.put("/item-accounting/{group_id}")
    def update_item_accounting_group(group_id: int, payload: ItemAccountingGroupPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Categories", "edit")
        try:
            return svc.update_item_accounting_group(group_id, payload.dict(), actor_id=session.user_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.post("/item-accounting/assign")
    def assign_category_accounting_group(payload: CategoryAssignPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Categories", "edit")
        try:
            return svc.assign_category_accounting_group(payload.category_id, payload.group_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # 5. Account Groups & Recurring Journal Templates
    @router.get("/accounts")
    def list_account_groups(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ChartOfAccounts", "view")
        return svc.list_account_groups()

    @router.post("/accounts")
    def create_account_group(payload: AccountGroupPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ChartOfAccounts", "add")
        try:
            return svc.create_account_group(payload.dict())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.put("/accounts/{account_group_id}")
    def update_account_group(account_group_id: int, payload: AccountGroupPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ChartOfAccounts", "edit")
        try:
            return svc.update_account_group(account_group_id, payload.dict(), actor_id=session.user_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.post("/accounts/assign")
    def assign_account_group(payload: AccountGroupAssignPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ChartOfAccounts", "edit")
        try:
            return svc.assign_account_group(payload.account_group_id, payload.account_ids)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.get("/recurring-templates")
    def list_recurring_templates(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "GeneralJournal", "view")
        return svc.list_recurring_templates()

    @router.post("/recurring-templates")
    def create_recurring_template(payload: RecurringTemplatePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "GeneralJournal", "add")
        try:
            return svc.create_recurring_template(payload.dict())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.post("/recurring-templates/{template_id}/execute")
    def execute_recurring_template(
        template_id: int,
        payload: ExecuteRecurringPayload,
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "GeneralJournal", "add")
        if gl_svc is None:
            raise HTTPException(status_code=503, detail="محرك الأستاذ العام غير متصل لتنفيذ القالب.")
        tmpls = svc.list_recurring_templates().get("items", [])
        tmpl = next((t for t in tmpls if int(t["template_id"]) == int(template_id)), None)
        if not tmpl:
            raise HTTPException(status_code=404, detail="قالب القيد المتكرر غير موجود.")
        accts = {int(a["account_id"]): a for a in gl_svc.acct.list_accounts(include_inactive=True)}
        ccs = [c for c in gl_svc.acct.list_cost_centers() if c.get("is_active", True)]
        default_cc = int(ccs[0]["cost_center_id"]) if ccs else None
        j_lines = []
        for ln in tmpl.get("lines") or []:
            aid = int(ln["account_id"])
            cc_id = ln.get("cost_center_id")
            if cc_id is None and accts.get(aid, {}).get("require_cost_center"):
                cc_id = default_cc
            j_lines.append({
                "account_id": aid,
                "cost_center_id": cc_id,
                "debit_foreign": float(ln.get("debit_amount") or 0.0),
                "credit_foreign": float(ln.get("credit_amount") or 0.0),
                "line_notes": str(ln.get("line_notes") or tmpl.get("template_name") or "").strip(),
            })
        desc = (payload.description or "").strip() or f"قيد متكرر من القالب ({tmpl['template_code']}) — {tmpl['template_name']}"
        try:
            jv = gl_svc.create_journal(
                journal_date=payload.journal_date,
                description=desc,
                lines=j_lines,
                actor_id=session.user_id,
                branch_id=payload.branch_id or tmpl.get("default_branch_id"),
                source_module="RECURRING_TEMPLATE",
                source_ref_id=int(template_id),
                status_val=payload.status,
            )
            return {"ok": True, "journal": jv}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # 6. Live Hierarchical Resolution Diagnostic Endpoint
    @router.get("/resolve-preview")
    def resolve_preview(
        category_id: Optional[int] = Query(default=None),
        store_id: Optional[int] = Query(default=None),
        supplier_group_id: Optional[int] = Query(default=None),
        customer_group_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ChartOfAccounts", "view")
        return {
            "supplier_control": svc.resolve_supplier_control_account(supplier_group_id=supplier_group_id),
            "customer_control": svc.resolve_customer_control_account(customer_group_id=customer_group_id),
            "inventory_and_cogs": svc.resolve_inventory_and_cogs_accounts(category_id=category_id, store_id=store_id),
        }

    return router
