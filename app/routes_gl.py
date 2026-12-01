"""FastAPI Router for ERP Phase 2 General Ledger (/api/gl/*)."""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel

from .gl_store import GeneralLedgerService
from .permissions import enforce_permission
from .security import build_content_disposition


class JournalLinePayload(BaseModel):
    account_id: int
    cost_center_id: Optional[int] = None
    currency_id: Optional[int] = None
    exchange_rate: Optional[float] = None
    debit_foreign: float = 0.0
    credit_foreign: float = 0.0
    line_notes: str = ""


class JournalCreatePayload(BaseModel):
    journal_date: str
    description: str
    branch_id: Optional[int] = None
    source_module: str = "MANUAL"
    status: str = "POSTED"
    allow_soft_close: bool = False
    lines: List[JournalLinePayload]


class JournalReversePayload(BaseModel):
    reverse_date: str
    reason: str


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc).strip("'\""))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="حدث خطأ غير متوقع في وحدة اليومية العامة.")


def build_gl_router(
    gl_svc: GeneralLedgerService,
    get_current_session: Callable,
    approvals_svc=None,
) -> APIRouter:
    router = APIRouter(prefix="/api/gl", tags=["general-ledger"])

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
            return gl_svc.get_journal_detail(journal_id)
        except Exception as exc:
            raise _map_err(exc)

    @router.post("/journals")
    def api_create_journal(body: JournalCreatePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "GeneralJournal", "add")
        if body.allow_soft_close:
            enforce_permission(session.permissions, "FiscalPeriods", "edit")
        try:
            eff_status = body.status
            needs_approval = False
            tot_dr_base = sum(float(ln.debit_foreign or 0) * float(ln.exchange_rate or 1) for ln in body.lines)
            if (
                approvals_svc is not None
                and str(body.status or "").upper() == "POSTED"
                and str(body.source_module or "MANUAL").upper() == "MANUAL"
                and approvals_svc.requires_approval(tot_dr_base)
            ):
                eff_status = "DRAFT"
                needs_approval = True
            res = gl_svc.create_journal(
                journal_date=body.journal_date,
                description=body.description,
                lines=[ln.dict() for ln in body.lines],
                actor_id=session.user_id,
                branch_id=body.branch_id,
                source_module=body.source_module,
                status_val=eff_status,
                allow_soft_close=body.allow_soft_close,
            )
            if needs_approval:
                req = approvals_svc.submit_request(
                    module_code="GENERAL_LEDGER",
                    entity_type="GL_JOURNAL",
                    entity_id=int(res["journal_id"]),
                    document_no=str(res.get("journal_no") or ""),
                    amount_base=tot_dr_base,
                    summary_ar=f"قيد يومية يدوي بانتظار الاعتماد: {body.description}",
                    maker_user_id=session.user_id,
                )
                return {"ok": True, "pending_approval": True, "journal": res, "approval_request": req}
            return {"ok": True, "journal": res}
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
