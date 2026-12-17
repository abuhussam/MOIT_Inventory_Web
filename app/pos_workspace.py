"""Opt-in pilot HTTP orchestration for CASH POS shifts and durable drafts.

Default OFF; never enable on production before G1/G2 acceptance. Mixed tender
calculation exists separately and is deliberately not mapped to legacy CASH.
"""
import datetime as dt
import os
from fastapi import Depends, HTTPException
from .decimal_route import FinancialInput
from pydantic import Field
from .permissions import enforce_permission, has_permission
from .posting_transaction import transaction
from .pos_shifts import open_shift, current_shift, require_open, require_owned, close_shift, preview_close, list_shifts, shift_report
from .pos_drafts import (suspend,claim,release,discard,recover_claim,post_claimed,
                         list_shift_drafts,assert_draft_scope,edit_claimed,draft_status)
from .pos_draft_snapshot import live_snapshot
from .pos_mixed_store import sale_scope, prepare as prepare_mixed


def enabled():
    return os.environ.get("MOIT_POS_WORKSPACE_PILOT","0")=="1"


class OpenShiftBody(FinancialInput):
    shift_id: str = Field(max_length=36)
    branch_id: int
    store_id: int
    cash_box_id: int
    opening_count: str = Field(max_length=40)
    device_label: str = Field(max_length=80)


class CloseShiftBody(FinancialInput):
    request_id: str = Field(max_length=36)
    counted: str = Field(max_length=40)
    reason: str = Field(default="",max_length=400)


class ClaimBody(FinancialInput):
    claim_id: str = Field(max_length=36)
    revision: int = Field(ge=1)
    accepted_digest: str | None = Field(default=None,max_length=64)


class ClaimKey(FinancialInput):
    claim_id: str = Field(max_length=36)
    lot_confirmation: str | None = Field(default=None,pattern=r"^[0-9a-f]{64}$")


class DraftStatusBody(FinancialInput):
    claim_id: str | None = Field(default=None,max_length=36)


class DraftEditLine(FinancialInput):
    item_id:int = Field(gt=0)
    unit_id:int = Field(gt=0)
    quantity:str = Field(max_length=32)
    unit_price_foreign:str = Field(max_length=32)


class DraftEditBody(FinancialInput):
    claim_id:str = Field(max_length=36)
    next_claim_id:str = Field(max_length=36)
    revision:int = Field(ge=1)
    lines:list[DraftEditLine] = Field(min_length=1,max_length=100)


class DiscardBody(FinancialInput):
    revision: int = Field(ge=1)
    reason: str = Field(min_length=1,max_length=400)
    claim_id: str | None = Field(default=None,max_length=36)


def register_workspace(router,sales,get_session,InvoicePayload,map_error):
    store=sales.store
    def auth(session):
        if not enabled():
            raise HTTPException(status_code=404,detail="مسار الكاشير التجريبي غير مفعّل.")
        enforce_permission(session.permissions,"QuickPOS","add")
        enforce_permission(session.permissions,"SalesInvoices","add")
        if sales.policies is not None:
            try:
                sales.policies.assert_module_enabled("mod_pos")
            except Exception as exc:
                raise map_error(exc)
    def snapshot(payload):
        return live_snapshot(sales,payload)
    def draft_snapshot(shift, sid):
        def inspect(payload):
            result=snapshot(payload)
            if payload.get("payment_type")=="MIXED":
                if os.environ.get("MOIT_POS_MIXED_PILOT","0")!="1":
                    raise ValueError("الدفع المختلط غير مفعّل لهذا المختبر.")
                if payload["invoice_date"]!=dt.date.today().isoformat():
                    raise ValueError("تاريخ المسودة المختلطة سابق؛ ألغها وأعد إعدادها بعد المراجعة.")
                customer=next((c for c in sales.list_customers(include_inactive=False,_exact_financial=True)
                               if c["customer_id"]==payload["customer_id"]),None)
                if customer is None:
                    raise ValueError("العميل غير نشط.")
                with sale_scope(sid,shift):
                    tenders=prepare_mixed(sales,payload,customer,shift["branch_id"],shift["store_id"],
                                          shift["currency_id"],result["exchange_rate"],result["net_foreign"])
                # Record the exact resolved accounts as review evidence, not payment
                # confirmation. A changed account or tax requires renewed review.
                result["mixed_tenders"]={
                    "allocations":[{**r,"amount_foreign":str(r["amount_foreign"]),
                                    "amount_base":str(r["amount_base"])} for r in tenders["allocations"]],
                    "cash_received":str(tenders["cash_received"]),"change":str(tenders["change"]),
                    "bank_authorization":"NOT_VERIFIED"}
            return result
        return inspect
    def base_currency():
        return next(c["currency_id"] for c in sales.acct.list_currencies() if c["is_base"])
    def scoped_payload(body,shift):
        if shift["currency_id"]!=base_currency():
            raise ValueError("المسار التجريبي يدعم العملة الأساسية فقط.")
        data=body.model_dump(exclude=({"payments","cash_received"} if body.payments is None and body.cash_received is None else set()) | ({"lot_confirmation"} if body.lot_confirmation is None else set()))
        if data["payment_type"]=="MIXED" and os.environ.get("MOIT_POS_MIXED_PILOT","0")!="1":
            raise ValueError("الدفع المختلط غير مفعّل لهذا المختبر.")
        if data["payment_type"] not in ("CASH","MIXED"):
            raise ValueError("المسار التجريبي يدعم النقد والدفع المختلط.")
        for key in ("branch_id","store_id","cash_box_id","currency_id"):
            value=data.get(key)
            if value is not None and int(value)!=int(shift[key]):
                raise ValueError("بيانات الفاتورة لا تطابق الوردية.")
            data[key]=int(shift[key])
        if data["payment_type"]=="MIXED":
            data["cash_box_id"]=None
            data["bank_account_id"]=None
        if not data.get("request_id"):
            raise ValueError("معرف الطلب مطلوب.")
        data["is_pos"]=True
        data["invoice_date"]=dt.date.today().isoformat()
        data["due_date"]=data["invoice_date"]
        return data
    def scoped_draft(unit,sid,did,owner):
        shift=require_open(store,unit,sid,owner)
        assert_draft_scope(store,unit,did,owner,shift["branch_id"],sid)
        return shift

    @router.get("/pos/workspace")
    def workspace(session=Depends(get_session)):
        if not enabled():
            return {"enabled":False}
        auth(session)
        try:
            branches=[b for b in sales.acct.list_branches() if b["is_active"]]
            stores=[s for s in sales.master.list_stores(include_inactive=False) if s.get("is_leaf")]
            boxes=[b for b in sales.treasury.list_cash_boxes(include_inactive=False) if b["currency_id"]==base_currency()]
            scopes=[{"branch_id":b["branch_id"],"branch_name":b["branch_name"],
                     "store_id":s["store_id"],"store_name":s["store_name"],"cash_box_id":box["cash_box_id"],
                     "box_name":box["box_name"],"currency_id":box["currency_id"],"currency_code":box.get("currency_code","")}
                    for b in branches for s in stores if s["store_id"] in b["store_ids"]
                    for box in boxes if box["branch_id"]==b["branch_id"]]
            shift=current_shift(store,session.user_id)
            drafts=list_shift_drafts(store,shift["shift_id"],session.user_id,shift["branch_id"]) if shift else []
            mixed_enabled=os.environ.get("MOIT_POS_MIXED_PILOT","0")=="1"
            banks=[{"bank_account_id":b["bank_account_id"],"bank_name":b["bank_name"]} for b in sales.treasury.list_bank_accounts(include_inactive=False) if shift and b["branch_id"]==shift["branch_id"] and b["currency_id"]==shift["currency_id"]] if mixed_enabled else []
            return {"enabled":True,"pilot":True,"payment_methods":["CASH","MIXED"] if mixed_enabled else ["CASH"],"scopes":scopes,"banks":banks,
                    "shift":shift,"drafts":drafts,
                    "can_edit_draft":has_permission(session.permissions,"QuickPOS","edit") and has_permission(session.permissions,"SalesInvoices","edit"),
                    "can_recover":has_permission(session.permissions,"QuickPOS","edit")}
        except Exception as exc:
            raise map_error(exc)

    @router.get("/pos/shifts")
    def history(session=Depends(get_session)):
        auth(session)
        return {"items":list_shifts(store,session.user_id)}

    @router.get("/pos/shifts/{sid}/report")
    def report(sid:str,session=Depends(get_session)):
        auth(session)
        try:
            return shift_report(store,sid,session.user_id)
        except Exception as exc:
            raise map_error(exc)

    @router.post("/pos/shifts")
    def start(body:OpenShiftBody,session=Depends(get_session)):
        auth(session)
        try:
            with transaction(store) as unit:
                opened=open_shift(store,body.shift_id,session.user_id,body.branch_id,body.store_id,
                      body.cash_box_id,body.opening_count,dt.date.today().isoformat(),body.device_label)
                if opened["currency_id"]!=base_currency():
                    raise ValueError("المسار التجريبي يدعم العملة الأساسية فقط.")
                return {"shift":opened}
        except Exception as exc:
            raise map_error(exc)

    @router.get("/pos/shifts/{sid}/close-preview")
    def preview(sid:str,session=Depends(get_session)):
        auth(session)
        try:
            return preview_close(store,sid,session.user_id)
        except Exception as exc:
            raise map_error(exc)

    @router.post("/pos/shifts/{sid}/close")
    def close(sid:str,body:CloseShiftBody,session=Depends(get_session)):
        auth(session)
        try:
            return {"shift":close_shift(store,sid,session.user_id,body.request_id,body.counted,body.reason,
                    can_close_difference=has_permission(session.permissions,"QuickPOS","edit"))}
        except Exception as exc:
            raise map_error(exc)

    @router.post("/pos/shifts/{sid}/quote")
    def quote(sid:str,body:InvoicePayload,session=Depends(get_session)):
        auth(session)
        try:
            with transaction(store) as unit:
                shift=require_open(store,unit,sid,session.user_id)
                data=scoped_payload(body,shift)
                if len(data["lines"])>100:
                    raise ValueError("الحد الأقصى 100 سطر في المعاينة.")
                result=snapshot(data)
                return {"quote":result,"posting":False,"bank_authorization":"NOT_VERIFIED"}
        except Exception as exc:
            raise map_error(exc)

    @router.post("/pos/shifts/{sid}/sales")
    def post_sale(sid:str,body:InvoicePayload,session=Depends(get_session)):
        auth(session)
        try:
            with transaction(store) as unit:
                shift=require_open(store,unit,sid,session.user_id)
                data=scoped_payload(body,shift)
                data["_pos_shift_id"]=sid.lower()
                with sale_scope(sid,shift):
                    return {"ok":True,"invoice":sales.create_sales_invoice(data,session.user_id)}
        except Exception as exc:
            raise map_error(exc)

    @router.post("/pos/shifts/{sid}/drafts")
    def hold(sid:str,body:InvoicePayload,session=Depends(get_session)):
        auth(session)
        try:
            with transaction(store) as unit:
                shift=require_open(store,unit,sid,session.user_id)
                data=scoped_payload(body,shift)
                return {"draft":suspend(store,data["request_id"],session.user_id,shift["branch_id"],
                                       data,draft_snapshot(shift,sid),shift_id=sid)}
        except Exception as exc:
            raise map_error(exc)

    @router.post("/pos/shifts/{sid}/drafts/{did}/claim")
    def resume(sid:str,did:str,body:ClaimBody,session=Depends(get_session)):
        auth(session)
        try:
            with transaction(store) as unit:
                shift=scoped_draft(unit,sid,did,session.user_id)
                return {"draft":claim(store,did,session.user_id,shift["branch_id"],body.claim_id,
                                      body.revision,draft_snapshot(shift,sid),body.accepted_digest)}
        except Exception as exc:
            raise map_error(exc)

    @router.post("/pos/shifts/{sid}/drafts/{did}/status")
    def inspect_draft(sid:str,did:str,body:DraftStatusBody,session=Depends(get_session)):
        auth(session)
        try:
            with transaction(store) as unit:
                shift=require_owned(store,unit,sid,session.user_id)
                result=draft_status(store,did,session.user_id,shift["branch_id"],sid,body.claim_id)
                if shift["status"]!="OPEN":
                    result.pop("payload",None)
                    result.pop("claim_id",None)
                return {"draft":result,"shift_status":shift["status"]}
        except Exception as exc:
            raise map_error(exc)

    @router.post("/pos/shifts/{sid}/drafts/{did}/edit")
    def edit(sid:str,did:str,body:DraftEditBody,session=Depends(get_session)):
        auth(session)
        enforce_permission(session.permissions,"QuickPOS","edit")
        enforce_permission(session.permissions,"SalesInvoices","edit")
        try:
            import json
            from .amounts import exact_stock_input, invoice_unit_price
            with transaction(store) as unit:
                shift=scoped_draft(unit,sid,did,session.user_id)
                row=assert_draft_scope(store,unit,did,session.user_id,shift["branch_id"],sid)
                original=json.loads(row["payload"])
                if original["payment_type"]=="MIXED":
                    raise ValueError("تخصيصات المسودة المختلطة ثابتة؛ ألغ المسودة وأعد إعدادها إذا لزم تعديلها.")
                # Preserve line tax policy; only edit existing quantities/prices
                # (or remove lines). New lines require a new draft in this pilot.
                before={(x["item_id"],x["unit_id"]):x for x in original["lines"]}
                if len(before)!=len(original["lines"]):
                    raise ValueError("المسودة تتضمن سطوراً مكررة؛ أعد إنشاءها للمراجعة.")
                lines=[]
                seen=set()
                for x in body.lines:
                    key=(x.item_id,x.unit_id)
                    if key not in before or key in seen:
                        raise ValueError("لا يمكن إضافة أصناف جديدة أو مكررة في هذا المسار.")
                    seen.add(key)
                    qty=exact_stock_input(x.quantity,nonnegative=True)
                    price=invoice_unit_price(x.unit_price_foreign)
                    if qty<=0:
                        raise ValueError("الكمية يجب أن تكون موجبة.")
                    lines.append({**before[key],"quantity":qty,"unit_price_foreign":price})
                payload={**original,"lines":lines}
                if payload["invoice_date"]!=dt.date.today().isoformat():
                    raise ValueError("تاريخ المسودة سابق؛ يلزم المراجعة قبل إعادة إنشائها.")
                return {"draft":edit_claimed(store,did,session.user_id,shift["branch_id"],sid,
                        body.claim_id,body.next_claim_id,body.revision,payload,snapshot)}
        except Exception as exc:
            raise map_error(exc)

    @router.post("/pos/shifts/{sid}/drafts/{did}/release")
    def rehold(sid:str,did:str,body:ClaimKey,session=Depends(get_session)):
        auth(session)
        try:
            with transaction(store) as unit:
                shift=scoped_draft(unit,sid,did,session.user_id)
                return {"draft":release(store,did,session.user_id,shift["branch_id"],body.claim_id)}
        except Exception as exc:
            raise map_error(exc)

    @router.post("/pos/shifts/{sid}/drafts/{did}/discard")
    def cancel(sid:str,did:str,body:DiscardBody,session=Depends(get_session)):
        auth(session)
        try:
            with transaction(store) as unit:
                shift=scoped_draft(unit,sid,did,session.user_id)
                return {"draft":discard(store,did,session.user_id,shift["branch_id"],sid,
                                       body.revision,body.reason,body.claim_id)}
        except Exception as exc:
            raise map_error(exc)

    @router.post("/pos/shifts/{sid}/drafts/{did}/recover")
    def recover(sid:str,did:str,body:DiscardBody,session=Depends(get_session)):
        auth(session)
        enforce_permission(session.permissions,"QuickPOS","edit")
        try:
            with transaction(store) as unit:
                shift=scoped_draft(unit,sid,did,session.user_id)
                return {"draft":recover_claim(store,did,session.user_id,shift["branch_id"],sid,body.revision,body.reason)}
        except Exception as exc:
            raise map_error(exc)

    @router.post("/pos/shifts/{sid}/drafts/{did}/post")
    def complete(sid:str,did:str,body:ClaimKey,session=Depends(get_session)):
        auth(session)
        try:
            with transaction(store) as unit:
                shift=scoped_draft(unit,sid,did,session.user_id)
                def confirmed_post(payload,actor):
                    data=dict(payload)
                    if body.lot_confirmation is not None:data["lot_confirmation"]=body.lot_confirmation
                    return sales.create_sales_invoice(data,actor)
                with sale_scope(sid,shift):
                    posted=post_claimed(store,did,session.user_id,shift["branch_id"],body.claim_id,
                                        draft_snapshot(shift,sid),confirmed_post)
                return {"ok":True,"draft":posted,"invoice":sales.get_sales_invoice(posted["invoice_id"])}
        except Exception as exc:
            raise map_error(exc)
