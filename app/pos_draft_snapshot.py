"""Authoritative, read-only POS draft review using the existing price and VAT engines."""
from collections import defaultdict
from decimal import Decimal
from .amounts import decimal_value, quant, stock_quantity, invoice_unit_price, product
from .validators import validate_iso_date
from .vat_engine import compute_lines_vat
from .posting_transaction import transaction, finish_sql_cursor


def _active_item(sales,iid):
    if sales.is_demo:
        return any(x["item_id"]==iid and x.get("is_active",True) for x in sales.store.items)
    with sales.store._connect() as conn:
        cur=conn.cursor()
        cur.execute("SELECT ItemId FROM dbo.Items WHERE ItemId=? AND IsActive=1",(iid,))
        row=cur.fetchone()
        finish_sql_cursor(cur)
        return bool(row)


def live_snapshot(sales,payload):
    """Quote and availability are observations, not a reservation or posting."""
    with transaction(sales.store):
        if sales.policies is not None:
            sales.policies.assert_module_enabled("mod_pos")
        policies=sales.policies.get_effective_policies()["values"] if sales.policies else {}
        date=validate_iso_date(payload.get("invoice_date"),"تاريخ الفاتورة")
        branch=int(payload.get("branch_id") or 0)
        location=int(payload.get("store_id") or 0)
        customer=int(payload.get("customer_id") or 0)
        if not any(b["branch_id"]==branch and b["is_active"] and location in b["store_ids"] for b in sales.acct.list_branches()):
            raise ValueError("الفرع والمخزن غير متطابقين.")
        if not any(s["store_id"]==location and s.get("is_leaf") for s in sales.master.list_stores(include_inactive=False)):
            raise ValueError("المخزن غير نشط أو ليس طرفياً.")
        if not any(c["customer_id"]==customer for c in sales.list_customers(include_inactive=False,_exact_financial=True)):
            raise ValueError("العميل غير نشط.")
        currency=int(payload.get("currency_id") or 0)
        currencies={c["currency_id"]:c for c in sales.acct.list_currencies() if c.get("is_active",True)}
        if currency not in currencies:
            raise ValueError("العملة غير نشطة.")
        rate=quant(sales.invoice_exchange_rate(currency,date),6)
        if rate<=0:
            raise ValueError("سعر الصرف غير صالح.")
        # The current draft UI will use the reference rate. Explicit stale rates
        # require a separate approved edit, not an invisible change in the payload.
        if payload.get("exchange_rate") is not None and quant(payload["exchange_rate"],6)!=rate:
            raise ValueError("تغير سعر الصرف؛ يلزم مراجعة بيانات المسودة.")
        lines=[]
        quotes=[]
        required=defaultdict(Decimal)
        for idx,ln in enumerate(payload.get("lines") or []):
            iid,uid=int(ln["item_id"]),int(ln["unit_id"])
            if not _active_item(sales,iid):
                raise ValueError("صنف غير نشط في المسودة.")
            factor=quant(sales.purchasing._resolve_conversion_factor(iid,uid),6)
            qty=stock_quantity(ln["quantity"])
            requested=invoice_unit_price(ln["unit_price_foreign"])
            base_qty=decimal_value(stock_quantity(decimal_value(qty)*factor))
            required[iid]+=base_qty
            quote=sales.resolve_document_price(iid,uid,currency,date)
            lines.append({"line_total_foreign":product(qty,requested),
                          "vat_treatment":ln.get("vat_treatment"),"vat_rate":ln.get("vat_rate"),
                          "vat_mode":ln.get("vat_mode"),"is_vat_recoverable":ln.get("is_vat_recoverable")})
            quotes.append({"line":idx+1,"item_id":iid,"unit_id":uid,"factor":str(factor),
                           "quantity":str(quant(qty,3)),"requested_price":str(quant(requested)),
                           "catalog_price":str(quant(quote["sale_price_foreign"])) if quote.get("sale_price_foreign") is not None else None,
                           "price_source":quote["source"]})
        vat=compute_lines_vat(lines=lines,discount_foreign=payload.get("discount_foreign",0),
              exchange_rate=rate,policies_values=policies,header_vat_mode=payload.get("vat_mode"),
              header_vat_treatment=payload.get("vat_treatment"),header_vat_rate=payload.get("vat_rate"),
              manual_tax_foreign=payload.get("tax_foreign",0),is_purchase=False)
        if decimal_value(vat["net_total_foreign"])<=0:
            raise ValueError("صافي المسودة يجب أن يكون موجباً.")
        for quote,line in zip(quotes,lines):
            quote.update(vat_mode=line["vat_mode"],vat_treatment=line["vat_treatment"],
                         vat_rate=str(quant(line["vat_rate"])),vat_foreign=str(quant(line["line_vat_foreign"])))
        stock=[]
        for iid,need in sorted(required.items()):
            available=decimal_value(sales.ops.get_stock_balance(location,iid))
            stock.append({"item_id":iid,"needed":str(quant(need,3)),
                          "available":str(quant(available,3)),"sufficient":available>=need})
        return {"currency_id":currency,"exchange_rate":str(rate),
                "net_foreign":str(quant(vat["net_total_foreign"])),
                "net_base":str(quant(vat["net_total_base"])),
                "vat_foreign":str(quant(vat["vat_foreign"])),
                "lines":quotes,"stock":stock,"reservation":False,
                "price_edit_allowed":bool(policies.get("allow_pos_price_edit",True)),
                "discount_limit":str(policies.get("max_cashier_discount_pct",100))}
