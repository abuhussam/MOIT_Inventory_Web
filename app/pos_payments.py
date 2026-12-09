"""Exact POS tender calculation; no GL write or external authorization.

Single document currency, persisted scale 4. This is a calculation contract,
not permission to post a mixed invoice through a legacy payment type.
"""
from decimal import Decimal, localcontext
from .amounts import decimal_value, quant

ZERO=Decimal("0.0000")
METHODS=frozenset(("CASH","BANK","CREDIT"))


def amount(value, *, positive=False):
    if isinstance(value,(bool,float)):
        raise ValueError("أدخل المبلغ كنص عشري دقيق.")
    original=decimal_value(value)
    exact=quant(original)
    if original!=exact or exact<0 or (positive and exact<=0):
        raise ValueError("مبلغ غير صالح أو يتجاوز أربع منازل عشرية.")
    return exact


def prepare_tenders(net_due, allocations, *, currency_id, exchange_rate,
                    credit_allowed=False, cash_received=None):
    """Each entry is a positive allocation against the invoice, not cash tendered.

    CASH/BANK account resolution and credit approval are caller responsibilities.
    Conversion rounding is cumulative and preserves the exact document total;
    reject zero base legs rather than creating an unrepresentable payment.
    """
    due=amount(net_due,positive=True)
    rate=decimal_value(exchange_rate)
    if rate<=0 or quant(rate,6)!=rate or isinstance(exchange_rate,(bool,float)):
        raise ValueError("سعر صرف غير صالح أو غير دقيق.")
    if type(currency_id) is not int or currency_id<=0:
        raise ValueError("عملة المستند غير صالحة.")
    if not isinstance(allocations,list) or not 1<=len(allocations)<=20:
        raise ValueError("حدد من 1 إلى 20 طريقة تخصيص.")
    rows=[]
    seen=set()
    with localcontext() as ctx:
        ctx.prec=48
        for entry in allocations:
            method=entry.get("method")
            if method not in METHODS or (method=="CREDIT" and not credit_allowed):
                raise ValueError("طريقة دفع غير مصرح بها.")
            target=entry.get("target_id")
            if type(target) is not int or target<=0 or (method,target) in seen:
                raise ValueError("جهة تخصيص غير صالحة أو مكررة.")
            if entry.get("currency_id",currency_id)!=currency_id:
                raise ValueError("تخصيص بعملة مختلفة غير مدعوم في هذا العقد.")
            seen.add((method,target))
            rows.append({"method":method,"target_id":target,
                         "amount_foreign":amount(entry.get("amount"),positive=True)})
        if sum((r["amount_foreign"] for r in rows),ZERO)!=due:
            raise ValueError("مجموع تخصيصات الدفع لا يساوي صافي الفاتورة.")
        # Stable calculation regardless of input order.
        rows.sort(key=lambda r:(r["method"],r["target_id"]))
        cumulative=previous=ZERO
        for row in rows:
            cumulative+=row["amount_foreign"]
            target=quant(cumulative*rate)
            row["amount_base"]=target-previous
            if row["amount_base"]<=0:
                raise ValueError("تخصيص لا يمكن تمثيله بالعملة الأساسية.")
            previous=target
        cash=sum((r["amount_foreign"] for r in rows if r["method"]=="CASH"),ZERO)
        credit=sum((r["amount_foreign"] for r in rows if r["method"]=="CREDIT"),ZERO)
        received=cash if cash_received is None else amount(cash_received)
        if received<cash or (cash==0 and received!=0):
            raise ValueError("النقد المستلم لا يطابق التخصيص النقدي.")
        return {"currency_id":currency_id,"exchange_rate":rate,"net_due":due,
                "net_due_base":previous,"allocations":rows,"cash_applied":cash,
                "cash_received":received,"change":received-cash,
                "credit_due":credit,"paid_foreign":due-credit,
                "bank_authorization":"NOT_VERIFIED"}


def cash_reconciliation(opening_count, opening_gl, closing_gl, counted):
    """Use an exact ledger delta; do not double-count invoices and vouchers."""
    opening=amount(opening_count)
    closing=amount(counted)
    old,new=decimal_value(opening_gl),decimal_value(closing_gl)
    if quant(old)!=old or quant(new)!=new:
        raise ValueError("رصيد الأستاذ لا يطابق الدقة المحاسبية.")
    with localcontext() as ctx:
        ctx.prec=48
        movement=quant(new-old)
        expected=quant(opening+movement)
        difference=quant(closing-expected)
    return {"opening_count":opening,"ledger_delta":movement,"expected":expected,
            "counted":closing,"difference":difference}
