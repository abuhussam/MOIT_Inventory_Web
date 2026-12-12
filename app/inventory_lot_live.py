"""Atomic live lot pilot. All changes share the existing financial transaction.
Unsupported tracked paths fail closed; WAC is not recalculated here.
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from contextlib import contextmanager
from hashlib import sha256
import json
from .inventory_insight import _scope, quantity_input, exact
from .inventory_lot_observation import _header, _lines, _movement_hash
from .posting_transaction import transaction, finish_sql_cursor, PostingConflict
import os

ZERO=Decimal(0)

def _lot(cur,iid,code,expiry):
    sql="SELECT LotId,ExpiryDate FROM dbo.InventoryLiveLots WITH(UPDLOCK,HOLDLOCK) WHERE ItemId=? AND "
    cur.execute(sql+("BatchCode IS NULL" if code is None else "BatchCode=?"), (iid,) if code is None else (iid,code))
    row=cur.fetchone()
    if row:
        if row[1]!=expiry:raise ValueError("رمز التشغيل مسجل بتاريخ صلاحية مختلف.")
        return int(row[0])
    cur.execute("INSERT dbo.InventoryLiveLots(ItemId,BatchCode,ExpiryDate) OUTPUT INSERTED.LotId VALUES(?,?,?)",(iid,code,expiry))
    return int(cur.fetchone()[0])

def _delta(cur,sid,iid,lid,qty):
    cur.execute("SELECT Quantity FROM dbo.InventoryLotBalances WITH(UPDLOCK,HOLDLOCK) WHERE StoreId=? AND ItemId=? AND LotId=?",(sid,iid,lid))
    row=cur.fetchone()
    if (row[0] if row else ZERO)+qty<0:raise ValueError("رصيد التشغيل غير كافٍ لتنفيذ الحركة أو عكسها.")
    if row:
        cur.execute("UPDATE dbo.InventoryLotBalances SET Quantity=Quantity+? WHERE StoreId=? AND ItemId=? AND LotId=?",(qty,sid,iid,lid))
    else:
        cur.execute("INSERT dbo.InventoryLotBalances(StoreId,ItemId,LotId,Quantity) VALUES(?,?,?,?)",(sid,iid,lid,qty))

def _verify(cur,scopes):
    for sid,iid in sorted(scopes):
        cur.execute("""SELECT B.Quantity,(SELECT SUM(L.Quantity) FROM dbo.InventoryLotBalances L WHERE L.StoreId=B.StoreId AND L.ItemId=B.ItemId)
          FROM dbo.StockBalances B WHERE B.StoreId=? AND B.ItemId=?""",(sid,iid))
        row=cur.fetchone()
        if not row or row[0]!=(row[1] if row[1] is not None else ZERO):
            raise ValueError("عدم تطابق رصيد التشغيلات مع الرصيد العام.")

def activate(store,item_code,sid,count_id,actor):
    if os.environ.get("MOIT_LIVE_LOT_PILOT","0")!="1":
        raise ValueError("تفعيل التشغيلات الحية غير متاح خارج المسار التجريبي.")
    with transaction(store) as conn:
        cur=conn.cursor()
        try:
            iid,_,_,_,_,balance=_scope(cur,item_code,sid)
            cur.execute("SELECT CountId FROM dbo.InventoryLotScopes WHERE StoreId=? AND ItemId=?",(sid,iid))
            if cur.fetchone():raise PostingConflict("الصنف والمخزن مفعّلان بالفعل.")
            cur.execute("SELECT TOP(1) CountId FROM dbo.InventoryLotCounts WHERE StoreId=? AND ItemId=? ORDER BY CountId DESC",(sid,iid))
            latest=cur.fetchone()
            if not latest or latest[0]!=count_id:raise ValueError("يلزم آخر جرد موثق.")
            h=_header(cur,count_id); lines=_lines(cur,count_id)
            if balance is None or balance!=h[4] or sum((x[2] for x in lines),ZERO)!=balance or _movement_hash(cur,iid,sid)!=h[5]:
                raise ValueError("الجرد غير مطابق؛ أعد الجرد قبل التفعيل.")
            cur.execute("INSERT dbo.InventoryLotScopes(StoreId,ItemId,CountId,ActivatedBy) VALUES(?,?,?,?)",(sid,iid,count_id,actor))
            for code,expiry,qty in lines:_delta(cur,sid,iid,_lot(cur,iid,code,expiry),qty)
            _verify(cur,[(sid,iid)])
        finally:finish_sql_cursor(cur)
        store.write_audit_log("InventoryLotScopes",iid,"ADD",f"Store={sid}; activated from count={count_id}",actor,conn=conn)
        return {"active":True,"count_id":count_id,"posting":False}

def scopes_for(conn,from_id,to_id,lines):
    ids=sorted({int(x["item_id"]) for x in lines})
    stores=sorted({int(x) for x in (from_id,to_id) if x})
    if not ids or not stores:return set()
    cur=conn.cursor()
    try:
        out=set()
        for offset in range(0,len(ids),500):
            chunk=ids[offset:offset+500]
            cur.execute("SELECT StoreId,ItemId FROM dbo.InventoryLotScopes WHERE StoreId IN ("+
                ",".join("?" for _ in stores)+") AND ItemId IN ("+",".join("?" for _ in chunk)+")",tuple(stores+chunk))
            out.update((int(r[0]),int(r[1])) for r in cur.fetchall())
        return out
    finally:finish_sql_cursor(cur)

def existing_scopes(conn,tid):
    cur=conn.cursor()
    try:
        cur.execute("""SELECT DISTINCT S.StoreId,S.ItemId,T.TransType FROM dbo.Transactions T
           JOIN dbo.TransactionLines L ON L.TransId=T.TransId
           JOIN dbo.InventoryLotScopes S ON S.ItemId=L.ItemId AND S.StoreId IN(T.FromStoreId,T.ToStoreId)
           WHERE T.TransId=?""",(tid,))
        return [(int(s),int(i),t) for s,i,t in cur.fetchall()]
    finally:finish_sql_cursor(cur)

def preflight(conn,tt,from_id,to_id,lines,payload,trans_date):
    scopes=scopes_for(conn,from_id,to_id,lines)
    receipts=payload.get("_lot_receipts")
    return_rows=payload.get("_lot_return_rows")
    origin=payload.get("_lot_origin")
    reversal=payload.get("_lot_reverse_trans")
    if not scopes:
        if receipts or return_rows:raise ValueError("التشغيلات المحددة تتطلب تفعيل الصنف والمخزن.")
        return scopes
    if payload.get("_lot_unsupported"):raise ValueError("هذا المسار لا يدعم بعد منشأ التشغيلات.")
    if str(trans_date)!=date.today().isoformat():raise ValueError("المسار التجريبي للتشغيلات يدعم الحركات بتاريخ اليوم فقط.")
    if origin and not return_rows:raise ValueError("حدد التشغيلات الفعلية المرتجعة وكمياتها الأساسية.")
    if tt=="IN" and not (receipts or origin or reversal):raise ValueError("حدد تشغيلات التوريد وكمياتها الأساسية.")
    if tt=="OUT" and not (payload.get("_lot_sale") or origin or reversal):raise ValueError("الصرف المدعوم للتشغيلات هو فاتورة البيع أو المرتجع الموثق.")
    if tt=="TRANSFER":
        for _,iid in scopes:
            if (int(from_id),iid) not in scopes or (int(to_id),iid) not in scopes:
                raise ValueError("يلزم تفعيل تتبع التشغيلات في مخزني التحويل.")
    cur=conn.cursor()
    try:_verify(cur,scopes)
    finally:finish_sql_cursor(cur)
    return scopes

@contextmanager
def permit(conn,scopes):
    if not scopes:
        yield
        return
    cur=conn.cursor()
    try:
        cur.execute("""DECLARE @r INT; EXEC @r=sys.sp_getapplock @Resource=N'InventoryLotPosting',
          @LockMode='Exclusive',@LockOwner='Transaction',@LockTimeout=15000;
          IF @r<0 THROW 51038,N'Cannot acquire lot posting guard.',1;""")
    finally:finish_sql_cursor(cur)
    # On error, propagate to the outer rollback instead of releasing on a doomed transaction.
    yield
    cur=conn.cursor()
    try:cur.execute("""DECLARE @r INT; EXEC @r=sys.sp_releaseapplock @Resource=N'InventoryLotPosting',@LockOwner='Transaction';
                     IF @r<0 THROW 51038,N'Cannot release lot posting guard.',1;""")
    finally:finish_sql_cursor(cur)

def _fefo(cur,sid,iid,qty):
    cur.execute("""SELECT B.LotId,B.Quantity FROM dbo.InventoryLotBalances B
      JOIN dbo.InventoryLiveLots L ON L.LotId=B.LotId
      WHERE B.StoreId=? AND B.ItemId=? AND B.Quantity>0 AND L.ExpiryDate>?
      ORDER BY L.ExpiryDate,L.BatchCode,L.LotId""",(sid,iid,date.today()))
    plan=[]
    for lid,available in cur.fetchall():
        take=min(qty,available)
        if take>0:plan.append((lid,take))
        qty-=take
        if qty==0:break
    if qty:raise ValueError("التشغيلات ذات الصلاحية المعروفة لا تكفي للصرف.")
    return plan

def _confirmation_digest(allocations):
    rows=[[int(s),int(i),int(l),format(q.normalize(),"f")] for (s,i,l),q in sorted(allocations.items())]
    return sha256(json.dumps([date.today().isoformat(),rows],separators=(",",":")).encode("utf-8")).hexdigest()

def pos_plan(sales,store_id,lines):
    if sales.is_demo:return {"required":False,"items":[],"confirmation":None,"posting":False}
    from .amounts import stock_quantity, decimal_value
    with transaction(sales.store) as conn:
        scopes=scopes_for(conn,None,store_id,lines)
        if not scopes:return {"required":False,"items":[],"confirmation":None,"posting":False}
        totals=defaultdict(Decimal)
        for row in lines:
            iid=int(row["item_id"])
            if (store_id,iid) not in scopes:continue
            cf=sales.purchasing._resolve_conversion_factor(iid,int(row["unit_id"]))
            totals[iid]+=decimal_value(stock_quantity(decimal_value(stock_quantity(row["quantity"]))*decimal_value(cf)))
        cur=conn.cursor()
        try:
            _verify(cur,scopes)
            allocations={}; result=[]
            for sid,iid in sorted(scopes):
                for lid,qty in _fefo(cur,sid,iid,totals[iid]):
                    allocations[(sid,iid,lid)]=-qty
                    cur.execute("""SELECT I.ItemName,L.BatchCode,L.ExpiryDate FROM dbo.InventoryLiveLots L
                      JOIN dbo.Items I ON I.ItemId=L.ItemId WHERE L.LotId=?""",(lid,))
                    name,code,expiry=cur.fetchone()
                    result.append({"item_id":iid,"item_name":name,"batch_code":code,"expiry_date":expiry.isoformat(),"quantity":exact(qty)})
            return {"required":True,"items":result,"confirmation":_confirmation_digest(allocations),"posting":False}
        finally:finish_sql_cursor(cur)

def _original_return_allocations(cur,origin,rows,scopes,quantities,tt):
    """Explicit actual batch, capped by original movement and all posted returns.
    Original invoice lines must be unique per tracked item: current lot evidence
    is aggregated by transaction/item, not document line. Never guess provenance.
    """
    kind=origin["kind"]
    if kind not in ("Sales","Purchase") or tt!=("IN" if kind=="Sales" else "OUT"):
        raise ValueError("نوع مرجع التشغيل غير صالح.")
    inv_id=int(origin["invoice_id"])
    cur.execute(f"""SELECT StockTransId FROM dbo.{kind}Invoices WHERE InvoiceId=? AND Status=N'POSTED'""",(inv_id,))
    head=cur.fetchone()
    if not head or head[0] is None:raise ValueError("لا يوجد سند مخزون أصلي موثق.")
    cur.execute(f"SELECT ItemId,COUNT(*) FROM dbo.{kind}InvoiceLines WHERE InvoiceId=? GROUP BY ItemId",(inv_id,))
    multiplicity=dict(cur.fetchall())
    if any(multiplicity.get(iid)!=1 for _,iid in scopes):
        raise ValueError("لا تتوفر أدلة تشغيل على مستوى سطور الصنف المكرر في الفاتورة.")
    cur.execute("""SELECT M.StoreId,M.ItemId,M.LotId,M.DeltaQty,L.BatchCode
       FROM dbo.InventoryLotMovements M JOIN dbo.InventoryLiveLots L ON L.LotId=M.LotId
       WHERE M.TransId=?""",(head[0],))
    original={(s,i,l):(abs(q),c) for s,i,l,q,c in cur.fetchall()
              if (s,i) in scopes and ((q<0)==(tt=="IN"))}
    cur.execute(f"""SELECT M.StoreId,M.ItemId,M.LotId,SUM(M.DeltaQty)
       FROM dbo.{kind}Returns H JOIN dbo.InventoryLotMovements M ON M.TransId=H.StockTransId
       WHERE H.OriginalInvoiceId=? AND H.Status=N'POSTED'
       GROUP BY M.StoreId,M.ItemId,M.LotId""",(inv_id,))
    prior={(s,i,l):abs(q) for s,i,l,q in cur.fetchall()}
    # A historical return without provenance must not expand the original cap.
    cur.execute(f"""SELECT DISTINCT L.ItemId FROM dbo.{kind}Returns H
       JOIN dbo.{kind}ReturnLines L ON L.ReturnId=H.ReturnId
       WHERE H.OriginalInvoiceId=? AND H.Status=N'POSTED'
       AND NOT EXISTS(SELECT 1 FROM dbo.InventoryLotMovements M
         WHERE M.TransId=H.StockTransId AND M.ItemId=L.ItemId AND M.StoreId=H.StoreId)""",(inv_id,))
    if {r[0] for r in cur.fetchall()} & {iid for _,iid in scopes}:
        raise ValueError("مرتجع سابق دون دليل تشغيل؛ يلزم التدقيق.")
    index={(s,i,(c.casefold() if c is not None else None)):l for (s,i,l),(_,c) in original.items()}
    totals=defaultdict(Decimal); allocations={}
    for row in rows:
        iid=int(row["item_id"]); code=row.get("batch_code")
        code=code.strip().casefold() if code is not None else None
        qty=quantity_input(row["quantity"])
        matches=[(s,i) for s,i in scopes if i==iid]
        if len(matches)!=1 or qty is None or qty<=0:raise ValueError("كمية أو نطاق التشغيل المرتجع غير صالح.")
        sid,_=matches[0]; lid=index.get((sid,iid,code)); key=(sid,iid,lid)
        if lid is None or key in allocations or qty>original[key][0]-prior.get(key,ZERO):
            raise ValueError("التشغيل غير مرتبط بالمستند الأصلي أو تجاوز الكمية المتبقية.")
        allocations[key]=qty if tt=="IN" else -qty
        totals[iid]+=qty
    if totals!={iid:quantities[iid] for _,iid in scopes}:
        raise ValueError("مجموع التشغيلات المرتجعة لا يطابق الكمية الأساسية.")
    return allocations

def _reverse_allocations(cur,original,scopes,quantities,tt):
    cur.execute("SELECT StoreId,ItemId,LotId,DeltaQty FROM dbo.InventoryLotMovements WHERE TransId=?",(original,))
    allocations={(s,i,l):-q for s,i,l,q in cur.fetchall() if (s,i) in scopes}
    totals=defaultdict(Decimal)
    for (s,i,l),q in allocations.items():
        if (q>0)!=(tt=="IN"):raise ValueError("إشارة عكس التشغيل غير صالحة.")
        totals[i]+=abs(q)
    if totals!={iid:quantities[iid] for _,iid in scopes}:
        raise ValueError("لا تتوفر حركة تشغيل أصلية كاملة لعكس المرتجع.")
    return allocations

def post_movement(conn,tid,tt,from_id,to_id,scopes,payload):
    if not scopes:return
    cur=conn.cursor()
    try:
        cur.execute("SELECT ItemId,SUM(BaseQuantity) FROM dbo.TransactionLines WHERE TransId=? GROUP BY ItemId",(tid,))
        quantities={int(i):q for i,q in cur.fetchall()}
        allocations=defaultdict(Decimal)
        if payload.get("_lot_origin"):
            allocations=_original_return_allocations(cur,payload["_lot_origin"],payload["_lot_return_rows"],scopes,quantities,tt)
        elif payload.get("_lot_reverse_trans"):
            allocations=_reverse_allocations(cur,payload["_lot_reverse_trans"],scopes,quantities,tt)
        elif tt=="IN":
            seen=set(); sums=defaultdict(Decimal)
            for r in payload["_lot_receipts"]:
                iid=int(r["item_id"]); code=r["batch_code"].strip(); expiry=date.fromisoformat(str(r["expiry_date"]));qty=quantity_input(r["quantity"])
                key=(iid,code.casefold())
                if (int(to_id),iid) not in scopes or key in seen or not code or any(ord(x)<32 for x in code) or expiry<=date.today() or qty is None or qty<=0:
                    raise ValueError("بيانات تشغيل التوريد مكررة أو غير صالحة.")
                seen.add(key);sums[iid]+=qty
                allocations[(int(to_id),iid,_lot(cur,iid,code,expiry))]+=qty
            if sums!={iid:quantities[iid] for _,iid in scopes}:
                raise ValueError("مجموع كميات التشغيلات لا يطابق الكميات الأساسية الموردة.")
        else:
            for sid,iid in sorted(scopes):
                if sid!=int(from_id):continue
                for lid,qty in _fefo(cur,sid,iid,quantities[iid]):
                    allocations[(sid,iid,lid)]-=qty
                    if tt=="TRANSFER":allocations[(int(to_id),iid,lid)]+=qty
        if payload.get("_lot_pos_confirmation_required") and payload.get("_lot_confirmation")!=_confirmation_digest(allocations):
            raise ValueError("أكد التشغيلات الفعلية المقترحة مجدداً؛ لم يتم الترحيل.")
        for (sid,iid,lid),qty in sorted(allocations.items()):
            _delta(cur,sid,iid,lid,qty)
            cur.execute("INSERT dbo.InventoryLotMovements(TransId,StoreId,ItemId,LotId,DeltaQty) VALUES(?,?,?,?,?)",(tid,sid,iid,lid,qty))
        _verify(cur,scopes)
    finally:finish_sql_cursor(cur)

def cancel_preflight(conn,tid,document_cancel):
    linked=existing_scopes(conn,tid)
    if not linked:return set()
    if any(t!="TRANSFER" for _,_,t in linked) and not document_cancel:
        raise ValueError("ألغ المستند المالي الأصلي وليس سند المخزون المرتبط.")
    scopes={(s,i) for s,i,_ in linked}
    cur=conn.cursor()
    try:
        _verify(cur,scopes)
        # Do not cancel an invoice while any of its returns remains posted.
        for kind in ("Sales","Purchase"):
            cur.execute(f"""SELECT TOP(1) R.ReturnId FROM dbo.{kind}Returns R
              JOIN dbo.{kind}Invoices I ON I.InvoiceId=R.OriginalInvoiceId
              WHERE I.StockTransId=? AND R.Status=N'POSTED'""",(tid,))
            if cur.fetchone():raise ValueError("اعكس المرتجعات المرحلة قبل إلغاء الفاتورة الأصلية.")
        cur.execute("SELECT DISTINCT StoreId,ItemId FROM dbo.InventoryLotMovements WHERE TransId=?",(tid,))
        if set((int(s),int(i)) for s,i in cur.fetchall())!=scopes:
            raise ValueError("الحركة سابقة لتفعيل التشغيلات أو أدلتها غير مكتملة.")
    finally:finish_sql_cursor(cur)
    return scopes

def cancel_movement(conn,tid,scopes,actor):
    if not scopes:return
    cur=conn.cursor()
    try:
        cur.execute("SELECT StoreId,ItemId,LotId,DeltaQty FROM dbo.InventoryLotMovements WHERE TransId=? ORDER BY StoreId,ItemId,LotId",(tid,))
        rows=cur.fetchall()
        for sid,iid,lid,qty in rows:_delta(cur,sid,iid,lid,-qty)
        cur.execute("INSERT dbo.InventoryLotCancellations(TransId,CancelledBy) VALUES(?,?)",(tid,actor))
        _verify(cur,scopes)
    finally:finish_sql_cursor(cur)

def live_status(store,item_code,sid):
    with transaction(store) as conn:
        cur=conn.cursor()
        try:
            iid,code,name,unit,store_name,stock=_scope(cur,item_code,sid)
            cur.execute("SELECT CountId FROM dbo.InventoryLotScopes WHERE StoreId=? AND ItemId=?",(sid,iid))
            scope=cur.fetchone()
            if not scope:return {"active":False,"items":[]}
            _verify(cur,[(sid,iid)])
            cur.execute("""SELECT L.BatchCode,L.ExpiryDate,B.Quantity FROM dbo.InventoryLotBalances B
             JOIN dbo.InventoryLiveLots L ON L.LotId=B.LotId WHERE B.StoreId=? AND B.ItemId=?
             ORDER BY CASE WHEN L.ExpiryDate IS NULL THEN 1 ELSE 0 END,L.ExpiryDate,L.BatchCode""",(sid,iid))
            return {"active":True,"count_id":int(scope[0]),"stock_quantity":exact(stock),"items":[
                {"batch_code":c,"expiry_date":e.isoformat() if e else None,"quantity":exact(q)} for c,e,q in cur.fetchall()],
                "cost_method":"UNCHANGED_WAC","pilot":True}
        finally:finish_sql_cursor(cur)

def expiry_alerts(store,sid,near_days,after_lot_id=0,limit=50):
    """One bounded page of nonzero tracked live lots only."""
    today=date.today()
    with transaction(store) as conn:
        cur=conn.cursor()
        try:
            cur.execute("""SELECT TOP (?) B.LotId,B.ItemId,I.ItemCode,I.ItemName,L.BatchCode,L.ExpiryDate,B.Quantity
              FROM dbo.InventoryLotBalances B JOIN dbo.InventoryLiveLots L ON L.LotId=B.LotId
              JOIN dbo.Items I ON I.ItemId=B.ItemId JOIN dbo.Stores S ON S.StoreId=B.StoreId
              WHERE B.StoreId=? AND B.LotId>? AND B.Quantity>0 AND I.IsActive=1 AND S.IsActive=1
                AND (L.ExpiryDate IS NULL OR L.ExpiryDate<=?)
              ORDER BY B.LotId""",(limit+1,sid,after_lot_id,today+timedelta(days=near_days)))
            rows=cur.fetchall()
            _verify(cur,{(sid,r[1]) for r in rows})
        finally:finish_sql_cursor(cur)
    return {"store_id":sid,"as_of":today.isoformat(),"near_days":near_days,"scope":"ACTIVE_TRACKED_LOTS_ONLY",
      "items":[{"lot_id":l,"item_id":i,"item_code":c,"item_name":n,"batch_code":b,
                "expiry_date":e.isoformat() if e else None,"quantity":exact(q),
                "status":"UNKNOWN" if e is None else "EXPIRED_OR_DUE_TODAY" if e<=today else "NEAR_EXPIRY"}
               for l,i,c,n,b,e,q in rows[:limit]],
      "next_after_lot_id":rows[limit-1][0] if len(rows)>limit else None,"posting":False}

def prepare_annual(conn,inventory_id,rows,evidence_ref):
    """Validate full physical counts for tracked items before legacy approval.
    The existing procedure produces one signed adjustment per item. Split
    opposite physical differences into an independent zero-sum evidence ledger
    and residual net variance; do not invent a physical lot-to-lot transfer.
    """
    cur=conn.cursor()
    try:
        cur.execute("""SELECT H.StoreId,H.InventoryDate,L.ItemId,L.CountedQuantity
            FROM dbo.AnnualInventorySessions H JOIN dbo.AnnualInventoryLines L ON L.InventoryId=H.InventoryId
            JOIN dbo.InventoryLotScopes S ON S.StoreId=H.StoreId AND S.ItemId=L.ItemId
            WHERE H.InventoryId=?""",(inventory_id,))
        tracked=cur.fetchall()
        scopes={(int(s),int(i)) for s,_,i,_ in tracked}
        if not scopes:
            if rows:raise ValueError("لا توجد أصناف مفعلة للتشغيلات في الجرد.")
            return scopes,{}
        if not rows or not (evidence_ref or "").strip():
            raise ValueError("يلزم إدخال جرد التشغيلات الفعلي ومرجعه قبل اعتماد الجرد.")
        if any(d!=date.today() or q is None for _,d,_,q in tracked):
            raise ValueError("اعتماد تشغيلات الجرد التجريبي يتطلب تاريخ اليوم وكميات معدودة كاملة.")
        _verify(cur,scopes)
        sid=int(tracked[0][0])
        desired=defaultdict(dict)
        for row in rows:
            iid=int(row["item_id"])
            code=row.get("batch_code")
            if code is not None:
                code=code.strip()
                if not code or any(ord(x)<32 for x in code):raise ValueError("رمز تشغيل غير صالح.")
            expiry=row.get("expiry_date")
            qty=quantity_input(row["quantity"])
            key=code.casefold() if code is not None else None
            if (sid,iid) not in scopes or key in desired[iid] or qty is None or (code is None and expiry is not None):
                raise ValueError("تشغيل جرد مكرر أو خارج النطاق.")
            desired[iid][key]=(code,expiry,qty)
        allocations={}
        for _,_,iid,counted in tracked:
            cur.execute("""SELECT L.LotId,L.BatchCode,L.ExpiryDate,B.Quantity
                FROM dbo.InventoryLotBalances B JOIN dbo.InventoryLiveLots L ON L.LotId=B.LotId
                WHERE B.StoreId=? AND B.ItemId=?""",(sid,iid))
            existing={(c.casefold() if c is not None else None):(l,e,q) for l,c,e,q in cur.fetchall()}
            supplied=desired.get(iid,{})
            if any(q>0 and k not in supplied for k,(_,_,q) in existing.items()):
                raise ValueError("أدخل الكمية الفعلية لكل تشغيل ذي رصيد، حتى إن كانت صفراً.")
            if sum((r[2] for r in supplied.values()),ZERO)!=counted:
                raise ValueError("إجمالي جرد التشغيلات لا يطابق كمية الصنف المعدودة.")
            changes={}
            for key,(code,expiry,qty) in supplied.items():
                prior=existing.get(key)
                if prior:
                    lid,old_expiry,old_qty=prior
                    if old_expiry!=expiry:raise ValueError("تاريخ الصلاحية الأصلي لا يعدل بالجرد.")
                else:
                    if qty==0:raise ValueError("لا حاجة لإنشاء تشغيل جديد برصيد صفري.")
                    lid=_lot(cur,iid,code,expiry);old_qty=ZERO
                if qty!=old_qty:changes[(sid,iid,lid)]=qty-old_qty
            allocations.update(changes)
        return scopes,allocations
    finally:finish_sql_cursor(cur)

def split_annual_allocations(allocations):
    """Deterministic quantity-only offset; no assumed physical provenance."""
    residual=dict(allocations); reclass={}
    grouped=defaultdict(list)
    for key in sorted(allocations):grouped[key[:2]].append(key)
    for keys in grouped.values():
        pos=[k for k in keys if allocations[k]>0]
        neg=[k for k in keys if allocations[k]<0]
        i=j=0
        while i<len(pos) and j<len(neg):
            p,n=pos[i],neg[j]
            take=min(residual[p],-residual[n])
            reclass[p]=reclass.get(p,ZERO)+take
            reclass[n]=reclass.get(n,ZERO)-take
            residual[p]-=take;residual[n]+=take
            if residual[p]==0:i+=1
            if residual[n]==0:j+=1
    return {k:q for k,q in residual.items() if q},reclass

def apply_annual(conn,inventory_id,scopes,allocations,evidence_ref,actor_id):
    if not scopes:return
    cur=conn.cursor()
    try:
        cur.execute("SELECT AdjustmentInTransId,AdjustmentOutTransId FROM dbo.AnnualInventorySessions WHERE InventoryId=?",(inventory_id,))
        inc,out=cur.fetchone()
        residual,reclass=split_annual_allocations(allocations)
        for (sid,iid,lid),qty in sorted(reclass.items()):
            _delta(cur,sid,iid,lid,qty)
            cur.execute("""INSERT dbo.InventoryLotReclassifications
                (InventoryId,StoreId,ItemId,LotId,DeltaQty,EvidenceRef,ActorId)
                VALUES(?,?,?,?,?,?,?)""",(inventory_id,sid,iid,lid,qty,evidence_ref.strip(),actor_id))
        for (sid,iid,lid),qty in sorted(residual.items()):
            tid=inc if qty>0 else out
            if tid is None:raise ValueError("لا يوجد سند تسوية مطابق لتشغيل الجرد.")
            _delta(cur,sid,iid,lid,qty)
            cur.execute("INSERT dbo.InventoryLotMovements(TransId,StoreId,ItemId,LotId,DeltaQty) VALUES(?,?,?,?,?)",(tid,sid,iid,lid,qty))
        for tid in (inc,out):
            if tid is None:continue
            cur.execute("SELECT ItemId,SUM(BaseQuantity) FROM dbo.TransactionLines WHERE TransId=? GROUP BY ItemId",(tid,))
            expected={int(i):q for i,q in cur.fetchall() if any(i==iid for _,iid in scopes)}
            actual=defaultdict(Decimal)
            for (_,iid,_),qty in residual.items():
                if (qty>0)==(tid==inc):actual[iid]+=abs(qty)
            if dict(actual)!=expected:raise ValueError("تسوية التشغيلات لا تطابق سند الجرد.")
        _verify(cur,scopes)
    finally:finish_sql_cursor(cur)

def annual_lot_template(store,inventory_id):
    """Read-only physical count template. Never prefill actual quantities."""
    with store._connect() as conn:
        cur=conn.cursor()
        try:
            cur.execute("SELECT StoreId FROM dbo.AnnualInventorySessions WHERE InventoryId=?",(inventory_id,))
            head=cur.fetchone()
            if head is None:raise KeyError("جلسة الجرد غير موجودة.")
            cur.execute("""SELECT TOP(1001) S.ItemId,I.ItemName,I.ItemCode
              FROM dbo.AnnualInventoryLines A JOIN dbo.InventoryLotScopes S ON S.ItemId=A.ItemId
              JOIN dbo.Items I ON I.ItemId=S.ItemId WHERE A.InventoryId=? AND S.StoreId=? ORDER BY S.ItemId""",(inventory_id,head[0]))
            items=cur.fetchall()
            if len(items)>1000:raise ValueError("عدد الأصناف المفعلة يتجاوز حد الجرد التجريبي.")
            cur.execute("""SELECT TOP(1001) B.ItemId,L.BatchCode,L.ExpiryDate,B.Quantity
              FROM dbo.AnnualInventoryLines A JOIN dbo.InventoryLotBalances B ON B.ItemId=A.ItemId
              JOIN dbo.InventoryLiveLots L ON L.LotId=B.LotId
              WHERE A.InventoryId=? AND B.StoreId=? AND B.Quantity>0 ORDER BY B.ItemId,L.LotId""",(inventory_id,head[0]))
            rows=cur.fetchall()
            if len(rows)>1000:raise ValueError("عدد التشغيلات يتجاوز حد الجرد التجريبي.")
            return {"items":[{"item_id":i,"item_name":n,"item_code":c} for i,n,c in items],
                    "rows":[{"item_id":i,"batch_code":c,"expiry_date":e.isoformat() if e else None,
                             "recorded_quantity":exact(q)} for i,c,e,q in rows],"posting":False}
        finally:finish_sql_cursor(cur)
