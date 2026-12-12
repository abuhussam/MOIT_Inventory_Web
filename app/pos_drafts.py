"""Durable POS draft primitives; not exposed to web until policy/shift integration.

The caller must authorize owner/branch/shift, compute authoritative snapshots,
and use the existing financial posting transaction for final checkout.
"""
import hashlib
import json
from uuid import UUID
from contextvars import ContextVar
from .posting_transaction import committed_request

from .posting_transaction import transaction, finish_sql_cursor, PostingConflict


_posting_draft = ContextVar('posting_draft',default=None)


def _uuid(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("معرف المسودة غير صالح.") from None


def _json(value):
    raw=json.dumps(value,sort_keys=True,ensure_ascii=False,default=str,allow_nan=False,separators=(",",":"))
    if len(raw.encode("utf-8"))>128*1024:
        raise ValueError("حجم المسودة يتجاوز الحد المسموح.")
    return raw


def _digest(raw):
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _read(unit, draft_id, owner, branch):
    if isinstance(unit,dict):
        row=unit.setdefault("pos_drafts",{}).get(draft_id)
        if row and row["owner_id"]==owner and row["branch_id"]==branch:
            return dict(row)
        return None
    cur=unit.cursor()
    cur.execute("""SELECT OwnerId,BranchId,StoreId,Status,CONVERT(VARCHAR(36),ClaimId),
                         Revision,PayloadJson,SnapshotJson,InvoiceId,CONVERT(VARCHAR(36),ShiftId)
                   FROM dbo.PosDrafts WITH(UPDLOCK,HOLDLOCK)
                   WHERE DraftId=? AND OwnerId=? AND BranchId=?""",(draft_id,owner,branch))
    row=cur.fetchone()
    finish_sql_cursor(cur)
    if not row:
        return None
    keys=("owner_id","branch_id","store_id","status","claim_id","revision","payload","snapshot","invoice_id","shift_id")
    out=dict(zip(keys,row))
    if out["claim_id"]:
        out["claim_id"]=str(out["claim_id"]).lower()
    if out["shift_id"]:
        out["shift_id"]=str(out["shift_id"]).lower()
    return out


def _save(unit,draft_id,row,insert=False):
    if isinstance(unit,dict):
        drafts=unit.setdefault("pos_drafts",{})
        if insert and draft_id in drafts:
            raise PostingConflict("معرف المسودة مستخدم مسبقاً.")
        drafts[draft_id]=dict(row)
        return
    cur=unit.cursor()
    if insert:
        cur.execute("""INSERT dbo.PosDrafts(DraftId,OwnerId,BranchId,StoreId,Status,ClaimId,Revision,PayloadJson,SnapshotJson,InvoiceId,ShiftId)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (draft_id,row["owner_id"],row["branch_id"],row["store_id"],row["status"],row["claim_id"],
                     row["revision"],row["payload"],row["snapshot"],row["invoice_id"],row.get("shift_id")))
    else:
        cur.execute("""UPDATE dbo.PosDrafts SET Status=?,ClaimId=?,Revision=?,PayloadJson=?,SnapshotJson=?,InvoiceId=?,UpdatedAt=SYSUTCDATETIME()
                        WHERE DraftId=? AND OwnerId=? AND BranchId=?""",
                    (row["status"],row["claim_id"],row["revision"],row["payload"],row["snapshot"],row["invoice_id"],
                     draft_id,row["owner_id"],row["branch_id"]))
        if cur.rowcount!=1:
            finish_sql_cursor(cur)
            raise PostingConflict("تغيرت حالة المسودة.")
    finish_sql_cursor(cur)


def _public(draft_id,row):
    return {"draft_id":draft_id,"status":row["status"],"revision":row["revision"],
            "invoice_id":row["invoice_id"],"shift_id":row.get("shift_id")}


def _require_bound_shift(store,unit,row,payload=None):
    if not row.get("shift_id"):
        return
    from .pos_shifts import require_open
    shift=require_open(store,unit,row["shift_id"],row["owner_id"])
    data=payload or json.loads(row["payload"])
    if (shift["branch_id"]!=row["branch_id"] or shift["store_id"]!=row["store_id"]
            or int(data.get("currency_id") or 0)!=shift["currency_id"]
            or (data.get("payment_type")=="CASH" and int(data.get("cash_box_id") or 0)!=shift["cash_box_id"])):
        raise PostingConflict("المسودة لا تطابق نطاق الوردية.")


def guard_invoice_request(store,request_id,actor_id):
    if not request_id:
        return
    sid=_uuid(request_id)
    with transaction(store) as unit:
        if isinstance(unit,dict):
            exists=sid in unit.get("pos_drafts",{})
        else:
            cur=unit.cursor()
            cur.execute("SELECT DraftId FROM dbo.PosDrafts WITH(UPDLOCK,HOLDLOCK) WHERE DraftId=?",(sid,))
            exists=cur.fetchone()
            finish_sql_cursor(cur)
        if exists and _posting_draft.get()!=(sid,int(actor_id)):
            raise PostingConflict("طلب مرتبط بمسودة؛ استخدم مسار استئنافها المعتمد.")


def suspend(store,draft_id,owner,branch,payload,snapshot_provider,*,shift_id=None):
    draft_id,owner,branch=_uuid(draft_id),int(owner),int(branch)
    if owner<=0 or branch<=0 or int(payload.get("branch_id") or 0)!=branch:
        raise ValueError("هوية أو فرع المسودة غير صالح.")
    store_id=int(payload.get("store_id") or 0)
    lines=payload.get("lines")
    if store_id<=0 or not isinstance(lines,list) or not 1<=len(lines)<=100:
        raise ValueError("المسودة تتطلب مخزناً ومن 1 إلى 100 سطر.")
    shift_id=_uuid(shift_id) if shift_id else None
    raw=_json({**payload,"request_id":draft_id,"is_pos":True})
    with transaction(store) as unit:
        old=_read(unit,draft_id,owner,branch)
        if old:
            if old["payload"]!=raw or old.get("shift_id")!=shift_id:
                raise PostingConflict("معرف المسودة مرتبط ببيانات مختلفة.")
            return _public(draft_id,old)
        if committed_request(store,"create_sales_invoice",owner,draft_id) is not None:
            raise PostingConflict("معرف المسودة مرتبط بطلب مرحل.")
        row={"owner_id":owner,"branch_id":branch,"store_id":store_id,"status":"SUSPENDED",
             "claim_id":None,"revision":1,"payload":raw,"snapshot":None,"invoice_id":None,"shift_id":shift_id}
        _require_bound_shift(store,unit,row)
        row["snapshot"]=_json(snapshot_provider(json.loads(raw)))
        _save(unit,draft_id,row,insert=True)
        store.write_audit_log("PosDrafts",None,"ADD","تعليق فاتورة دون ترحيل",owner,conn=unit)
        return _public(draft_id,row)


def claim(store,draft_id,owner,branch,claim_id,expected_revision,snapshot_provider,accepted_digest=None):
    draft_id,claim_id=_uuid(draft_id),_uuid(claim_id)
    owner,branch=int(owner),int(branch)
    with transaction(store) as unit:
        row=_read(unit,draft_id,owner,branch)
        if not row:
            raise KeyError("المسودة غير موجودة في هذا النطاق.")
        _require_bound_shift(store,unit,row)
        if row["status"]=="CLAIMED" and row["claim_id"]==claim_id:
            return {**_public(draft_id,row),"payload":json.loads(row["payload"])}
        if row["status"]!="SUSPENDED" or row["revision"]!=int(expected_revision):
            raise PostingConflict("المسودة مستأنفة أو تغير إصدارها.")
        payload=json.loads(row["payload"])
        latest=_json(snapshot_provider(payload))
        if latest!=row["snapshot"] and accepted_digest!=_digest(latest):
            return {**_public(draft_id,row),"status":"CHANGED","previous":json.loads(row["snapshot"]),
                    "current":json.loads(latest),"current_digest":_digest(latest)}
        row.update(status="CLAIMED",claim_id=claim_id,revision=row["revision"]+1,snapshot=latest)
        _save(unit,draft_id,row)
        store.write_audit_log("PosDrafts",None,"EDIT","استئناف حصري لمسودة",owner,conn=unit)
        return {**_public(draft_id,row),"payload":payload}


def release(store,draft_id,owner,branch,claim_id):
    draft_id,claim_id=_uuid(draft_id),_uuid(claim_id)
    owner,branch=int(owner),int(branch)
    with transaction(store) as unit:
        row=_read(unit,draft_id,owner,branch)
        if not row or row["status"]!="CLAIMED" or row["claim_id"]!=claim_id:
            raise PostingConflict("لا يمكن تحرير هذه المسودة.")
        _require_bound_shift(store,unit,row)
        row.update(status="SUSPENDED",claim_id=None,revision=row["revision"]+1)
        _save(unit,draft_id,row)
        store.write_audit_log("PosDrafts",None,"EDIT","إعادة تعليق المسودة",owner,conn=unit)
        return _public(draft_id,row)


def post_claimed(store,draft_id,owner,branch,claim_id,snapshot_provider,post_invoice):
    """post_invoice must be SalesService.create_sales_invoice for the same store."""
    draft_id,claim_id=_uuid(draft_id),_uuid(claim_id)
    owner,branch=int(owner),int(branch)
    with transaction(store) as unit:
        row=_read(unit,draft_id,owner,branch)
        if not row or row["claim_id"]!=claim_id:
            raise PostingConflict("لا يمكن ترحيل مسودة غير مستأنفة من هذه الجلسة.")
        if row["status"]=="POSTED":
            return _public(draft_id,row)
        if row["status"]!="CLAIMED":
            raise PostingConflict("حالة المسودة لا تسمح بالترحيل.")
        _require_bound_shift(store,unit,row)
        payload=json.loads(row["payload"])
        if _json(snapshot_provider(payload))!=row["snapshot"]:
            raise PostingConflict("تغيرت بيانات السعر أو الضريبة أو المخزون؛ أعد المراجعة.")
        marker=_posting_draft.set((draft_id,owner))
        try:
            invoice=post_invoice(payload,owner)
        finally:
            _posting_draft.reset(marker)
        if not invoice or invoice.get("status")!="POSTED" or not invoice.get("invoice_id"):
            raise RuntimeError("لم يتأكد ترحيل الفاتورة.")
        row.update(status="POSTED",invoice_id=int(invoice["invoice_id"]),revision=row["revision"]+1)
        _save(unit,draft_id,row)
        store.write_audit_log("PosDrafts",None,"EDIT","ربط المسودة بفاتورة مرحلة",owner,conn=unit)
        return _public(draft_id,row)

def list_shift_drafts(store,shift_id,owner,branch):
    sid,owner,branch=_uuid(shift_id),int(owner),int(branch)
    with transaction(store) as unit:
        from .pos_shifts import require_open
        shift=require_open(store,unit,sid,owner)
        if shift["branch_id"]!=branch:
            raise PostingConflict("نطاق الوردية غير متطابق.")
        if isinstance(unit,dict):
            rows=[(k,r) for k,r in unit.get("pos_drafts",{}).items()
                  if r.get("shift_id")==sid and r["owner_id"]==owner and r["status"] in ("SUSPENDED","CLAIMED")]
            return [_public(k,r) for k,r in rows[:200]]
        cur=unit.cursor()
        cur.execute("""SELECT TOP(200) CONVERT(VARCHAR(36),DraftId),Status,Revision
                   FROM dbo.PosDrafts WHERE ShiftId=? AND OwnerId=? AND BranchId=?
                   AND Status IN(N'SUSPENDED',N'CLAIMED') ORDER BY UpdatedAt DESC,DraftId""",(sid,owner,branch))
        rows=cur.fetchall()
        finish_sql_cursor(cur)
        return [{"draft_id":str(r[0]).lower(),"status":str(r[1]),"revision":int(r[2]),"shift_id":sid} for r in rows]


def assert_draft_scope(store,unit,draft_id,owner,branch,shift_id):
    row=_read(unit,_uuid(draft_id),int(owner),int(branch))
    if not row or row.get("shift_id")!=_uuid(shift_id):
        raise KeyError("المسودة غير موجودة في الوردية.")
    return row


def discard(store,draft_id,owner,branch,shift_id,expected_revision,reason,claim_id=None,*,recover=False):
    draft_id,owner,branch=_uuid(draft_id),int(owner),int(branch)
    reason=str(reason or "").strip()
    if not 1<=len(reason)<=400:
        raise ValueError("سبب الإلغاء مطلوب.")
    with transaction(store) as unit:
        row=assert_draft_scope(store,unit,draft_id,owner,branch,shift_id)
        _require_bound_shift(store,unit,row)
        if row["status"]=="DISCARDED":
            return _public(draft_id,row)
        if row["status"] not in ("SUSPENDED","CLAIMED") or row["revision"]!=int(expected_revision):
            raise PostingConflict("تغيرت حالة المسودة.")
        if row["status"]=="CLAIMED" and not recover and row["claim_id"]!=_uuid(claim_id):
            raise PostingConflict("المسودة مستأنفة من جلسة أخرى.")
        row.update(status="DISCARDED",claim_id=None,revision=row["revision"]+1)
        _save(unit,draft_id,row)
        store.write_audit_log("PosDrafts",None,"EDIT","إلغاء مسودة دون ترحيل: "+reason[:300],owner,conn=unit)
        return _public(draft_id,row)


def recover_claim(store,draft_id,owner,branch,shift_id,expected_revision,reason):
    """Authorized explicit recovery fences the old claim; never replays payment."""
    reason=str(reason or "").strip()
    if not 1<=len(reason)<=400:
        raise ValueError("سبب استرداد الحجز مطلوب.")
    draft_id,owner,branch=_uuid(draft_id),int(owner),int(branch)
    with transaction(store) as unit:
        row=assert_draft_scope(store,unit,draft_id,owner,branch,shift_id)
        _require_bound_shift(store,unit,row)
        if row["status"]!="CLAIMED" or row["revision"]!=int(expected_revision):
            raise PostingConflict("تغيرت حالة المسودة.")
        row.update(status="SUSPENDED",claim_id=None,revision=row["revision"]+1)
        _save(unit,draft_id,row)
        store.write_audit_log("PosDrafts",None,"EDIT","استرداد حجز المسودة وإبطال الرمز السابق: "+reason[:250],owner,conn=unit)
        return _public(draft_id,row)


def edit_claimed(store,draft_id,owner,branch,shift_id,old_claim,new_claim,revision,payload,snapshot_provider):
    """Compare-and-swap edit; rotate claim to fence the previous checkout.
    Exact retry returns the saved revision, never creates another draft.
    """
    did,old_claim,new_claim=map(_uuid,(draft_id,old_claim,new_claim))
    if old_claim==new_claim:
        raise ValueError("معرف الحجز الجديد يجب أن يكون مختلفاً.")
    if payload.get("payment_type")!="CASH" or not 1<=len(payload.get("lines") or [])<=100:
        raise ValueError("تعديل المسودة النقدية يتطلب من 1 إلى 100 سطر.")
    raw=_json({**payload,"request_id":did,"is_pos":True})
    with transaction(store) as unit:
        row=assert_draft_scope(store,unit,did,owner,branch,shift_id)
        _require_bound_shift(store,unit,row,payload)
        if row["status"]=="CLAIMED" and row["claim_id"]==new_claim and row["revision"]==int(revision)+1 and row["payload"]==raw:
            return {**_public(did,row),"payload":json.loads(raw),"claim_id":new_claim}
        if row["status"]!="CLAIMED" or row["claim_id"]!=old_claim or row["revision"]!=int(revision):
            raise PostingConflict("تغيرت نسخة المسودة أو انتهى الحجز.")
        original=json.loads(row["payload"])
        # No silent change of date or scope; editable fields are explicitly bounded.
        if any(original.get(k)!=payload.get(k) for k in set(original)|set(payload)
               if k not in {"lines","notes","request_id","is_pos"}):
            raise ValueError("تغيير نطاق أو بيانات رأس المسودة غير مسموح.")
        latest=snapshot_provider(json.loads(raw))
        if any(not x["sufficient"] for x in latest.get("stock",[])):
            raise ValueError("المخزون لا يكفي للكميات المعدلة.")
        row.update(payload=raw,snapshot=_json(latest),revision=row["revision"]+1,claim_id=new_claim)
        _save(unit,did,row)
        store.write_audit_log("PosDrafts",None,"EDIT","تعديل المسودة وإبطال الحجز السابق",owner,conn=unit)
        return {**_public(did,row),"payload":json.loads(raw),"claim_id":new_claim}


def draft_status(store,draft_id,owner,branch,shift_id,claim_id=None):
    with transaction(store) as unit:
        row=assert_draft_scope(store,unit,draft_id,owner,branch,shift_id)
        out=_public(_uuid(draft_id),row)
        if row["status"]=="CLAIMED" and claim_id and row["claim_id"]==_uuid(claim_id):
            out.update(payload=json.loads(row["payload"]),claim_id=row["claim_id"])
        return out
