"""Durable POS draft primitives; not exposed to web until policy/shift integration.

The caller must authorize owner/branch/shift, compute authoritative snapshots,
and use the existing financial posting transaction for final checkout.
"""
import hashlib
import json
from uuid import UUID

from .posting_transaction import transaction, finish_sql_cursor, PostingConflict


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
                         Revision,PayloadJson,SnapshotJson,InvoiceId
                   FROM dbo.PosDrafts WITH(UPDLOCK,HOLDLOCK)
                   WHERE DraftId=? AND OwnerId=? AND BranchId=?""",(draft_id,owner,branch))
    row=cur.fetchone()
    finish_sql_cursor(cur)
    if not row:
        return None
    keys=("owner_id","branch_id","store_id","status","claim_id","revision","payload","snapshot","invoice_id")
    out=dict(zip(keys,row))
    if out["claim_id"]:
        out["claim_id"]=str(out["claim_id"]).lower()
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
        cur.execute("""INSERT dbo.PosDrafts(DraftId,OwnerId,BranchId,StoreId,Status,ClaimId,Revision,PayloadJson,SnapshotJson,InvoiceId)
                        VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (draft_id,row["owner_id"],row["branch_id"],row["store_id"],row["status"],row["claim_id"],
                     row["revision"],row["payload"],row["snapshot"],row["invoice_id"]))
    else:
        cur.execute("""UPDATE dbo.PosDrafts SET Status=?,ClaimId=?,Revision=?,SnapshotJson=?,InvoiceId=?,UpdatedAt=SYSUTCDATETIME()
                        WHERE DraftId=? AND OwnerId=? AND BranchId=?""",
                    (row["status"],row["claim_id"],row["revision"],row["snapshot"],row["invoice_id"],
                     draft_id,row["owner_id"],row["branch_id"]))
        if cur.rowcount!=1:
            finish_sql_cursor(cur)
            raise PostingConflict("تغيرت حالة المسودة.")
    finish_sql_cursor(cur)


def _public(draft_id,row):
    return {"draft_id":draft_id,"status":row["status"],"revision":row["revision"],
            "invoice_id":row["invoice_id"]}


def suspend(store,draft_id,owner,branch,payload,snapshot_provider):
    draft_id,owner,branch=_uuid(draft_id),int(owner),int(branch)
    if owner<=0 or branch<=0 or int(payload.get("branch_id") or 0)!=branch:
        raise ValueError("هوية أو فرع المسودة غير صالح.")
    store_id=int(payload.get("store_id") or 0)
    lines=payload.get("lines")
    if store_id<=0 or not isinstance(lines,list) or not 1<=len(lines)<=100:
        raise ValueError("المسودة تتطلب مخزناً ومن 1 إلى 100 سطر.")
    raw=_json({**payload,"request_id":draft_id,"is_pos":True})
    with transaction(store) as unit:
        old=_read(unit,draft_id,owner,branch)
        if old:
            if old["payload"]!=raw:
                raise PostingConflict("معرف المسودة مرتبط ببيانات مختلفة.")
            return _public(draft_id,old)
        snapshot=_json(snapshot_provider(json.loads(raw)))
        row={"owner_id":owner,"branch_id":branch,"store_id":store_id,"status":"SUSPENDED",
             "claim_id":None,"revision":1,"payload":raw,"snapshot":snapshot,"invoice_id":None}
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
        payload=json.loads(row["payload"])
        if _json(snapshot_provider(payload))!=row["snapshot"]:
            raise PostingConflict("تغيرت بيانات السعر أو الضريبة أو المخزون؛ أعد المراجعة.")
        invoice=post_invoice(payload,owner)
        if not invoice or invoice.get("status")!="POSTED" or not invoice.get("invoice_id"):
            raise RuntimeError("لم يتأكد ترحيل الفاتورة.")
        row.update(status="POSTED",invoice_id=int(invoice["invoice_id"]),revision=row["revision"]+1)
        _save(unit,draft_id,row)
        store.write_audit_log("PosDrafts",None,"EDIT","ربط المسودة بفاتورة مرحلة",owner,conn=unit)
        return _public(draft_id,row)
