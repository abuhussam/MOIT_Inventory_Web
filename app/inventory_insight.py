"""Read-only, explicitly scoped stock and product intelligence (G3 pilot).

No assumed opening stock, reservations, lead time, lot dates or automatic PO.
Current posted documents by document date, not as-of ledger reconstruction.
Return cost and taxable revenue come from persisted historical line snapshots.
"""
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from .posting_transaction import finish_sql_cursor, PostingConflict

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

def _scope(cur, item_code, store_id):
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
    return row

def _rule(row):
    if row is None:
        return None
    return {"minimum":exact(row[0]),"target":exact(row[1]),"enabled":bool(row[2]),"revision":int(row[3])}

def save_rule(store,item_code,store_id,minimum,target,enabled,revision,actor):
    lo,hi=quantity_input(minimum),quantity_input(target)
    if lo is None or hi is None or hi<lo:
        raise ValueError("حدد حد الطلب والهدف، على ألا يقل الهدف عن الحد.")
    # One small configuration transaction, no financial posting lock or GL.
    with store._connect() as conn:
        cur=conn.cursor()
        try:
            iid=_scope(cur,item_code,store_id)[0]
            cur.execute("""SELECT MinimumQty,TargetQty,IsEnabled,Revision
              FROM dbo.InventoryReorderRules WITH(UPDLOCK,HOLDLOCK)
              WHERE StoreId=? AND ItemId=?""",(store_id,iid))
            old=cur.fetchone()
            current=int(old[3]) if old else 0
            if current!=revision:
                raise PostingConflict("تغير إعداد الصنف؛ أعد التحليل قبل الحفظ.")
            if old and (old[0],old[1],bool(old[2]))==(lo,hi,enabled):
                result=_rule(old)
            else:
                if old:
                    cur.execute("""UPDATE dbo.InventoryReorderRules SET MinimumQty=?,TargetQty=?,
                         IsEnabled=?,Revision=Revision+1,UpdatedBy=?,UpdatedAt=SYSUTCDATETIME()
                         WHERE StoreId=? AND ItemId=? AND Revision=?""",
                         (lo,hi,enabled,actor,store_id,iid,revision))
                    if cur.rowcount!=1:
                        raise PostingConflict("تغير إعداد الصنف.")
                else:
                    cur.execute("""INSERT dbo.InventoryReorderRules
                      (StoreId,ItemId,MinimumQty,TargetQty,IsEnabled,Revision,UpdatedBy)
                      VALUES(?,?,?,?,?,1,?)""",(store_id,iid,lo,hi,enabled,actor))
                result={"minimum":exact(lo),"target":exact(hi),"enabled":enabled,"revision":current+1}
        finally:
            finish_sql_cursor(cur)
        if result["revision"]!=current:
            store.write_audit_log("InventoryReorderRules",iid,"EDIT" if old else "ADD",
               f"Store={store_id}; before={_rule(old)}; after={result}",actor,conn=conn)
        conn.commit()
        return result

def reorder_alerts(store,store_id,after_item_id=0,limit=50):
    # Bounded keyset page, only configured active item/store pairs. No Cartesian
    # catalogue expansion and no inference of zero from missing stock rows.
    with store._connect() as conn:
        cur=conn.cursor()
        try:
            cur.execute("""SELECT TOP (?) R.ItemId,I.ItemCode,I.ItemName,U.UnitName,
              B.Quantity,R.MinimumQty,R.TargetQty
              FROM dbo.InventoryReorderRules R
              JOIN dbo.Items I ON I.ItemId=R.ItemId AND I.IsActive=1
              JOIN dbo.Units U ON U.UnitId=I.UnitId
              JOIN dbo.Stores S ON S.StoreId=R.StoreId AND S.IsActive=1
              LEFT JOIN dbo.StockBalances B ON B.StoreId=R.StoreId AND B.ItemId=R.ItemId
              WHERE R.StoreId=? AND R.ItemId>? AND R.IsEnabled=1
                AND NOT EXISTS(SELECT 1 FROM dbo.Stores C WHERE C.ParentStoreId=S.StoreId AND C.IsActive=1)
                AND (B.Quantity IS NULL OR B.Quantity<=0 OR B.Quantity<R.MinimumQty)
              ORDER BY R.ItemId""",(limit+1,store_id,after_item_id))
            data=cur.fetchall()
        finally:
            finish_sql_cursor(cur)
    rows=[]
    for iid,code,name,unit,stock,lo,hi in data[:limit]:
        status="NOT_RECORDED" if stock is None else "NEGATIVE_REVIEW" if stock<0 else "ZERO" if stock==0 else "BELOW_MINIMUM"
        rows.append({"item_id":iid,"item_code":code,"item_name":name,"unit_name":unit,
                     "stock_quantity":exact(stock),"minimum":exact(lo),"target":exact(hi),
                     "stock_status":status,"suggested_order_quantity":exact(hi-stock if stock is not None and 0<=stock<lo else None)})
    return {"items":rows,"next_after_item_id":rows[-1]["item_id"] if len(data)>limit else None,
            "scope":"CONFIGURED_ENABLED_RULES_ONLY","store_id":store_id,"posting":False,
            "generated_at":datetime.now(timezone.utc).isoformat()}

def insight(store, item_code, store_id, start, end, minimum=None, target=None):
    minimum,target=quantity_input(minimum),quantity_input(target)
    if target is not None and (minimum is None or target<minimum):
        raise ValueError("الكمية المستهدفة تتطلب حد طلب وألا تقل عنه.")
    if start>end or end>date.today() or (end-start).days>366:
        raise ValueError("حدد فترة صحيحة لا تتجاوز 367 يوماً وتنتهي اليوم أو قبله.")
    with store._connect() as conn:
        cur=conn.cursor()
        try:
            iid,code,name,unit,store_name,balance=_scope(cur,item_code,store_id)
            cur.execute("SELECT MinimumQty,TargetQty,IsEnabled,Revision FROM dbo.InventoryReorderRules WHERE StoreId=? AND ItemId=?",(store_id,iid))
            saved=_rule(cur.fetchone())
            threshold_source="REQUEST" if minimum is not None else "NOT_CONFIGURED"
            if minimum is None and target is None and saved and saved["enabled"]:
                minimum,target=Decimal(saved["minimum"]),Decimal(saved["target"])
                threshold_source="SAVED"
            # SUM signed values in SQL before subtraction. SQL Server DECIMAL(38,s)
            # subtraction can lose scale, so never subtract two SUM results in SQL.
            cur.execute("""WITH Activity AS (
                SELECT L.BaseQuantity Qty,L.LineTaxableBase Revenue,L.LineCogsBase Cost,
                       CASE WHEN L.VatSnapshotRecorded=1 AND L.LineTaxableBase IS NOT NULL
                                  AND L.LineCogsBase IS NOT NULL AND L.LineCogsBase>0 THEN 0 ELSE 1 END Missing,
                       H.InvoiceDate SaleDate,1 SaleLine,L.BaseQuantity GrossSaleQty
                FROM dbo.SalesInvoiceLines L JOIN dbo.SalesInvoices H ON H.InvoiceId=L.InvoiceId
                WHERE L.ItemId=? AND H.StoreId=? AND H.Status=N'POSTED' AND H.InvoiceDate BETWEEN ? AND ?
                UNION ALL
                SELECT -R.BaseQuantity,-R.LineTaxableBase,-R.LineCogsReversedBase,
                       CASE WHEN O.VatSnapshotRecorded=1 AND R.LineTaxableBase IS NOT NULL
                                  AND R.LineCogsReversedBase IS NOT NULL AND R.LineCogsReversedBase>0 THEN 0 ELSE 1 END,
                       CAST(NULL AS DATE),0,CAST(0 AS DECIMAL(18,4))
                FROM dbo.SalesReturnLines R JOIN dbo.SalesReturns H ON H.ReturnId=R.ReturnId
                JOIN dbo.SalesInvoiceLines O ON O.LineId=R.OriginalLineId
                WHERE R.ItemId=? AND H.StoreId=? AND H.Status=N'POSTED' AND H.ReturnDate BETWEEN ? AND ?
            )
            SELECT COUNT_BIG(*),SUM(CAST(SaleLine AS BIGINT)),SUM(Qty),SUM(Revenue),SUM(Cost),
                   SUM(CAST(Missing AS BIGINT)),MAX(SaleDate),SUM(GrossSaleQty) FROM Activity""",
                (iid,store_id,start,end,iid,store_id,start,end))
            count,sales,net_qty,revenue,cost,missing,last_sale,gross_sold=cur.fetchone()
        finally:
            finish_sql_cursor(cur)
    with localcontext() as ctx:
        ctx.prec=48
        if not count:
            sales=0
            net_qty=revenue=cost=gross_sold=ZERO
            missing=0
        balance_status="NOT_RECORDED" if balance is None else ("NEGATIVE_REVIEW" if balance<0 else
                       ("ZERO" if balance==0 else ("BELOW_MINIMUM" if minimum is not None and balance<minimum else "OBSERVED")))
        recommendation=None
        if balance is not None and balance>=0 and minimum is not None and target is not None and balance<minimum:
            recommendation=target-balance
        profit=None if missing else revenue-cost
        days=Decimal((end-start).days+1)
        daily=(gross_sold/days).quantize(Decimal("0.0001"))
        # Sales velocity is observed, not a demand forecast or historical turnover.
        cover=(balance*days/gross_sold).quantize(Decimal("0.01")) if balance is not None and balance>=0 and gross_sold>0 else None
        return {"item_id":int(iid),"item_code":str(code),"item_name":str(name),"unit_name":str(unit),
                "store_id":store_id,"store_name":str(store_name),"generated_at":datetime.now(timezone.utc).isoformat(),
                "date_from":start.isoformat(),"date_to":end.isoformat(),
                "stock_quantity":exact(balance),"stock_status":balance_status,
                "minimum":exact(minimum),"target":exact(target),"suggested_order_quantity":exact(recommendation),
                "threshold_source":threshold_source,"saved_rule":saved,
                "suggestion_basis":"TARGET_MINUS_RECORDED_STOCK_NO_RESERVATIONS_OR_INBOUND",
                "sale_lines":int(sales or 0),"net_sold_quantity":exact(net_qty),
                "gross_sold_quantity":exact(gross_sold),"observed_daily_sales":exact(daily),"indicative_stock_cover_days":exact(cover),
                "velocity_basis":"GROSS_POSTED_SALE_QUANTITY_PER_CALENDAR_DAY",
                "last_sale_in_period":last_sale.isoformat() if last_sale else None,
                "movement_status":"SALE_OBSERVED" if sales else "NO_SALE_OBSERVED_IN_SELECTED_PERIOD",
                "profit_status":"REVIEW_REQUIRED" if missing else ("NO_ACTIVITY" if not count else "RECORDED_DOCUMENTS_ONLY"),
                "missing_cost_or_tax_evidence_lines":int(missing),
                "net_sales_excluding_tax":exact(revenue) if not missing else None,
                "net_cogs":exact(cost) if not missing else None,"gross_profit":exact(profit),
                "expiry_status":"NOT_TRACKED","basis":"CURRENT_POSTED_DOCUMENTS_BY_DOCUMENT_DATE_NOT_AS_OF",
                "historical_coverage_verified":False,"posting":False}

def portfolio(store,store_id,start,end,mode,limit=50):
    """Bounded observed sales ranking, not accounting-period historical valuation.
    Fast: number of posted sales lines (comparable across units, not unique invoices).
    Idle: positive recorded stock, no posted sale in interval; not certified dead stock.
    Profit: persisted tax and cost evidence only, with deterministic tie break.
    """
    if start>end or end>date.today() or (end-start).days>366:
        raise ValueError("حدد فترة صحيحة لا تتجاوز 367 يوماً.")
    filters={"profit":"A.N>0 AND A.Missing=0",
             "fast":"A.SaleLines>0",
             "idle":"B.Quantity>0 AND COALESCE(A.SaleLines,0)=0"}
    orders={"profit":"A.Profit DESC,I.ItemId","fast":"A.SaleLines DESC,I.ItemId","idle":"I.ItemId"}
    if mode not in filters:raise ValueError("نوع التحليل غير صالح.")
    with store._connect() as conn:
        cur=conn.cursor()
        try:
            cur.execute("""WITH Events AS (
             SELECT L.ItemId,L.BaseQuantity Qty,CAST(L.LineTaxableBase AS DECIMAL(28,4)) Revenue,
              CAST(L.LineCogsBase AS DECIMAL(28,4)) Cost,
              CASE WHEN L.VatSnapshotRecorded=1 AND L.LineTaxableBase IS NOT NULL
                   AND L.LineCogsBase>0 THEN 0 ELSE 1 END Missing,1 SaleLine
             FROM dbo.SalesInvoiceLines L JOIN dbo.SalesInvoices H ON H.InvoiceId=L.InvoiceId
             WHERE H.StoreId=? AND H.Status=N'POSTED' AND H.InvoiceDate BETWEEN ? AND ?
             UNION ALL
             SELECT R.ItemId,-R.BaseQuantity,-CAST(R.LineTaxableBase AS DECIMAL(28,4)),
              -CAST(R.LineCogsReversedBase AS DECIMAL(28,4)),
              CASE WHEN O.VatSnapshotRecorded=1 AND R.LineTaxableBase IS NOT NULL
                   AND R.LineCogsReversedBase>0 THEN 0 ELSE 1 END,0
             FROM dbo.SalesReturnLines R JOIN dbo.SalesReturns H ON H.ReturnId=R.ReturnId
             JOIN dbo.SalesInvoiceLines O ON O.LineId=R.OriginalLineId
             WHERE H.StoreId=? AND H.Status=N'POSTED' AND H.ReturnDate BETWEEN ? AND ?
             ), Activity AS (
             SELECT ItemId,COUNT_BIG(*) N,SUM(CAST(Missing AS BIGINT)) Missing,
              SUM(CAST(SaleLine AS BIGINT)) SaleLines,SUM(Qty) NetQty,
              SUM(Revenue) Revenue,SUM(Cost) Cost,SUM(Revenue-Cost) Profit
             FROM Events GROUP BY ItemId
             )
             SELECT TOP (?) I.ItemId,I.ItemCode,I.ItemName,U.UnitName,B.Quantity,
              COALESCE(A.SaleLines,0),A.NetQty,A.Revenue,A.Cost,A.Profit,COALESCE(A.Missing,0),COALESCE(A.N,0)
             FROM dbo.Items I JOIN dbo.Units U ON U.UnitId=I.UnitId
             LEFT JOIN dbo.StockBalances B ON B.ItemId=I.ItemId AND B.StoreId=?
             LEFT JOIN Activity A ON A.ItemId=I.ItemId
             WHERE I.IsActive=1 AND """+filters[mode]+" ORDER BY "+orders[mode],
             (store_id,start,end,store_id,start,end,limit+1,store_id))
            data=cur.fetchall()
        finally:finish_sql_cursor(cur)
    return {"mode":mode,"store_id":store_id,"date_from":start.isoformat(),"date_to":end.isoformat(),
      "basis":"CURRENT_POSTED_DOCUMENTS_AND_CURRENT_STOCK","historical_coverage_verified":False,
      "truncated":len(data)>limit,"posting":False,
      "items":[{"item_id":i,"item_code":c,"item_name":n,"unit_name":u,"stock_quantity":exact(q),
                "sale_lines":int(s),"net_sold_quantity":exact(net if count else ZERO),
                "net_sales_excluding_tax":exact(revenue if count else ZERO) if not missing else None,
                "net_cogs":exact(cost if count else ZERO) if not missing else None,
                "gross_profit":exact(profit if count else ZERO) if not missing else None,
                "profit_status":"REVIEW_REQUIRED" if missing else "RECORDED_DOCUMENTS_ONLY" if count else "NO_ACTIVITY"}
               for i,c,n,u,q,s,net,revenue,cost,profit,missing,count in data[:limit]]}

def ledger_turnover(store,start,end):
    """Company-wide GL valuation, by current configured inventory/COGS accounts.
    Opening: posted and reversed original entries before start; closing: all
    such entries through end. Period COGS excludes fiscal closing and its reversal.
    Not item/store historical WAC; no missing opening evidence assumed zero.
    """
    if start>end or end>date.today() or (end-start).days>366:
        raise ValueError("حدد فترة صحيحة لا تتجاوز 367 يوماً.")
    from .posting_transaction import transaction
    with transaction(store) as conn:
        cur=conn.cursor()
        try:
            cur.execute("""SELECT S.SettingKey,S.AccountId FROM dbo.AccountingSettings S
              WHERE S.SettingKey IN(N'INVENTORY_ASSET',N'COGS')""")
            settings=dict(cur.fetchall())
            inv=settings.get("INVENTORY_ASSET");cogs=settings.get("COGS")
            if not inv or not cogs or inv==cogs:raise ValueError("راجع حسابات المخزون وتكلفة المبيعات أولاً.")
            cur.execute("""SELECT COUNT_BIG(CASE WHEN L.AccountId=? AND H.JournalDate<? THEN 1 END),
                COUNT_BIG(CASE WHEN L.AccountId=? THEN 1 END),
                SUM(CASE WHEN L.AccountId=? AND H.JournalDate<? THEN L.DebitBase END),
                SUM(CASE WHEN L.AccountId=? AND H.JournalDate<? THEN L.CreditBase END),
                SUM(CASE WHEN L.AccountId=? THEN L.DebitBase END),
                SUM(CASE WHEN L.AccountId=? THEN L.CreditBase END),
                COUNT_BIG(CASE WHEN L.AccountId=? AND H.JournalDate>=? AND
                 COALESCE(H.SourceModule,N'')<>N'YEAR_CLOSE' AND
                 COALESCE(O.SourceModule,N'')<>N'YEAR_CLOSE' THEN 1 END),
                SUM(CASE WHEN L.AccountId=? AND H.JournalDate>=? AND
                 COALESCE(H.SourceModule,N'')<>N'YEAR_CLOSE' AND
                 COALESCE(O.SourceModule,N'')<>N'YEAR_CLOSE' THEN L.DebitBase END),
                SUM(CASE WHEN L.AccountId=? AND H.JournalDate>=? AND
                 COALESCE(H.SourceModule,N'')<>N'YEAR_CLOSE' AND
                 COALESCE(O.SourceModule,N'')<>N'YEAR_CLOSE' THEN L.CreditBase END)
              FROM dbo.JournalLines L JOIN dbo.JournalHeaders H ON H.JournalId=L.JournalId
              LEFT JOIN dbo.JournalHeaders O ON H.SourceModule=N'REVERSAL' AND O.JournalId=H.SourceRefId
              WHERE H.Status IN(N'POSTED',N'REVERSED') AND H.JournalDate<=? AND L.AccountId IN(?,?)""",
              (inv,start,inv,inv,start,inv,start,inv,inv,cogs,start,cogs,start,cogs,start,end,inv,cogs))
            opening_rows,closing_rows,od,oc,cd,cc,cost_rows,kd,kc=cur.fetchone()
        finally:finish_sql_cursor(cur)
    with localcontext() as ctx:
        ctx.prec=48
        opening=od-oc if opening_rows else None
        closing=cd-cc if closing_rows else None
        net_cost=kd-kc if cost_rows else None
        avg=ratio=None
        if opening is None or closing is None or net_cost is None:
            status="INSUFFICIENT_RECORDED_HISTORY"
        elif opening<0 or closing<0 or net_cost<0:
            status="REVIEW_NEGATIVE_BALANCE_OR_COST"
        else:
            avg=(opening+closing)/Decimal(2)
            if avg<=0:status="ZERO_AVERAGE"
            else:
                ratio=(net_cost/avg).quantize(Decimal("0.000001"))
                status="RECORDED_LEDGER_ONLY"
        return {"scope":"COMPANY_WIDE","date_from":start.isoformat(),"date_to":end.isoformat(),
            "inventory_account_id":inv,"cogs_account_id":cogs,"opening_inventory_base":exact(opening),
            "closing_inventory_base":exact(closing),"average_inventory_base":exact(avg),
            "period_cogs_base":exact(net_cost),"turnover_times":exact(ratio),"status":status,
            "opening_evidence_lines":int(opening_rows),"closing_evidence_lines":int(closing_rows),
            "cogs_evidence_lines":int(cost_rows),"basis":"GL_CURRENT_ACCOUNT_MAPPING_OPENING_CLOSING_AVERAGE_EXCLUDES_YEAR_CLOSE",
            "historical_coverage_verified":False,"posting":False}
