"""Immutable observed batch counts and conservative FEFO preview.

No live lot balance, stock posting, WAC calculation, reservation or activation.
A stock/movement mismatch invalidates a preview even when net stock is unchanged.
"""
from datetime import date, timedelta
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from uuid import UUID
from .inventory_insight import _scope, quantity_input, exact
from .posting_transaction import transaction, finish_sql_cursor, PostingConflict

MAX_MOVEMENTS=100000

def normalized_lines(lines):
    seen=set()
    result=[]
    for line in lines:
        code=line.get("batch_code")
        if code is not None:
            code=code.strip()
            if not code or len(code)>100 or any(ord(x)<32 for x in code):
                raise ValueError("رمز التشغيل غير صالح؛ استخدم غير معين للمجهول.")
        expiry=line.get("expiry_date")
        if expiry is not None and code is None:
            raise ValueError("لا يمكن تعيين صلاحية لكمية غير معينة التشغيل.")
        key=code.casefold() if code is not None else None
        if key in seen:
            raise ValueError("التشغيل مكرر؛ اجمع كمياته في سطر واحد.")
        seen.add(key)
        qty=quantity_input(line["quantity"])
        if qty is None or qty<=0:
            raise ValueError("كمية التشغيل يجب أن تكون موجبة ودقيقة.")
        result.append((code,expiry,qty))
    return sorted(result,key=lambda r:(r[0] is None,(r[0] or "").casefold()))

def _movement_hash(cur,iid,sid):
    # Includes cancellations, edits and transfers, not only net quantity.
    # Fixed scope and cap: fail closed, never claim an incomplete digest.
    cur.execute("""SELECT TOP (?) T.TransId,L.LineId,T.TransType,T.FromStoreId,T.ToStoreId,
        T.TransDate,T.IsCancelled,T.CreatedAt,T.ModifiedAt,T.CancelledAt,L.UnitId,L.Quantity,L.ConversionFactor,L.BaseQuantity
        FROM dbo.TransactionLines L JOIN dbo.Transactions T ON T.TransId=L.TransId
        WHERE L.ItemId=? AND (T.FromStoreId=? OR T.ToStoreId=?)
        ORDER BY T.TransId,L.LineId""",(MAX_MOVEMENTS+1,iid,sid,sid))
    digest=sha256()
    count=0
    while True:
        rows=cur.fetchmany(1000)
        if not rows:break
        for row in rows:
            count+=1
            if count>MAX_MOVEMENTS:
                raise ValueError("تاريخ الصنف يتجاوز حد التحقق لهذا المسار التجريبي.")
            digest.update(json.dumps(list(row),default=str,ensure_ascii=False,separators=(",",":")).encode("utf-8"))
            digest.update(b"\n")
    return digest.hexdigest()

def _header(cur,count_id):
    cur.execute("""SELECT CountId,CONVERT(VARCHAR(36),RequestId),StoreId,ItemId,RecordedStock,
                 MovementHash,EvidenceRef,CountedBy,CountedAt FROM dbo.InventoryLotCounts WHERE CountId=?""",(count_id,))
    return cur.fetchone()

def _lines(cur,count_id):
    cur.execute("SELECT BatchCode,ExpiryDate,Quantity FROM dbo.InventoryLotCountLines WHERE CountId=? ORDER BY [LineNo]",(count_id,))
    return [tuple(r) for r in cur.fetchall()]

def record_count(store,request_id,item_code,store_id,evidence_ref,lines,actor):
    try:rid=str(UUID(request_id))
    except (ValueError,TypeError):raise ValueError("معرف الجرد غير صالح.") from None
    evidence_ref=evidence_ref.strip()
    if not evidence_ref:raise ValueError("مرجع مستند الجرد الفعلي مطلوب.")
    lines=normalized_lines(lines)
    with transaction(store) as unit:
        cur=unit.cursor()
        try:
            iid,_,_,_,_,balance=_scope(cur,item_code,store_id)
            cur.execute("SELECT CountId FROM dbo.InventoryLotCounts WITH(UPDLOCK,HOLDLOCK) WHERE RequestId=?",(rid,))
            old=cur.fetchone()
            if old:
                h=_header(cur,old[0])
                if (h[2],h[3],h[6],h[7])!=(store_id,iid,evidence_ref,actor) or _lines(cur,h[0])!=lines:
                    raise PostingConflict("معرف الجرد مرتبط ببيانات أخرى.")
                return {"count_id":int(h[0]),"posting":False}
            if balance is None or balance<0 or sum((x[2] for x in lines),Decimal(0))!=balance:
                raise ValueError("مجموع الجرد لا يطابق الرصيد المسجل، أو الرصيد غير موثق. لا توجد تسوية تلقائية.")
            movement_hash=_movement_hash(cur,iid,store_id)
            cur.execute("""INSERT dbo.InventoryLotCounts(RequestId,StoreId,ItemId,RecordedStock,MovementHash,EvidenceRef,CountedBy)
                         OUTPUT INSERTED.CountId VALUES(?,?,?,?,?,?,?)""",
                        (rid,store_id,iid,balance,movement_hash,evidence_ref,actor))
            cid=int(cur.fetchone()[0])
            for n,(code,expiry,qty) in enumerate(lines,1):
                cur.execute("INSERT dbo.InventoryLotCountLines(CountId,[LineNo],BatchCode,ExpiryDate,Quantity) VALUES(?,?,?,?,?)",
                            (cid,n,code,expiry,qty))
        finally:
            finish_sql_cursor(cur)
        store.write_audit_log("InventoryLotCounts",iid,"ADD",f"Store={store_id}; count={cid}; documented physical count only",actor,conn=unit)
        return {"count_id":cid,"posting":False}

def preview_rows(lines,today,near_days,requested=None):
    rows=[]
    for code,expiry,qty in lines:
        state=("UNKNOWN" if expiry is None else "EXPIRED_OR_DUE_TODAY" if expiry<=today else
               "NEAR_EXPIRY" if expiry<=today+timedelta(days=near_days) else "VALID")
        rows.append({"batch_code":code,"expiry_date":expiry.isoformat() if expiry else None,
                     "quantity":exact(qty),"expiry_status":state})
    available=sorted((r for r in rows if r["expiry_status"] in ("VALID","NEAR_EXPIRY")),
                     key=lambda r:(r["expiry_date"],r["batch_code"].casefold()))
    available_qty=sum((Decimal(r["quantity"]) for r in available),Decimal(0))
    plan=[]
    if requested is not None and requested<=available_qty:
        remain=requested
        for r in available:
            qty=min(remain,Decimal(r["quantity"]))
            if qty>0:plan.append({"batch_code":r["batch_code"],"expiry_date":r["expiry_date"],"quantity":exact(qty)})
            remain-=qty
            if remain==0:break
    return rows,available_qty,plan

def inspect_count(store,item_code,store_id,near_days,requested=None):
    requested=quantity_input(requested)
    if requested is not None and requested<=0:
        raise ValueError("كمية المعاينة يجب أن تكون موجبة.")
    today=date.today()
    with transaction(store) as unit:
        cur=unit.cursor()
        try:
            iid,code,name,unit_name,store_name,balance=_scope(cur,item_code,store_id)
            cur.execute("SELECT TOP(1) CountId FROM dbo.InventoryLotCounts WHERE StoreId=? AND ItemId=? ORDER BY CountId DESC",(store_id,iid))
            found=cur.fetchone()
            base={"item_code":code,"item_name":name,"store_id":store_id,"store_name":store_name,"unit_name":unit_name,
                  "stock_quantity":exact(balance),"as_of":today.isoformat(),"near_days":near_days,"posting":False,
                  "live_tracking":False,"reservation":False,"cost_method":"UNCHANGED_WAC",
                  "policy":"PREVIEW_EXCLUDES_UNKNOWN_AND_EXPIRY_TODAY_OR_EARLIER","rows":[],"fefo_plan":[],
                  "eligible_quantity":None,"count_id":None,"status":"NOT_COUNTED","requested_quantity":exact(requested)}
            if found is None:return base
            h=_header(cur,found[0])
            lines=_lines(cur,h[0])
            valid=balance is not None and balance==h[4] and sum((r[2] for r in lines),Decimal(0))==h[4] and _movement_hash(cur,iid,store_id)==h[5]
            rows,eligible,plan=preview_rows(lines,today,near_days,requested)
            return {**base,"count_id":int(h[0]),"recorded_stock":exact(h[4]),"evidence_ref":h[6],
                    "counted_at_utc":h[8].isoformat(),"rows":rows,
                    "status":"OBSERVATION_MATCHES" if valid else "STALE_RECOUNT_REQUIRED",
                    "eligible_quantity":exact(eligible) if valid else None,
                    "fefo_plan":plan if valid else [],
                    "plan_status":("NOT_REQUESTED" if requested is None else "STALE" if not valid else
                                   "INSUFFICIENT_ELIGIBLE" if requested>eligible else "PREVIEW_ONLY")}
        finally:
            finish_sql_cursor(cur)
