"""Prospective evidence of store shares of company-wide WAC carrying value.
Not independent store costing, backdated reconstruction, or a GL posting.
Capture under the existing financial posting lock; fail closed on discrepancies.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext
from uuid import UUID
import os
from .posting_transaction import transaction, finish_sql_cursor, PostingConflict
from .inventory_insight import exact

MAX_ROWS=200000
ZERO=Decimal(0)
TICK=Decimal("0.0001")

def enabled():
    return os.environ.get("MOIT_STORE_VALUATION_PILOT","0")=="1"

def allocate(qty_rows,value):
    """Largest remainder in integer money ticks; deterministic store tie break."""
    units=[(int(s),int(q*1000)) for s,q in qty_rows]
    total=sum(q for _,q in units)
    money=int(value*10000)
    if value<0 or any(q<0 for _,q in units) or (not total and money):
        raise ValueError("أرصدة التقييم غير صالحة.")
    if not total:return [(s,ZERO) for s,_ in units]
    shares=[]; used=0
    for sid,q in units:
        base,rem=divmod(money*q,total)
        shares.append([sid,base,rem]);used+=base
    for row in sorted(shares,key=lambda x:(-x[2],x[0]))[:money-used]:row[1]+=1
    return [(s,Decimal(v)*TICK) for s,v,_ in sorted(shares)]

def _header(cur,snapshot_id):
    cur.execute("""SELECT SnapshotId,BusinessDate,CapturedAt,TotalValue,LedgerValue,StockRows,EvidenceRef,ActorId
                 FROM dbo.InventoryValuationSnapshots WHERE SnapshotId=?""",(snapshot_id,))
    r=cur.fetchone()
    return {"snapshot_id":int(r[0]),"business_date":r[1].isoformat(),"captured_at_utc":r[2].isoformat()+"Z",
            "company_value":exact(r[3]),"ledger_value":exact(r[4]),"stock_rows":int(r[5]),
            "evidence_ref":r[6],"actor_id":int(r[7]),"basis":"OBSERVED_COMPANY_WAC_ALLOCATED_BY_QUANTITY",
            "posting":False,"independent_store_cost":False,"historical_closing_verified":False}

def capture(store,request_id,evidence_ref,actor):
    if not enabled():raise ValueError("التقاط أدلة التقييم غير مفعل خارج المسار التجريبي.")
    try:rid=str(UUID(request_id))
    except (ValueError,TypeError):raise ValueError("معرف الالتقاط غير صالح.") from None
    evidence_ref=evidence_ref.strip()
    if not evidence_ref:raise ValueError("مرجع دليل التقييم مطلوب.")
    with transaction(store) as conn,localcontext() as ctx:
        ctx.prec=48
        cur=conn.cursor()
        try:
            cur.execute("SELECT SnapshotId,EvidenceRef,ActorId FROM dbo.InventoryValuationSnapshots WHERE RequestId=?",(rid,))
            old=cur.fetchone()
            if old:
                if old[1]!=evidence_ref or old[2]!=actor:raise PostingConflict("معرف الالتقاط مستخدم لدليل مختلف.")
                return _header(cur,old[0])
            cur.execute("""WITH Q AS (SELECT ItemId,SUM(Quantity) Qty,MIN(Quantity) MinQty FROM dbo.StockBalances GROUP BY ItemId)
              SELECT COUNT_BIG(*) FROM Q FULL JOIN dbo.ItemCosts C ON C.ItemId=Q.ItemId
              WHERE COALESCE(Q.MinQty,0)<0 OR COALESCE(Q.Qty,0)<>COALESCE(C.TotalQtyOnHand,0)
               OR (C.ItemId IS NOT NULL AND (C.CarryingValueBase IS NULL OR C.CarryingValueBase<0 OR C.TotalQtyOnHand<0
                   OR (C.TotalQtyOnHand=0 AND C.CarryingValueBase<>0)))""")
            if cur.fetchone()[0]:raise ValueError("الأرصدة والكميات والتكلفة غير متطابقة؛ راجع مركز السلامة.")
            cur.execute("""WITH Accounts AS (
               SELECT AccountId FROM dbo.AccountingSettings WHERE SettingKey=N'INVENTORY_ASSET'
               UNION SELECT InventoryAccountID FROM dbo.ItemAccountingGroups WHERE InventoryAccountID IS NOT NULL
               UNION SELECT InventoryAccountID FROM dbo.StoreGroups WHERE InventoryAccountID IS NOT NULL)
               SELECT (SELECT COUNT(*) FROM Accounts),
               (SELECT SUM(CarryingValueBase) FROM dbo.ItemCosts),
               (SELECT SUM(L.DebitBase-L.CreditBase) FROM dbo.JournalLines L JOIN dbo.JournalHeaders H ON H.JournalId=L.JournalId
               WHERE H.Status IN(N'POSTED',N'REVERSED') AND EXISTS(SELECT 1 FROM Accounts A WHERE A.AccountId=L.AccountId))""")
            account_count,total,ledger=cur.fetchone()
            if not account_count or total is None or ledger is None or total!=ledger or total<0:
                raise ValueError("لا توجد مطابقة مالية موثقة لقيمة المخزون؛ لم يحفظ الالتقاط.")
            cur.execute("""SELECT TOP (?) B.ItemId,B.StoreId,B.Quantity,C.CarryingValueBase
             FROM dbo.StockBalances B LEFT JOIN dbo.ItemCosts C ON C.ItemId=B.ItemId
             ORDER BY B.ItemId,B.StoreId""",(MAX_ROWS+1,))
            stock=cur.fetchall()
            if not stock or len(stock)>MAX_ROWS:raise ValueError("نطاق أدلة المخزون غير متاح أو يتجاوز الحد التجريبي.")
            groups=defaultdict(list); values={}
            for iid,sid,qty,val in stock:
                groups[iid].append((sid,qty))
                values[iid]=val if val is not None else ZERO
            if sum(values.values(),ZERO)!=total:raise ValueError("إجمالي أدلة الأصناف لا يطابق سجل التكلفة.")
            cur.execute("""INSERT dbo.InventoryValuationSnapshots(RequestId,BusinessDate,EvidenceRef,ActorId,TotalValue,LedgerValue,StockRows)
             OUTPUT INSERTED.SnapshotId VALUES(?,?,?,?,?,?,?)""",(rid,date.today(),evidence_ref,actor,total,ledger,len(stock)))
            snapshot=int(cur.fetchone()[0])
            items=[]; allocations=[]
            for iid,rows in groups.items():
                value=values[iid]
                items.append((snapshot,iid,sum((q for _,q in rows),ZERO),value))
                shares=dict(allocate(rows,value))
                if sum(shares.values(),ZERO)!=value:raise ValueError("فرق في تخصيص قيمة الصنف.")
                allocations.extend((snapshot,sid,iid,qty,shares[sid]) for sid,qty in rows)
            for start in range(0,len(items),500):
                cur.executemany("INSERT dbo.InventoryValuationItems(SnapshotId,ItemId,CompanyQuantity,CompanyValue) VALUES(?,?,?,?)",items[start:start+500])
            for start in range(0,len(allocations),500):
                cur.executemany("INSERT dbo.InventoryValuationStores(SnapshotId,StoreId,ItemId,Quantity,AllocatedValue) VALUES(?,?,?,?,?)",allocations[start:start+500])
            result=_header(cur,snapshot)
        finally:finish_sql_cursor(cur)
        store.write_audit_log("InventoryValuationSnapshots",snapshot,"ADD","Observed company WAC allocation; no posting",actor,conn=conn)
        return result

def history(store,sid,start,end,limit=50):
    if start>end or end>date.today() or (end-start).days>366:raise ValueError("حدد فترة صحيحة لا تتجاوز 367 يوماً.")
    with store._connect() as conn:
        cur=conn.cursor()
        try:
            cur.execute("SELECT StoreId FROM dbo.Stores WHERE StoreId=?",(sid,))
            if not cur.fetchone():raise KeyError("المخزن غير موجود.")
            cur.execute("""SELECT TOP (?) H.SnapshotId,H.BusinessDate,H.CapturedAt,H.TotalValue,H.EvidenceRef,
               V.StoreValue,V.RecordedRows FROM dbo.InventoryValuationSnapshots H
               LEFT JOIN (SELECT SnapshotId,SUM(AllocatedValue) StoreValue,COUNT_BIG(*) RecordedRows
                 FROM dbo.InventoryValuationStores WHERE StoreId=? GROUP BY SnapshotId) V ON V.SnapshotId=H.SnapshotId
               WHERE H.BusinessDate BETWEEN ? AND ? ORDER BY H.BusinessDate DESC,H.SnapshotId DESC""",(limit+1,sid,start,end))
            rows=cur.fetchall()
        finally:finish_sql_cursor(cur)
    return {"store_id":sid,"basis":"OBSERVED_COMPANY_WAC_ALLOCATED_BY_QUANTITY","posting":False,
        "independent_store_cost":False,"historical_closing_verified":False,"truncated":len(rows)>limit,
        "items":[{"snapshot_id":int(i),"business_date":d.isoformat(),"captured_at_utc":t.isoformat()+"Z",
            "company_value":exact(cv),"store_value":exact(sv),"recorded_rows":int(n) if n is not None else 0,
            "evidence_ref":ref,"status":"OBSERVED_ALLOCATION" if n is not None else "STORE_NOT_RECORDED"}
            for i,d,t,cv,ref,sv,n in rows[:limit]]}
