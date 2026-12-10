"""Atomic live lot pilot. All changes share the existing financial transaction.
Unsupported tracked paths fail closed; WAC is not recalculated here.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from contextlib import contextmanager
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
    if not scopes:
        if receipts:raise ValueError("التشغيلات المحددة تتطلب تفعيل الصنف والمخزن.")
        return scopes
    if payload.get("_lot_unsupported"):raise ValueError("هذا المسار لا يدعم بعد منشأ التشغيلات.")
    if str(trans_date)!=date.today().isoformat():raise ValueError("المسار التجريبي للتشغيلات يدعم الحركات بتاريخ اليوم فقط.")
    if tt=="IN" and not receipts:raise ValueError("حدد تشغيلات التوريد وكمياتها الأساسية.")
    if tt=="OUT" and not payload.get("_lot_sale"):raise ValueError("الصرف المدعوم للتشغيلات هو فاتورة البيع فقط.")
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

def post_movement(conn,tid,tt,from_id,to_id,scopes,payload):
    if not scopes:return
    cur=conn.cursor()
    try:
        cur.execute("SELECT ItemId,SUM(BaseQuantity) FROM dbo.TransactionLines WHERE TransId=? GROUP BY ItemId",(tid,))
        quantities={int(i):q for i,q in cur.fetchall()}
        allocations=defaultdict(Decimal)
        if tt=="IN":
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
