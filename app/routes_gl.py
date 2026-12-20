"""FastAPI Router for ERP Phase 2 General Ledger (/api/gl/*)."""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from .validators import document_caption
from .gl_store import GeneralLedgerService
from .posting_transaction import financial_operation, PostingConflict
from pydantic import Field
from .decimal_route import DecimalJSONRoute, FinancialInput
from .permissions import enforce_permission, has_permission
from .security import build_content_disposition


class JournalLinePayload(FinancialInput):
    account_id: int
    cost_center_id: Optional[int] = None
    currency_id: Optional[int] = None
    exchange_rate: Optional[Decimal] = None
    debit_foreign: Decimal = Decimal(0)
    credit_foreign: Decimal = Decimal(0)
    line_notes: str = ""


class JournalCreatePayload(FinancialInput):
    journal_date: str
    description: str
    branch_id: Optional[int] = None
    source_module: str = "MANUAL"
    status: str = "POSTED"
    allow_soft_close: bool = False
    lines: List[JournalLinePayload]
    request_id: Optional[str] = Field(None, max_length=36)


class JournalReversePayload(FinancialInput):
    reverse_date: str
    reason: str


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, PostingConflict):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc).strip("'\""))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="حدث خطأ غير متوقع في وحدة اليومية العامة.")


class ManualJournalPosting:
    def __init__(self, gl, approvals):
        self.gl = gl
        self.approvals = approvals
        self.store = gl.store

    @financial_operation
    def post_manual_journal(self, data, actor_id):
        body = JournalCreatePayload(**data)
        if str(body.source_module or "").strip().upper() != "MANUAL":
            raise ValueError("مصدر القيود الآلية يحدده النظام فقط.")
        # Use the same account, FX, precision and balancing rules as posting.
        lines = [ln.model_dump() for ln in body.lines]
        _, amount, _ = self.gl._prepare_and_validate_lines(body.journal_date, lines)
        needs_approval = (self.approvals is not None
                          and str(body.status).strip().upper() == "POSTED"
                          and self.approvals.requires_approval(amount))
        journal = self.gl.create_journal(
            journal_date=body.journal_date, description=body.description, lines=lines,
            actor_id=actor_id, branch_id=body.branch_id, source_module="MANUAL",
            status_val="DRAFT" if needs_approval else body.status,
            allow_soft_close=body.allow_soft_close,
        )
        result = {"ok": True, "journal": journal}
        if needs_approval:
            req = self.approvals.submit_request(
                module_code="GENERAL_LEDGER", entity_type="GL_JOURNAL",
                entity_id=int(journal["journal_id"]), document_no=str(journal.get("journal_no") or ""),
                amount_base=amount, summary_ar=document_caption("قيد يومية يدوي بانتظار الاعتماد: ", body.description),
                maker_user_id=actor_id,
            )
            result.update(pending_approval=True, approval_request=req)
        return result


def build_gl_router(
    gl_svc: GeneralLedgerService,
    get_current_session: Callable,
    approvals_svc=None,
) -> APIRouter:
    router = APIRouter(prefix="/api/gl", tags=["general-ledger"], route_class=DecimalJSONRoute)
    manual_posting = ManualJournalPosting(gl_svc, approvals_svc)

    @router.get("/journals")
    def api_list_journals(
        date_from: str = Query(default=""),
        date_to: str = Query(default=""),
        status_filter: str = Query(default=""),
        search: str = Query(default=""),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=25, ge=1, le=200),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "GeneralJournal", "view")
        try:
            return gl_svc.list_journals(date_from, date_to, status_filter, search, page, page_size)
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/journals/{journal_id}")
    def api_get_journal(journal_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "GeneralJournal", "view")
        try:
            # The same dialog also opens from the account ledger. Evaluate
            # the journal permission on this read, never the caller's screen.
            return {**gl_svc.get_journal_detail(journal_id),
                    "can_print": has_permission(session.permissions, "GeneralJournal", "print")}
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/journals")
    def api_create_journal(body: JournalCreatePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "GeneralJournal", "add")
        if body.allow_soft_close:
            enforce_permission(session.permissions, "FiscalPeriods", "edit")
        if str(body.source_module or "").strip().upper() != "MANUAL":
            raise HTTPException(status_code=400, detail="مصدر القيود الآلية يحدده النظام فقط.")
        if not gl_svc.is_demo and not body.request_id:
            raise HTTPException(status_code=400, detail="معرف طلب الترحيل مطلوب. حدّث التطبيق.")
        try:
            return manual_posting.post_manual_journal(body.model_dump(), session.user_id)
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/journals/{journal_id}/reverse")
    def api_reverse_journal(journal_id: int, body: JournalReversePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "GeneralJournal", "delete")
        try:
            rev = gl_svc.reverse_journal(journal_id, body.reverse_date, body.reason, session.user_id)
            return {"ok": True, "reversal": rev}
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/ledger")
    def api_account_ledger(
        account_id: int = Query(...),
        date_from: str = Query(...),
        date_to: str = Query(...),
        branch_id: Optional[int] = Query(default=None),
        cost_center_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "AccountLedger", "view")
        try:
            return gl_svc.get_account_ledger(account_id, date_from, date_to, branch_id, cost_center_id)
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/ledger/export-excel")
    def api_export_ledger_excel(
        account_id: int = Query(...),
        date_from: str = Query(...),
        date_to: str = Query(...),
        branch_id: Optional[int] = Query(default=None),
        cost_center_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "AccountLedger", "print")
        try:
            data = gl_svc.get_account_ledger(account_id, date_from, date_to, branch_id, cost_center_id)
            xlsx = gl_svc.export_ledger_excel(data)
            return Response(
                content=xlsx,
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={"Content-Disposition": build_content_disposition("attachment", f"Ledger_{data['account']['account_code']}.xlsx")},
            )
        except Exception as exc:
            raise _map_err(exc)

    @router.get("/settings")
    def api_gl_settings(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "GeneralJournal", "view")
        return {"settings": gl_svc.get_settings()}

    return router
