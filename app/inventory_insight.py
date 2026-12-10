"""Read-only, explicitly scoped stock and product intelligence (G3 pilot).

No assumed opening stock, reservations, lead time, lot dates or automatic PO.
Current posted documents by document date, not as-of ledger reconstruction.
Return cost and taxable revenue come from persisted historical line snapshots.
"""
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from .posting_transaction import finish_sql_cursor

ZERO=Decimal("0")

def quantity_input(value):
    if value is None or value=="":
        return None
    import re
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,3})?",value):
        raise ValueError("أدخل كمية غير سالبة بدقة ثلاث منازل عشرية.")
    return Decimal(value)

def exact(value):
    return format(value,"f") if value is not None else None

def insight(store, item_code, store_id, start, end, minimum=None, target=None):
    minimum,target=quantity_input(minimum),quantity_input(target)
    if target is not None and (minimum is None or target<minimum):
        raise ValueError("الكمية المستهدفة تتطلب حد طلب وألا تقل عنه.")
    if start>end or end>date.today() or (end-start).days>366:
        raise ValueError("حدد فترة صحيحة لا تتجاوز 367 يوماً وتنتهي اليوم أو قبله.")
    with store._connect() as conn:
        cur=conn.cursor()
        try:
            # Exact code and active leaf store; no full catalogue download.
            cur.execute("""SELECT I.ItemId,I.ItemCode,I.ItemName,U.UnitName,S.StoreName,B.Quantity
                FROM dbo.Items I JOIN dbo.Units U ON U.UnitId=I.UnitId
                CROSS JOIN dbo.Stores S
                LEFT JOIN dbo.StockBalances B ON B.ItemId=I.ItemId AND B.StoreId=S.StoreId
                WHERE I.ItemCode=? AND I.IsActive=1 AND S.StoreId=? AND S.IsActive=1
                  AND NOT EXISTS(SELECT 1 FROM dbo.Stores C WHERE C.ParentStoreId=S.StoreId AND C.IsActive=1)""",
                (item_code,store_id))
            row=cur.fetchone()
            if row is None:
                raise KeyError("الصنف أو المخزن الطرفي غير موجود أو غير نشط.")
            iid,code,name,unit,store_name,balance=row
            # SUM signed values in SQL before subtraction. SQL Server DECIMAL(38,s)
            # subtraction can lose scale, so never subtract two SUM results in SQL.
            cur.execute("""WITH Activity AS (
                SELECT L.BaseQuantity Qty,L.LineTaxableBase Revenue,L.LineCogsBase Cost,
                       CASE WHEN L.VatSnapshotRecorded=1 AND L.LineTaxableBase IS NOT NULL
                                  AND L.LineCogsBase IS NOT NULL AND L.LineCogsBase>0 THEN 0 ELSE 1 END Missing,
                       H.InvoiceDate SaleDate,1 SaleLine
                FROM dbo.SalesInvoiceLines L JOIN dbo.SalesInvoices H ON H.InvoiceId=L.InvoiceId
                WHERE L.ItemId=? AND H.StoreId=? AND H.Status=N'POSTED' AND H.InvoiceDate BETWEEN ? AND ?
                UNION ALL
                SELECT -R.BaseQuantity,-R.LineTaxableBase,-R.LineCogsReversedBase,
                       CASE WHEN O.VatSnapshotRecorded=1 AND R.LineTaxableBase IS NOT NULL
                                  AND R.LineCogsReversedBase IS NOT NULL AND R.LineCogsReversedBase>0 THEN 0 ELSE 1 END,
                       CAST(NULL AS DATE),0
                FROM dbo.SalesReturnLines R JOIN dbo.SalesReturns H ON H.ReturnId=R.ReturnId
                JOIN dbo.SalesInvoiceLines O ON O.LineId=R.OriginalLineId
                WHERE R.ItemId=? AND H.StoreId=? AND H.Status=N'POSTED' AND H.ReturnDate BETWEEN ? AND ?
            )
            SELECT COUNT_BIG(*),SUM(CAST(SaleLine AS BIGINT)),SUM(Qty),SUM(Revenue),SUM(Cost),
                   SUM(CAST(Missing AS BIGINT)),MAX(SaleDate) FROM Activity""",
                (iid,store_id,start,end,iid,store_id,start,end))
            count,sales,net_qty,revenue,cost,missing,last_sale=cur.fetchone()
        finally:
            finish_sql_cursor(cur)
    with localcontext() as ctx:
        ctx.prec=48
        if not count:
            sales=0
            net_qty=revenue=cost=ZERO
            missing=0
        balance_status="NOT_RECORDED" if balance is None else ("NEGATIVE_REVIEW" if balance<0 else
                       ("ZERO" if balance==0 else ("BELOW_MINIMUM" if minimum is not None and balance<minimum else "OBSERVED")))
        recommendation=None
        if balance is not None and balance>=0 and minimum is not None and target is not None and balance<minimum:
            recommendation=target-balance
        profit=None if missing else revenue-cost
        return {"item_id":int(iid),"item_code":str(code),"item_name":str(name),"unit_name":str(unit),
                "store_id":store_id,"store_name":str(store_name),"generated_at":datetime.now(timezone.utc).isoformat(),
                "date_from":start.isoformat(),"date_to":end.isoformat(),
                "stock_quantity":exact(balance),"stock_status":balance_status,
                "minimum":exact(minimum),"target":exact(target),"suggested_order_quantity":exact(recommendation),
                "suggestion_basis":"USER_SUPPLIED_TARGET_MINUS_RECORDED_STOCK_NO_RESERVATIONS_OR_INBOUND",
                "sale_lines":int(sales or 0),"net_sold_quantity":exact(net_qty),
                "last_sale_in_period":last_sale.isoformat() if last_sale else None,
                "movement_status":"SALE_OBSERVED" if sales else "NO_SALE_OBSERVED_IN_SELECTED_PERIOD",
                "profit_status":"REVIEW_REQUIRED" if missing else ("NO_ACTIVITY" if not count else "RECORDED_DOCUMENTS_ONLY"),
                "missing_cost_or_tax_evidence_lines":int(missing),
                "net_sales_excluding_tax":exact(revenue) if not missing else None,
                "net_cogs":exact(cost) if not missing else None,"gross_profit":exact(profit),
                "expiry_status":"NOT_TRACKED","basis":"CURRENT_POSTED_DOCUMENTS_BY_DOCUMENT_DATE_NOT_AS_OF",
                "historical_coverage_verified":False,"posting":False}
