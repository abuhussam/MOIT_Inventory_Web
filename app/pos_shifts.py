"""Transactional shift cash-control primitives.

Scope authorization must be enforced by the calling API. No automatic cash
adjustment, bank confirmation, or reopening. Physical counts are declarations.
"""
from datetime import datetime, timezone
from decimal import Decimal
from .pos_payments import amount, cash_reconciliation
from .amounts import decimal_value, quant
from .pos_drafts import _uuid
from .posting_transaction import transaction, finish_sql_cursor, PostingConflict
from .validators import validate_iso_date

FIELDS=("owner_id","branch_id","store_id","cash_box_id","account_id","currency_id",
        "device_label","business_date","opened_at","opening_count","opening_gl","status",
        "closed_at","close_request_id","closing_gl","expected_cash","counted_cash",
        "difference","difference_reason","closed_by")
SQL_FIELDS="""OwnerId,BranchId,StoreId,CashBoxId,AccountId,CurrencyId,DeviceLabel,
              BusinessDate,OpenedAt,OpeningCount,OpeningGL,Status,ClosedAt,
              CONVERT(VARCHAR(36),CloseRequestId),ClosingGL,ExpectedCash,CountedCash,
              Difference,DifferenceReason,ClosedBy"""


def _read(unit,sid,owner):
    if isinstance(unit,dict):
        row=unit.setdefault("pos_shifts",{}).get(sid)
        return dict(row) if row and row["owner_id"]==owner else None
    cur=unit.cursor()
    cur.execute("SELECT "+SQL_FIELDS+" FROM dbo.PosShifts WITH(UPDLOCK,HOLDLOCK) WHERE ShiftId=? AND OwnerId=?",(sid,owner))
    row=cur.fetchone()
    finish_sql_cursor(cur)
    return dict(zip(FIELDS,row)) if row else None


def _scope(store,unit,branch,location,box):
    if isinstance(unit,dict):
        cash=next((b for b in store.cash_boxes if b["cash_box_id"]==box and b["is_active"] and b["branch_id"]==branch),None)
        if not cash or not any(b["branch_id"]==branch and b["is_active"] for b in store.branches) or (branch,location) not in store.branch_stores:
            raise ValueError("نطاق الفرع والمخزن والصندوق غير صالح.")
        if not any(s["store_id"]==location and s["is_active"] for s in store.stores) or any(s.get("parent_store_id")==location for s in store.stores):
            raise ValueError("المخزن ليس مخزناً طرفياً نشطاً.")
        account= int(cash["account_id"]); currency=int(cash["currency_id"])
        if not any(c["currency_id"]==currency and c.get("is_active",True) for c in store.currencies):
            raise ValueError("عملة الصندوق غير نشطة.")
        if sum(b["account_id"]==account for b in store.cash_boxes)!=1 or any(b["account_id"]==account for b in store.bank_accounts):
            raise ValueError("حساب الصندوق مشترك؛ لا يمكن إجراء مطابقة مستقلة.")
        if not any(a["account_id"]==account and a["is_active"] and a["is_posting"] for a in store.chart_of_accounts):
            raise ValueError("حساب الصندوق غير صالح.")
        return account,currency
    cur=unit.cursor()
    cur.execute("""SELECT B.AccountId,B.CurrencyId FROM dbo.CashBoxes B
          JOIN dbo.Branches BR ON BR.BranchId=B.BranchId AND BR.IsActive=1
          JOIN dbo.BranchStores BS ON BS.BranchId=BR.BranchId AND BS.StoreId=?
          JOIN dbo.Stores S ON S.StoreId=BS.StoreId AND S.IsActive=1
          JOIN dbo.ChartOfAccounts A ON A.AccountId=B.AccountId AND A.IsActive=1 AND A.IsPosting=1
          JOIN dbo.Currencies C ON C.CurrencyId=B.CurrencyId AND C.IsActive=1
          WHERE B.CashBoxId=? AND B.BranchId=? AND B.IsActive=1
          AND NOT EXISTS(SELECT 1 FROM dbo.Stores X WHERE X.ParentStoreId=S.StoreId)
          AND NOT EXISTS(SELECT 1 FROM dbo.CashBoxes X WHERE X.AccountId=B.AccountId AND X.CashBoxId<>B.CashBoxId)
          AND NOT EXISTS(SELECT 1 FROM dbo.BankAccounts X WHERE X.AccountId=B.AccountId)""",(location,box,branch))
    row=cur.fetchone()
    finish_sql_cursor(cur)
    if not row:
        raise ValueError("نطاق الصندوق أو المخزن غير صالح، أو حساب الصندوق مشترك.")
    return int(row[0]),int(row[1])


def _balance(store,unit,account,branch,currency):
    """Only posted/reversed ledger lines, including non-POS receipts/payments.
    Reject shared ledger scope instead of misallocating amounts.
    """
    if isinstance(unit,dict):
        headers={j["journal_id"]:j for j in store.journal_headers if j["status"] in ("POSTED","REVERSED")}
        value=Decimal(0)
        for l in store.journal_lines:
            h=headers.get(l["journal_id"])
            if h is None or l["account_id"]!=account:
                continue
            if h["branch_id"]!=branch or l["currency_id"]!=currency:
                raise ValueError("حساب الصندوق يتضمن حركات خارج نطاق الوردية.")
            value+=decimal_value(l["debit_foreign"])-decimal_value(l["credit_foreign"])
        return quant(value)
    cur=unit.cursor()
    cur.execute("""SELECT COALESCE(SUM(L.DebitForeign-L.CreditForeign),0),
            COALESCE(SUM(CASE WHEN H.BranchId<>? OR L.CurrencyId<>? THEN CAST(1 AS BIGINT) ELSE CAST(0 AS BIGINT) END),0)
          FROM dbo.JournalLines L JOIN dbo.JournalHeaders H ON H.JournalId=L.JournalId
          WHERE L.AccountId=? AND H.Status IN (N'POSTED',N'REVERSED')""",(branch,currency,account))
    row=cur.fetchone()
    finish_sql_cursor(cur)
    if row[1]:
        raise ValueError("حساب الصندوق يتضمن حركات خارج نطاق الوردية.")
    return quant(row[0])


def _public(sid,row):
    return {"shift_id":sid,**{k:(str(v) if isinstance(v,Decimal) else v) for k,v in row.items()}}


def open_shift(store,shift_id,owner,branch,location,box,opening_count,business_date,device_label):
    sid=_uuid(shift_id)
    owner,branch,location,box=map(int,(owner,branch,location,box))
    if min(owner,branch,location,box)<=0:
        raise ValueError("هوية الوردية غير صالحة.")
    count=amount(opening_count)
    date=validate_iso_date(business_date,"تاريخ العمل")
    device=str(device_label or "").strip()
    if not 1<=len(device)<=80:
        raise ValueError("اسم جهاز الكاشير مطلوب.")
    with transaction(store) as unit:
        old=_read(unit,sid,owner)
        if old:
            if (old["branch_id"],old["store_id"],old["cash_box_id"],old["opening_count"],str(old["business_date"]),old["device_label"])!=(branch,location,box,count,date,device):
                raise PostingConflict("معرف الوردية مستخدم ببيانات مختلفة.")
            return _public(sid,old)
        account,currency=_scope(store,unit,branch,location,box)
        if isinstance(unit,dict):
            shifts=unit.setdefault("pos_shifts",{})
            if sid in shifts or any(r["status"]=="OPEN" and (r["owner_id"]==owner or r["account_id"]==account) for r in shifts.values()):
                raise PostingConflict("توجد وردية مفتوحة لنفس المستخدم أو الصندوق.")
        else:
            cur=unit.cursor()
            cur.execute("SELECT TOP(1) ShiftId FROM dbo.PosShifts WITH(UPDLOCK,HOLDLOCK) WHERE ShiftId=? OR (Status=N'OPEN' AND (OwnerId=? OR AccountId=?))",(sid,owner,account))
            exists=cur.fetchone()
            finish_sql_cursor(cur)
            if exists:
                raise PostingConflict("توجد وردية مفتوحة لنفس المستخدم أو الصندوق.")
        gl=_balance(store,unit,account,branch,currency)
        if isinstance(unit,dict):
            row=dict.fromkeys(FIELDS)
            row.update(owner_id=owner,branch_id=branch,store_id=location,cash_box_id=box,
                       account_id=account,currency_id=currency,device_label=device,business_date=date,
                       opened_at=datetime.now(timezone.utc).isoformat(),opening_count=count,opening_gl=gl,status="OPEN")
            shifts[sid]=row
        else:
            cur=unit.cursor()
            cur.execute("""INSERT dbo.PosShifts(ShiftId,OwnerId,BranchId,StoreId,CashBoxId,AccountId,CurrencyId,
                           DeviceLabel,BusinessDate,OpeningCount,OpeningGL,Status)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,N'OPEN')""",
                        (sid,owner,branch,location,box,account,currency,device,date,count,gl))
            finish_sql_cursor(cur)
            row=_read(unit,sid,owner)
        store.write_audit_log("PosShifts",None,"ADD","فتح وردية بصندوق محدد",owner,conn=unit)
        return _public(sid,row)


def require_owned(store,unit,shift_id,owner):
    """Recovery can read a closed shift, but never use it to post."""
    row=_read(unit,_uuid(shift_id),int(owner))
    if not row:
        raise PostingConflict("الوردية غير موجودة أو لا تخص المستخدم.")
    return row


def require_open(store,unit,shift_id,owner):
    sid=_uuid(shift_id)
    row=_read(unit,sid,int(owner))
    if not row or row["status"]!="OPEN":
        raise PostingConflict("الوردية غير مفتوحة أو لا تخص المستخدم.")
    if _scope(store,unit,row["branch_id"],row["store_id"],row["cash_box_id"])!=(row["account_id"],row["currency_id"]):
        raise PostingConflict("تغير تعريف الصندوق منذ فتح الوردية.")
    return row


def close_shift(store,shift_id,owner,request_id,counted,reason="",*,can_close_difference=False):
    sid,rid,owner=_uuid(shift_id),_uuid(request_id),int(owner)
    count=amount(counted)
    reason=str(reason or "").strip()
    if len(reason)>400:
        raise ValueError("سبب الفرق طويل.")
    with transaction(store) as unit:
        row=_read(unit,sid,owner)
        if not row:
            raise KeyError("الوردية غير موجودة.")
        if row["status"]=="CLOSED":
            if str(row["close_request_id"]).lower()!=rid or row["counted_cash"]!=count or row["difference_reason"]!=reason:
                raise PostingConflict("الوردية مغلقة ولا يمكن تغيير دليل الإغلاق.")
            return _public(sid,row)
        row=require_open(store,unit,sid,owner)
        if isinstance(unit,dict):
            outstanding=any(d.get("shift_id")==sid and d["status"] in ("SUSPENDED","CLAIMED") for d in unit.get("pos_drafts",{}).values())
        else:
            cur=unit.cursor()
            cur.execute("SELECT TOP(1) DraftId FROM dbo.PosDrafts WITH(UPDLOCK,HOLDLOCK) WHERE ShiftId=? AND Status IN(N'SUSPENDED',N'CLAIMED')",(sid,))
            outstanding=cur.fetchone()
            finish_sql_cursor(cur)
        if outstanding:
            raise PostingConflict("توجد مسودات معلقة أو مستأنفة في الوردية.")
        gl=_balance(store,unit,row["account_id"],row["branch_id"],row["currency_id"])
        result=cash_reconciliation(row["opening_count"],row["opening_gl"],gl,count)
        if result["difference"]!=0 and (not reason or not can_close_difference):
            raise ValueError("إغلاق وردية بفارق يتطلب سبباً وصلاحية.")
        if isinstance(unit,dict):
            row.update(status="CLOSED",closed_at=datetime.now(timezone.utc).isoformat(),close_request_id=rid,
                       closing_gl=gl,expected_cash=result["expected"],counted_cash=count,
                       difference=result["difference"],difference_reason=reason,closed_by=owner)
            unit["pos_shifts"][sid]=row
        else:
            cur=unit.cursor()
            cur.execute("""UPDATE dbo.PosShifts SET Status=N'CLOSED',ClosedAt=SYSUTCDATETIME(),CloseRequestId=?,
                            ClosingGL=?,ExpectedCash=?,CountedCash=?,Difference=?,DifferenceReason=?,ClosedBy=?
                            WHERE ShiftId=? AND OwnerId=? AND Status=N'OPEN'""",
                        (rid,gl,result["expected"],count,result["difference"],reason,owner,sid,owner))
            if cur.rowcount!=1:
                finish_sql_cursor(cur)
                raise PostingConflict("تم تغيير حالة الوردية.")
            finish_sql_cursor(cur)
            row=_read(unit,sid,owner)
        store.write_audit_log("PosShifts",None,"EDIT","إغلاق وردية وتسجيل الفرق دون قيد تسوية",owner,conn=unit)
        return _public(sid,row)

def current_shift(store,owner):
    owner=int(owner)
    with transaction(store) as unit:
        if isinstance(unit,dict):
            match=next(((sid,r) for sid,r in unit.get("pos_shifts",{}).items()
                        if r["owner_id"]==owner and r["status"]=="OPEN"),None)
            return _public(*match) if match else None
        cur=unit.cursor()
        cur.execute("SELECT CONVERT(VARCHAR(36),ShiftId) FROM dbo.PosShifts WHERE OwnerId=? AND Status=N'OPEN'",(owner,))
        row=cur.fetchone()
        finish_sql_cursor(cur)
        if not row:
            return None
        sid=str(row[0]).lower()
        return _public(sid,_read(unit,sid,owner))


def preview_close(store,shift_id,owner):
    with transaction(store) as unit:
        row=require_open(store,unit,shift_id,owner)
        gl=_balance(store,unit,row["account_id"],row["branch_id"],row["currency_id"])
        result=cash_reconciliation(row["opening_count"],row["opening_gl"],gl,"0")
        return {"expected_cash":str(result["expected"]),"ledger_delta":str(result["ledger_delta"]),
                "currency_id":row["currency_id"],"scope":"POSTED_GL_ACCOUNT_DELTA"}


def shift_report(store,shift_id,owner):
    """Separate immutable close evidence from today's document status.
    This report does not infer which historical cash movements occurred in a shift.
    """
    sid,owner=_uuid(shift_id),int(owner)
    with transaction(store) as unit:
        row=_read(unit,sid,owner)
        if not row:
            raise KeyError("الوردية غير موجودة.")
        if isinstance(unit,dict):
            links=unit.get("pos_shift_invoices",{})
            invoices=[i for i in store.sales_invoices if links.get(i["invoice_id"],{}).get("shift_id")==sid]
            facts=[(i["invoice_id"],i["payment_type"],i["status"],i["net_total_base"]) for i in invoices]
            payments=unit.get("pos_invoice_payments",{})
            totals={}
            for i in invoices:
                if i["status"]!="POSTED":
                    continue
                iid=i["invoice_id"]
                legs=payments.get(iid,[]) if i["payment_type"]=="MIXED" else [{"method":i["payment_type"],"amount_base":i["net_total_base"]}]
                for leg in legs:
                    method=leg["method"]
                    totals[method]=totals.get(method,Decimal(0))+decimal_value(leg["amount_base"])
            posted=sum(1 for i in invoices if i["status"]=="POSTED")
            cancelled=sum(1 for i in invoices if i["status"]=="CANCELLED")
            posted_ids={i["invoice_id"] for i in invoices if i["status"]=="POSTED"}
            returns=[r for r in store.sales_returns if r["original_invoice_id"] in posted_ids and r["status"]=="POSTED"]
            return_count=len(returns)
            return_total=sum((decimal_value(r["net_total_base"]) for r in returns),Decimal(0))
        else:
            cur=unit.cursor()
            cur.execute("""SELECT I.Status,COUNT_BIG(*) FROM dbo.PosShiftInvoices S
                 JOIN dbo.SalesInvoices I ON I.InvoiceId=S.InvoiceId
                 WHERE S.ShiftId=? GROUP BY I.Status""",(sid,))
            counts=dict(cur.fetchall())
            finish_sql_cursor(cur)
            posted=int(counts.get("POSTED",0));cancelled=int(counts.get("CANCELLED",0))
            cur=unit.cursor()
            cur.execute("""WITH Amounts AS (
                 SELECT P.Method,P.AmountBase FROM dbo.PosShiftInvoices S
                 JOIN dbo.SalesInvoices I ON I.InvoiceId=S.InvoiceId
                 JOIN dbo.PosInvoicePayments P ON P.InvoiceId=I.InvoiceId
                 WHERE S.ShiftId=? AND I.Status=N'POSTED' AND I.PaymentType=N'MIXED'
                 UNION ALL SELECT I.PaymentType,I.NetTotalBase FROM dbo.PosShiftInvoices S
                 JOIN dbo.SalesInvoices I ON I.InvoiceId=S.InvoiceId
                 WHERE S.ShiftId=? AND I.Status=N'POSTED' AND I.PaymentType<>N'MIXED')
                 SELECT Method,SUM(AmountBase) FROM Amounts GROUP BY Method""",(sid,sid))
            totals=dict(cur.fetchall())
            finish_sql_cursor(cur)
            cur=unit.cursor()
            cur.execute("""SELECT COUNT_BIG(*),COALESCE(SUM(R.NetTotalBase),0)
                 FROM dbo.PosShiftInvoices S JOIN dbo.SalesInvoices I ON I.InvoiceId=S.InvoiceId
                 JOIN dbo.SalesReturns R ON R.OriginalInvoiceId=I.InvoiceId
                 WHERE S.ShiftId=? AND I.Status=N'POSTED' AND R.Status=N'POSTED'""",(sid,))
            rr=cur.fetchone()
            finish_sql_cursor(cur)
            return_count=int(rr[0]);return_total=decimal_value(rr[1])
        cash=decimal_value(totals.get("CASH",0))
        bank=decimal_value(totals.get("BANK",0))
        credit=decimal_value(totals.get("CREDIT",0))
        return {"shift":_public(sid,row),"posted_count":posted,"cancelled_count":cancelled,
                "cash_sales_gross":str(cash),"bank_sales_gross":str(bank),"credit_sales_gross":str(credit),
                "gross_posted_sales":str(cash+bank+credit),
                "attributed_return_count":return_count,"attributed_return_total":str(return_total),
                "attributed_net_sales":str(cash+bank+credit-return_total),
                "return_scope":"CURRENT_POSTED_RETURNS_ATTRIBUTED_TO_ORIGINAL_SALE_SHIFT_NOT_REFUND_TIME",
                "scope":"CURRENT_STATUS_ORIGINAL_TENDER_BEFORE_RETURNS",
                "cash_close_scope":"IMMUTABLE_RECORDED_GL_DELTA" if row["status"]=="CLOSED" else "NOT_CLOSED",
                "bank_authorization":"NOT_VERIFIED"}


def list_shifts(store,owner):
    """Recent own shifts only; explicit 100 row limit, no PII of other cashiers."""
    owner=int(owner)
    with transaction(store) as unit:
        if isinstance(unit,dict):
            rows=[(sid,r) for sid,r in unit.get("pos_shifts",{}).items() if r["owner_id"]==owner]
            rows.sort(key=lambda r:str(r[1]["opened_at"]),reverse=True)
            return [_public(sid,r) for sid,r in rows[:100]]
        cur=unit.cursor()
        cur.execute("SELECT TOP(100) CONVERT(VARCHAR(36),ShiftId),"+SQL_FIELDS+
                    " FROM dbo.PosShifts WHERE OwnerId=? ORDER BY OpenedAt DESC,ShiftId",(owner,))
        rows=cur.fetchall()
        finish_sql_cursor(cur)
        return [_public(str(r[0]).lower(),dict(zip(FIELDS,r[1:]))) for r in rows]
