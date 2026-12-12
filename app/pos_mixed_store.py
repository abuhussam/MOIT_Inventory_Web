"""Mixed tender evidence within the existing invoice transaction (base currency only)."""
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from .amounts import decimal_value, legacy_exact_number
from .pos_payments import prepare_tenders
from .posting_transaction import active, finish_sql_cursor, PostingConflict

_shift = ContextVar("pos_sale_shift",default=None)


@contextmanager
def sale_scope(shift_id,shift):
    marker=_shift.set((shift_id,shift))
    try:
        yield
    finally:
        _shift.reset(marker)


def prepare(sales,data,customer,branch,store_id,currency,rate,net):
    ctx=_shift.get()
    if not ctx or not data.get("is_pos"):
        raise ValueError("الدفع المختلط يتطلب وردية معتمدة.")
    sid,shift=ctx
    if (branch,store_id,currency)!=(shift["branch_id"],shift["store_id"],shift["currency_id"]) or decimal_value(rate)!=1:
        raise ValueError("الدفع المختلط الحالي يدعم نطاق الوردية وعملتها الأساسية فقط.")
    if not any(c["currency_id"]==currency and c["is_base"] for c in sales.acct.list_currencies()):
        raise ValueError("الدفع المختلط الحالي يدعم العملة الأساسية فقط.")
    result=prepare_tenders(str(net),data.get("payments"),currency_id=currency,
                           exchange_rate="1",credit_allowed=True,cash_received=data.get("cash_received"))
    rows=result["allocations"]
    if len({r["method"] for r in rows})<2:
        raise ValueError("الدفع المختلط يتطلب طريقتين مختلفتين على الأقل.")
    accounts={a["account_id"] for a in sales.acct.list_accounts(include_inactive=False) if a["is_posting"]}
    boxes={b["cash_box_id"]:b for b in sales.treasury.list_cash_boxes(include_inactive=False)}
    banks={b["bank_account_id"]:b for b in sales.treasury.list_bank_accounts(include_inactive=False)}
    seen=set()
    for r in rows:
        target=r["target_id"]
        if r["method"]=="CREDIT":
            if target!=customer["customer_id"]:
                raise ValueError("طرف الآجل لا يطابق العميل.")
            account=int(customer["account_id"])
        else:
            source=(boxes if r["method"]=="CASH" else banks).get(target)
            if not source or source["branch_id"]!=branch or source["currency_id"]!=currency:
                raise ValueError("جهة التحصيل خارج نطاق الوردية أو غير نشطة.")
            if r["method"]=="CASH" and target!=shift["cash_box_id"]:
                raise ValueError("الصندوق لا يطابق الوردية.")
            account=int(source["account_id"])
            if r["method"]=="CASH" and account!=shift["account_id"]:
                raise ValueError("تغير حساب صندوق الوردية.")
        if account not in accounts or account in seen:
            raise ValueError("حساب تخصيص مكرر أو غير صالح.")
        seen.add(account)
        r["account_id"]=account
    return result


def persist(store,invoice_id,result=None):
    ctx=_shift.get()
    if not ctx:
        if result is not None:
            raise RuntimeError("Missing shift")
        return
    unit=active(store)
    if unit is None:
        raise RuntimeError("Missing financial transaction")
    sid,_=ctx
    rows=[] if result is None else result["allocations"]
    received=None if result is None else result["cash_received"]
    change=None if result is None else result["change"]
    if isinstance(unit,dict):
        unit.setdefault("pos_shift_invoices",{})[invoice_id]={"shift_id":sid,
              "cash_received":None if received is None else str(received),
              "cash_change":None if change is None else str(change)}
        unit.setdefault("pos_invoice_payments",{})[invoice_id]=[
              {**r,"amount_base":str(r["amount_base"]),"amount_foreign":str(r["amount_foreign"])} for r in rows]
        return
    cur=unit.cursor()
    cur.execute("INSERT dbo.PosShiftInvoices(InvoiceId,ShiftId,CashReceived,CashChange) VALUES(?,?,?,?)",
                (invoice_id,sid,received,change))
    finish_sql_cursor(cur)
    for r in rows:
        cur=unit.cursor()
        cur.execute("INSERT dbo.PosInvoicePayments(InvoiceId,Method,TargetId,AccountId,AmountBase) VALUES(?,?,?,?,?)",
                    (invoice_id,r["method"],r["target_id"],r["account_id"],r["amount_base"]))
        finish_sql_cursor(cur)


def evidence(store,invoice_id):
    from .db import DemoDataStore
    if isinstance(store,DemoDataStore):
        return [dict(r) for r in getattr(store,"pos_invoice_payments",{}).get(invoice_id,[])]
    with store._connect() as conn:
        cur=conn.cursor()
        cur.execute("SELECT Method,TargetId,AccountId,AmountBase FROM dbo.PosInvoicePayments WHERE InvoiceId=? ORDER BY Method,TargetId",(invoice_id,))
        rows=cur.fetchall()
        finish_sql_cursor(cur)
        return [{"method":r[0],"target_id":int(r[1]),"account_id":int(r[2]),"amount_base":str(r[3]),"amount_foreign":str(r[3])} for r in rows]


def receipt_evidence(store,invoice_id):
    """Return recorded tender evidence; missing is unknown, never zero."""
    from .db import DemoDataStore
    if isinstance(store,DemoDataStore):
        row=getattr(store,"pos_shift_invoices",{}).get(invoice_id)
        if not row:
            return None
        shift=getattr(store,"pos_shifts",{}).get(row["shift_id"],{})
        return {"shift_id":row["shift_id"],"cash_received":row["cash_received"],
                "cash_change":row["cash_change"],"device_label":shift.get("device_label")}
    with store._connect() as conn:
        cur=conn.cursor()
        cur.execute("""SELECT CONVERT(VARCHAR(36),L.ShiftId),L.CashReceived,L.CashChange,S.DeviceLabel
                       FROM dbo.PosShiftInvoices L JOIN dbo.PosShifts S ON S.ShiftId=L.ShiftId
                       WHERE L.InvoiceId=?""",(invoice_id,))
        row=cur.fetchone()
        finish_sql_cursor(cur)
        if not row:
            return None
        return {"shift_id":str(row[0]).lower(),"cash_received":str(row[1]) if row[1] is not None else None,
                "cash_change":str(row[2]) if row[2] is not None else None,"device_label":str(row[3])}


def initial_paid(invoice):
    return decimal_value(invoice.get("initial_paid_base") or 0)


def validate_refund(store,invoice,method,target,account,amount):
    """Single-method partial return only, against original tender snapshot.
    Posted returns consume the corresponding cap. Credit notes additionally
    cannot exceed the unpaid portion. No automatic split or bank confirmation.
    """
    iid=int(invoice["invoice_id"])
    rows=evidence(store,iid)
    source_method="CREDIT" if method=="CREDIT_NOTE" else method
    matching=[r for r in rows if r["method"]==source_method and r["target_id"]==target and r["account_id"]==account]
    if len(matching)!=1:
        raise ValueError("جهة رد المبلغ لا تطابق تخصيص الدفع الأصلي.")
    unit=active(store)
    if unit is None:
        raise RuntimeError("Missing financial transaction")
    if isinstance(unit,dict):
        previous=sum((decimal_value(r["net_total_base"]) for r in store.sales_returns
                      if r["original_invoice_id"]==iid and r["status"]=="POSTED" and r["refund_type"]==method
                      and (method=="CREDIT_NOTE" or r.get("cash_box_id" if method=="CASH" else "bank_account_id")==target)),Decimal(0))
    else:
        col={"CASH":"CashBoxId","BANK":"BankAccountId"}.get(method)
        clause=f" AND {col}=?" if col else ""
        cur=unit.cursor()
        cur.execute("SELECT COALESCE(SUM(NetTotalBase),0) FROM dbo.SalesReturns WHERE OriginalInvoiceId=? AND Status=N'POSTED' AND RefundType=?"+clause,
                    (iid,method,target) if col else (iid,method))
        previous=decimal_value(cur.fetchone()[0])
        finish_sql_cursor(cur)
    ceiling=decimal_value(matching[0]["amount_base"])
    if method=="CREDIT_NOTE":
        ceiling=min(ceiling,decimal_value(invoice["net_total_base"])-decimal_value(invoice["paid_amount_base"]))
    if previous+decimal_value(amount)>ceiling:
        raise ValueError("المرتجع يتجاوز الرصيد المتاح لطريقة الدفع الأصلية.")


def assert_can_cancel(store,invoice):
    if decimal_value(invoice["paid_amount_base"])!=initial_paid(invoice):
        raise ValueError("اعكس التسويات اللاحقة قبل إلغاء الفاتورة المختلطة.")
    unit=active(store)
    iid=int(invoice["invoice_id"])
    if isinstance(unit,dict):
        exists=any(r["original_invoice_id"]==iid and r["status"]=="POSTED" for r in store.sales_returns)
    else:
        cur=unit.cursor()
        cur.execute("SELECT TOP(1) ReturnId FROM dbo.SalesReturns WHERE OriginalInvoiceId=? AND Status=N'POSTED'",(iid,))
        exists=cur.fetchone()
        finish_sql_cursor(cur)
    if exists:
        raise ValueError("اعكس المرتجعات أولاً قبل إلغاء الفاتورة المختلطة.")
