"""v19.0 Phase 3 — Partial Sales & Purchase Returns Engine.

Full integration with:
- Phase 1 SystemPoliciesService (`mod_returns` gate on writes, historical reads preserved)
- Phase 2 VAT Engine (proportional reversal of Output VAT 210401 & Input VAT 1107)
- Inventory Ops (IN on Sales Return, OUT on Purchase Return with anti-negative-stock guard)
- Weighted Average Cost (WAC) & COGS reversal per IAS 2 & IFRS 15
- Atomic `@financial_operation` transaction wrapper & AuditLog
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any, Dict, List, Optional

from .amounts import decimal_value, quant, positive_amount, legacy_exact_number, remaining_return_amounts, cumulative_return_cost, stock_quantity
from .db import DataStore, DemoDataStore, SqlServerDataStore
from .posting_transaction import BorrowedConnection, financial_operation
from .validators import validate_finite_number, validate_iso_date


SALES_REFUND_TYPES = ("CREDIT_NOTE", "CASH", "BANK")
PURCHASE_REFUND_TYPES = ("DEBIT_NOTE", "CASH", "BANK")


class PartialReturnsService:
    """Manages Partial & Full Sales Returns (Credit Notes) and Purchase Returns (Debit Notes)."""

    def __init__(
        self,
        store: DataStore,
        ops_svc: Any,
        acct_svc: Any,
        gl_svc: Any,
        treasury_svc: Any,
        purchasing_svc: Any,
        sales_svc: Any,
        policies_svc: Any = None,
    ) -> None:
        self.store = store
        self.ops = ops_svc
        self.acct = acct_svc
        self.gl = gl_svc
        self.treasury = treasury_svc
        self.purchasing = purchasing_svc
        self.sales = sales_svc
        self.policies = policies_svc
        self.is_demo = isinstance(store, DemoDataStore)
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            if not hasattr(s, "sales_returns"):
                s.sales_returns = []  # type: ignore
            if not hasattr(s, "sales_return_lines"):
                s.sales_return_lines = []  # type: ignore
            if not hasattr(s, "purchase_returns"):
                s.purchase_returns = []  # type: ignore
            if not hasattr(s, "purchase_return_lines"):
                s.purchase_return_lines = []  # type: ignore

    # ------------------------------------------------------------------
    # Helpers: cumulative returned quantities per original invoice line
    # ------------------------------------------------------------------
    def _returned_qty_map(self, kind: str, invoice_id: int, conn: Any = None, for_update: bool = False) -> Dict[int, Decimal]:
        """Return {original_line_id: cumulative_returned_qty} for POSTED returns."""
        out: Dict[int, Decimal] = {}
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            hdrs = s.sales_returns if kind == "SALES" else s.purchase_returns  # type: ignore
            lns = s.sales_return_lines if kind == "SALES" else s.purchase_return_lines  # type: ignore
            valid_rids = {
                int(h["return_id"])
                for h in hdrs
                if int(h["original_invoice_id"]) == int(invoice_id) and h.get("status") == "POSTED"
            }
            for ln in lns:
                if int(ln["return_id"]) in valid_rids:
                    olid = int(ln["original_line_id"])
                    out[olid] = quant(out.get(olid, Decimal("0")) + decimal_value(ln["quantity"]), 4)
            return out

        tbl_h = "dbo.SalesReturns" if kind == "SALES" else "dbo.PurchaseReturns"
        tbl_l = "dbo.SalesReturnLines" if kind == "SALES" else "dbo.PurchaseReturnLines"
        owns_conn = conn is None
        active_conn = self.store.connect() if owns_conn else conn  # type: ignore
        hint = " WITH (UPDLOCK, HOLDLOCK)" if for_update else ""
        try:
            cur = active_conn.cursor()
            cur.execute(
                f"""
                SELECT rl.OriginalLineId, ISNULL(SUM(rl.Quantity), 0)
                FROM {tbl_l} rl
                INNER JOIN {tbl_h} r{hint} ON r.ReturnId = rl.ReturnId
                WHERE r.OriginalInvoiceId = ? AND r.Status = N'POSTED'
                GROUP BY rl.OriginalLineId;
                """,
                (int(invoice_id),),
            )
            for r in cur.fetchall():
                out[int(r[0])] = quant(decimal_value(r[1]), 4)
        finally:
            if owns_conn:
                active_conn.close()
        return out

    def _posted_return_amounts(self, kind: str, invoice_id: int) -> Dict[int, tuple]:
        """Sum only POSTED tax snapshots in the same financial transaction."""
        totals = {}
        if self.is_demo:
            hdrs = self.store.sales_returns if kind == "SALES" else self.store.purchase_returns
            lines = self.store.sales_return_lines if kind == "SALES" else self.store.purchase_return_lines
            valid_ids = {int(h["return_id"]) for h in hdrs
                         if int(h["original_invoice_id"]) == int(invoice_id) and h["status"] == "POSTED"}
            for line in lines:
                if int(line["return_id"]) in valid_ids:
                    lid = int(line["original_line_id"])
                    tax, vat = totals.get(lid, (Decimal(0), Decimal(0)))
                    totals[lid] = (tax + decimal_value(line["line_taxable_base"]),
                                   vat + decimal_value(line["line_vat_base"]))
            return totals
        prefix = "Sales" if kind == "SALES" else "Purchase"
        with self.store.connect() as conn:
            cur = conn.cursor()
            try:
                cur.execute(f"""
                    SELECT l.OriginalLineId, SUM(l.LineTaxableBase), SUM(l.LineVatBase)
                    FROM dbo.{prefix}ReturnLines l
                    INNER JOIN dbo.{prefix}Returns h ON h.ReturnId=l.ReturnId
                    WHERE h.OriginalInvoiceId=? AND h.Status=N'POSTED'
                    GROUP BY l.OriginalLineId
                    """, (int(invoice_id),))
                return {int(r[0]): (decimal_value(r[1]), decimal_value(r[2])) for r in cur.fetchall()}
            finally:
                cur.close()

    def _posted_cost_map(self, kind: str, invoice_id: int) -> Dict[int, Any]:
        """Actual posted line costs; None means a historical snapshot is unproven."""
        totals = {}
        if self.is_demo:
            headers = self.store.sales_returns if kind == "SALES" else self.store.purchase_returns
            lines = self.store.sales_return_lines if kind == "SALES" else self.store.purchase_return_lines
            originals = {} if kind == "SALES" else {int(x["line_id"]):x for x in self.purchasing.get_purchase_invoice(invoice_id)["lines"]}
            active_ids = {int(h["return_id"]) for h in headers if int(h["original_invoice_id"]) == invoice_id and h["status"] == "POSTED"}
            for line in lines:
                if int(line["return_id"]) not in active_ids:
                    continue
                lid = int(line["original_line_id"])
                if kind == "SALES":
                    value = line["line_cogs_reversed_base"]
                else:
                    value = line.get("line_landed_cost_base")
                    if value is None and decimal_value(originals[lid]["allocated_landed_cost_base"]) == 0:
                        value = 0
                if value is None or totals.get(lid, 0) is None:
                    totals[lid] = None
                else:
                    totals[lid] = totals.get(lid, Decimal(0)) + decimal_value(value)
            return totals
        with self.store.connect() as conn:
            cur = conn.cursor()
            try:
                if kind == "SALES":
                    cur.execute("""
                        SELECT L.OriginalLineId,SUM(L.LineCogsReversedBase),0
                        FROM dbo.SalesReturnLines L JOIN dbo.SalesReturns H ON H.ReturnId=L.ReturnId
                        WHERE H.OriginalInvoiceId=? AND H.Status=N'POSTED' GROUP BY L.OriginalLineId
                    """, (invoice_id,))
                else:
                    cur.execute("""
                        SELECT L.OriginalLineId,
                            SUM(CASE WHEN L.LineInventoryCostBase IS NOT NULL THEN L.LineInventoryCostBase-L.LineTaxableBase
                                     WHEN O.AllocatedLandedCostBase=0 THEN 0 ELSE NULL END),
                            SUM(CASE WHEN L.LineInventoryCostBase IS NULL AND O.AllocatedLandedCostBase<>0 THEN 1 ELSE 0 END)
                        FROM dbo.PurchaseReturnLines L JOIN dbo.PurchaseReturns H ON H.ReturnId=L.ReturnId
                        JOIN dbo.PurchaseInvoiceLines O ON O.LineId=L.OriginalLineId
                        WHERE H.OriginalInvoiceId=? AND H.Status=N'POSTED' GROUP BY L.OriginalLineId
                    """, (invoice_id,))
                return {int(r[0]): None if r[2] else decimal_value(r[1]) for r in cur.fetchall()}
            finally:
                cur.close()

    def get_sales_return_eligibility(self, invoice_id: int) -> Dict[str, Any]:
        inv = self.sales.get_sales_invoice(invoice_id)
        ret_map = self._returned_qty_map("SALES", invoice_id)
        lines_out = []
        for ln in inv.get("lines") or []:
            lid = int(ln["line_id"])
            orig_q = quant(decimal_value(ln["quantity"]), 4)
            prev_q = ret_map.get(lid, Decimal("0.0000"))
            rem_q = quant(orig_q - prev_q, 4)
            lines_out.append({
                "original_line_id": lid,
                "item_id": int(ln["item_id"]),
                "item_name": ln.get("item_name", f"صنف #{ln['item_id']}"),
                "unit_id": int(ln["unit_id"]),
                "unit_name": ln.get("unit_name", ""),
                "original_quantity": float(orig_q),
                "already_returned_quantity": float(prev_q),
                "remaining_quantity": float(max(Decimal("0"), rem_q)),
                "unit_price_foreign": float(ln["unit_price_foreign"]),
            })
        return {
            "invoice_id": int(inv["invoice_id"]),
            "invoice_no": inv["invoice_no"],
            "status": inv["status"],
            "eligible": inv["status"] == "POSTED" and any(x["remaining_quantity"] > 0 for x in lines_out),
            "payment_type":inv["payment_type"],
            "payments": [{"method":p["method"],"target_id":p["target_id"],"amount_base":p["amount_base"]} for p in inv.get("payments",[])],
            "return_date":dt.date.today().isoformat(),
            "lines": lines_out,
        }

    def get_purchase_return_eligibility(self, invoice_id: int) -> Dict[str, Any]:
        inv = self.purchasing.get_purchase_invoice(invoice_id)
        ret_map = self._returned_qty_map("PURCHASE", invoice_id)
        lines_out = []
        for ln in inv.get("lines") or []:
            lid = int(ln["line_id"])
            orig_q = quant(decimal_value(ln["quantity"]), 4)
            prev_q = ret_map.get(lid, Decimal("0.0000"))
            rem_q = quant(orig_q - prev_q, 4)
            lines_out.append({
                "original_line_id": lid,
                "item_id": int(ln["item_id"]),
                "item_name": ln.get("item_name", f"صنف #{ln['item_id']}"),
                "unit_id": int(ln["unit_id"]),
                "unit_name": ln.get("unit_name", ""),
                "original_quantity": float(orig_q),
                "already_returned_quantity": float(prev_q),
                "remaining_quantity": float(max(Decimal("0"), rem_q)),
                "unit_price_foreign": float(ln["unit_price_foreign"]),
            })
        return {
            "invoice_id": int(inv["invoice_id"]),
            "invoice_no": inv["invoice_no"],
            "status": inv["status"],
            "eligible": inv["status"] == "POSTED" and any(x["remaining_quantity"] > 0 for x in lines_out),
            "lines": lines_out,
        }

    def _resolve_refund_account(
        self,
        refund_type: str,
        party_account_id: int,
        cash_box_id: Optional[int],
        bank_account_id: Optional[int],
    ) -> int:
        if refund_type in ("CREDIT_NOTE", "DEBIT_NOTE"):
            return int(party_account_id)
        if refund_type == "CASH":
            if not cash_box_id:
                raise ValueError("يجب تحديد الصندوق النقدي عند اختيار الاسترداد النقدي.")
            boxes = {int(b["cash_box_id"]): b for b in self.treasury.list_cash_boxes(include_inactive=False)}
            if int(cash_box_id) not in boxes:
                raise ValueError("الصندوق النقدي المحدد غير موجود أو غير نشط.")
            return int(boxes[int(cash_box_id)]["account_id"])
        if refund_type == "BANK":
            if not bank_account_id:
                raise ValueError("يجب تحديد الحساب البنكي عند اختيار الاسترداد البنكي.")
            banks = {int(b["bank_account_id"]): b for b in self.treasury.list_bank_accounts(include_inactive=False)}
            if int(bank_account_id) not in banks:
                raise ValueError("الحساب البنكي المحدد غير موجود أو غير نشط.")
            return int(banks[int(bank_account_id)]["account_id"])
        raise ValueError(f"طريقة التسوية غير صالحة: {refund_type}.")

    # ------------------------------------------------------------------
    # Create Partial / Full Sales Return (Credit Note)
    # ------------------------------------------------------------------
    @financial_operation
    def create_distributed_sales_return(self, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        """Explicit quantity split into normal return documents, one atomic batch.
        Every child uses the existing original quantity, VAT, WAC and tender cap
        validation. No invented allocation or direct ledger writes.
        """
        from uuid import UUID, uuid5
        from .posting_transaction import committed_request, PostingConflict
        key=UUID(str(data.get("request_id")))
        inv=self.sales.get_sales_invoice(int(data["original_invoice_id"]))
        if inv["payment_type"]!="MIXED" or inv["status"]!="POSTED":
            raise ValueError("التوزيع متاح فقط لمرتجع فاتورة مختلطة مرحلة.")
        reason=str(data.get("reason") or "").strip()
        if not reason or len(reason)>250:
            raise ValueError("سبب المرتجع مطلوب ولا يتجاوز 250 حرفاً.")
        parts=data.get("parts") or []
        if not 2<=len(parts)<=10 or sum(len(x.get("lines") or []) for x in parts)>100:
            raise ValueError("حدد من 2 إلى 10 تخصيصات وبحد أقصى 100 سطر.")
        methods={p.get("refund_type") for p in parts}
        if len(methods)<2 or not methods.issubset(SALES_REFUND_TYPES):
            raise ValueError("يلزم تحديد طريقتين مختلفتين للتسوية على الأقل.")
        prepared=[]
        targets=set()
        for index,p in enumerate(parts):
            method=p["refund_type"]
            target=p.get("cash_box_id") if method=="CASH" else p.get("bank_account_id") if method=="BANK" else inv["customer_id"]
            if not target or (method,target) in targets:
                raise ValueError("جهة التسوية مفقودة أو مكررة.")
            targets.add((method,target))
            child_id=str(uuid5(key,"pos-return-part:"+str(index)))
            if committed_request(self.store,"create_sales_return",actor_id,child_id) is not None:
                raise PostingConflict("معرف جزء المرتجع مستخدم؛ يلزم المراجعة.")
            prepared.append({"request_id":child_id,"original_invoice_id":inv["invoice_id"],
                "return_date":data.get("return_date"),"refund_type":method,
                "cash_box_id":target if method=="CASH" else None,
                "bank_account_id":target if method=="BANK" else None,
                "reason":reason+" | مجموعة "+str(key)+" / "+str(index+1),
                "lines":p["lines"], **({"lot_returns":p["lot_returns"]} if p.get("lot_returns") is not None else {})})
        documents=[]
        for p in prepared:
            documents.append(self.create_sales_return(p,actor_id))
        total=sum((decimal_value(r["net_total_base"]) for r in documents),Decimal(0))
        return {"batch_id":str(key),"documents":documents,"net_total_base":str(quant(total)),
                "status":"POSTED","refund_execution":"ACCOUNTING_ONLY"}

    @financial_operation
    def create_sales_return(self, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        if self.policies is not None:
            self.policies.assert_module_enabled("mod_returns")

        orig_inv_id = int(data.get("original_invoice_id") or 0)
        if orig_inv_id <= 0:
            raise ValueError("يجب تحديد رقم فاتورة المبيعات الأصلية.")
        inv = self.sales.get_sales_invoice(orig_inv_id)
        if inv.get("status") != "POSTED":
            raise ValueError("لا يمكن عمل مرتجع على فاتورة مبيعات ملغاة أو غير مرحّلة.")

        ret_date = validate_iso_date(data.get("return_date") or dt.date.today().strftime("%Y-%m-%d"), "تاريخ المرتجع")
        if ret_date < str(inv["invoice_date"])[:10]:
            raise ValueError("تاريخ المرتجع لا يمكن أن يسبق تاريخ الفاتورة الأصلية.")

        refund_type = str(data.get("refund_type") or "CREDIT_NOTE").strip().upper()
        if refund_type not in SALES_REFUND_TYPES:
            raise ValueError("نوع تسوية مرتجع المبيعات يجب أن يكون CREDIT_NOTE أو CASH أو BANK.")

        raw_lines = data.get("lines") or []
        if not raw_lines:
            raise ValueError("يجب إدخال سطر واحد على الأقل في مرتجع المبيعات.")

        orig_line_map = {int(ln["line_id"]): ln for ln in inv.get("lines") or []}
        # Older SQL releases omitted line tax snapshots. Do not silently guess
        # allocations of historical multi-line taxable documents from header totals.
        if len(orig_line_map) > 1 and inv.get("vat_mode", "DISABLED") != "DISABLED" and any(
                "line_taxable_base" not in ln for ln in orig_line_map.values()):
            raise ValueError("لا تتوفر تفاصيل الضريبة التاريخية لجميع سطور الفاتورة؛ يلزم تدقيق المستند الأصلي قبل الإرجاع.")
        prev_ret_map = self._returned_qty_map("SALES", orig_inv_id)
        prev_amounts = self._posted_return_amounts("SALES", orig_inv_id) if prev_ret_map else {}
        prev_costs = self._posted_cost_map("SALES", orig_inv_id) if prev_ret_map else {}
        seen_orig_lines = set()

        inv_subtotal_f = quant(decimal_value(inv.get("subtotal_foreign", 0)), 4)
        inv_taxable_b = quant(decimal_value(inv.get("taxable_base", inv.get("net_total_base", 0))), 4)
        inv_vat_b = quant(decimal_value(inv.get("vat_amount_base", 0)), 4)
        inv_net_b = quant(decimal_value(inv.get("net_total_base", 0)), 4)
        inv_rate = quant(decimal_value(inv.get("exchange_rate", 1.0)), 6)

        if inv_subtotal_f <= Decimal("0") or inv_net_b <= Decimal("0"):
            raise ValueError("بيانات مبالغ الفاتورة الأصلية غير صالحة للمرتجع.")

        prepared: List[Dict[str, Any]] = []
        tot_sub_f = Decimal("0.0000")
        tot_taxable_b = Decimal("0.0000")
        tot_vat_b = Decimal("0.0000")
        tot_net_b = Decimal("0.0000")
        tot_cogs_b = Decimal("0.0000")

        for idx, rl in enumerate(raw_lines, start=1):
            olid = int(rl.get("original_line_id") or 0)
            if olid not in orig_line_map:
                raise ValueError(f"السطر ({idx}): السطر الأصلي #{olid} غير موجود في الفاتورة.")
            if olid in seen_orig_lines:
                raise ValueError(f"السطر ({idx}): لا يجوز تكرار السطر الأصلي #{olid} في نفس المرتجع.")
            seen_orig_lines.add(olid)

            oln = orig_line_map[olid]
            qty_d = quant(stock_quantity(rl.get("quantity")), 4)
            orig_qty_d = quant(decimal_value(oln["quantity"]), 4)
            prev_qty_d = prev_ret_map.get(olid, Decimal("0.0000"))
            rem_qty_d = quant(orig_qty_d - prev_qty_d, 4)

            if qty_d > rem_qty_d:
                raise ValueError(
                    f"الكمية المرتجعة ({qty_d}) تتجاوز الكمية المتبقية القابلة للإرجاع ({rem_qty_d}) للصنف (#{oln['item_id']})."
                )

            cf_d = quant(decimal_value(oln.get("conversion_factor", 1.0)), 6)
            base_qty_d = quant(stock_quantity(qty_d * cf_d), 4)
            up_f = quant(decimal_value(oln["unit_price_foreign"]), 4)
            line_sub_f = quant(qty_d * up_f, 4)

            # v19.0.1 Fix 4: Use original line's saved VAT snapshot (exact mixed-VAT return!)
            if oln.get("vat_treatment") in ("STANDARD", "ZERO_RATED", "EXEMPT") or oln.get("line_taxable_base") is not None:
                l_ratio = qty_d / orig_qty_d
                orig_l_tax_b = quant(decimal_value(oln.get("line_taxable_base", 0)), 4)
                orig_l_vat_b = quant(decimal_value(oln.get("line_vat_base", 0)), 4)
                orig_l_net_b = quant(orig_l_tax_b + orig_l_vat_b, 4)
                if qty_d == rem_qty_d and prev_qty_d > Decimal("0"):
                    prev_tax_b, prev_vat_b = prev_amounts[olid]
                    line_taxable_b, line_vat_b, line_net_b = remaining_return_amounts(
                        orig_l_tax_b, orig_l_vat_b, prev_tax_b, prev_vat_b)
                else:
                    line_net_b = quant(orig_l_net_b * l_ratio, 4)
                    line_vat_b = quant(orig_l_vat_b * l_ratio, 4)
                    line_taxable_b = quant(line_net_b - line_vat_b, 4)
            else:
                ratio = line_sub_f / inv_subtotal_f
                line_net_b = quant(inv_net_b * ratio, 4)
                line_vat_b = quant(inv_vat_b * ratio, 4)
                line_taxable_b = quant(line_net_b - line_vat_b, 4)

            unit_wac_b = quant(decimal_value(oln.get("unit_wac_base", 0)), 6)
            line_cogs_b = cumulative_return_cost(
                oln["line_cogs_base"], orig_qty_d, prev_qty_d, qty_d,
                prev_costs[olid] if prev_qty_d else 0)

            tot_sub_f += line_sub_f
            tot_taxable_b += line_taxable_b
            tot_vat_b += line_vat_b
            tot_net_b += line_net_b
            tot_cogs_b += line_cogs_b

            prepared.append({
                "original_line_id": olid,
                "item_id": int(oln["item_id"]),
                "unit_id": int(oln["unit_id"]),
                "quantity": legacy_exact_number(qty_d, 4),
                "conversion_factor": legacy_exact_number(cf_d, 6),
                "base_quantity": legacy_exact_number(base_qty_d, 4),
                "unit_price_foreign": legacy_exact_number(up_f, 4),
                "line_taxable_base": legacy_exact_number(line_taxable_b, 4),
                "line_vat_base": legacy_exact_number(line_vat_b, 4),
                "line_total_base": legacy_exact_number(line_net_b, 4),
                "unit_wac_base": legacy_exact_number(unit_wac_b, 6),
                "line_cogs_reversed_base": legacy_exact_number(line_cogs_b, 4),
            })

        tot_sub_f = quant(tot_sub_f, 4)
        tot_taxable_b = quant(tot_taxable_b, 4)
        tot_vat_b = quant(tot_vat_b, 4)
        tot_net_b = quant(tot_net_b, 4)
        tot_cogs_b = quant(tot_cogs_b, 4)
        tot_net_f = quant(tot_net_b / inv_rate, 4)
        tot_vat_f = quant(tot_vat_b / inv_rate, 4)

        cus_id = int(inv["customer_id"])
        customers = {int(c["customer_id"]): c for c in self.sales.list_customers(include_inactive=True)}
        cus = customers[cus_id]
        cash_box_id = int(data["cash_box_id"]) if data.get("cash_box_id") else None
        bank_acc_id = int(data["bank_account_id"]) if data.get("bank_account_id") else None
        credit_refund_acc = self._resolve_refund_account(refund_type, int(cus["account_id"]), cash_box_id, bank_acc_id)
        if inv["payment_type"]=="MIXED":
            from .pos_mixed_store import validate_refund
            target = cus_id if refund_type=="CREDIT_NOTE" else cash_box_id if refund_type=="CASH" else bank_acc_id
            if not target:
                raise ValueError("حدد جهة رد المبلغ الأصلية صراحةً.")
            validate_refund(self.store,inv,refund_type,target,credit_refund_acc,tot_net_b)

        reason = str(data.get("reason") or "").strip()[:400]
        br_id = int(inv["branch_id"])
        store_id = int(inv["store_id"])
        cur_id = int(inv["currency_id"])

        # Resolve GL accounts & currency before opening SQL write transaction
        settings = self.gl.get_settings()
        ret_acc = int(settings.get("SALES_RETURNS") or settings.get("SALES_REVENUE") or 0)
        vat_out_acc = int(settings.get("VAT_OUTPUT") or 0)
        cogs_acc = int(settings.get("COGS") or 0)
        inv_acc = int(settings.get("INVENTORY_ASSET") or 0)
        if not ret_acc:
            raise ValueError("حساب مردودات المبيعات (4102) غير مهيأ.")
        if tot_vat_b > Decimal("0") and not vat_out_acc:
            raise ValueError("حساب ضريبة المخرجات (210401) غير مهيأ.")

        base_cur = next(c for c in self.acct.list_currencies() if c["is_base"])
        base_cur_id = int(base_cur["currency_id"])
        cc_id = inv.get("cost_center_id")
        if not cc_id:
            ccs = self.acct.list_cost_centers(include_inactive=False)
            cc_id = int(ccs[0]["cost_center_id"]) if ccs else None

        gl_lines = [
            {
                "account_id": ret_acc, "cost_center_id": cc_id, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": legacy_exact_number(tot_taxable_b), "credit_foreign": 0.0,
                "line_notes": f"مردودات مبيعات للفاتورة {inv['invoice_no']} — {cus['customer_name']}",
            },
            {
                "account_id": credit_refund_acc, "currency_id": cur_id, "exchange_rate": legacy_exact_number(inv_rate, 6),
                "debit_foreign": 0.0, "credit_foreign": legacy_exact_number(tot_net_f),
                "line_notes": f"تسوية مرتجع مبيعات ({refund_type}) — {cus['customer_name']}",
            },
        ]
        if tot_vat_b > Decimal("0"):
            gl_lines.append({
                "account_id": vat_out_acc, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": legacy_exact_number(tot_vat_b), "credit_foreign": 0.0,
                "line_notes": f"عكس ضريبة مخرجات لمرتجع الفاتورة {inv['invoice_no']}",
            })
        if tot_cogs_b > Decimal("0") and inv_acc and cogs_acc:
            gl_lines.append({
                "account_id": inv_acc, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": legacy_exact_number(tot_cogs_b), "credit_foreign": 0.0,
                "line_notes": f"إعادة المخزون السلعي لمرتجع الفاتورة {inv['invoice_no']}",
            })
            gl_lines.append({
                "account_id": cogs_acc, "cost_center_id": cc_id, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": 0.0, "credit_foreign": legacy_exact_number(tot_cogs_b),
                "line_notes": f"عكس تكلفة البضاعة المباعة لمرتجع الفاتورة {inv['invoice_no']}",
            })

        stock_payload = {
            "trans_type": "IN",
            "trans_date": ret_date,
            "to_store_id": store_id,
            "_skip_gl_autopost": True,
            "_lot_origin": {"kind":"Sales","invoice_id":orig_inv_id},
            "_lot_return_rows": data.get("lot_returns"),
            "notes": f"مرتجع مبيعات آلي للفاتورة ({inv['invoice_no']}) {reason}".strip(),
            "lines": [
                {"item_id": pl["item_id"], "unit_id": pl["unit_id"], "quantity": pl["quantity"]}
                for pl in prepared
            ],
        }

        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if self.is_demo:
            stock_res = self.ops.save_transaction(stock_payload, actor_id=actor_id)
            stock_trans_id = int(stock_res.get("trans_id") or stock_res.get("transaction", {}).get("trans_id") or 0)
            jv = self.gl.create_journal(
                journal_date=ret_date,
                description=f"مرتجع مبيعات للفاتورة {inv['invoice_no']} — {cus['customer_name']}",
                lines=gl_lines, actor_id=actor_id, branch_id=br_id,
                source_module="SALES_RET", status_val="POSTED",
            )
            jv_id = int(jv["journal_id"])
            for pl in prepared:
                cur_c = self.purchasing.get_item_cost(pl["item_id"])
                self.purchasing._update_item_wac(
                    pl["item_id"], pl["base_quantity"], pl["line_cogs_reversed_base"],
                    cur_c.get("last_purchase_cost_base", pl["unit_wac_base"]),
                )
            s: DemoDataStore = self.store  # type: ignore
            new_id = max((int(x["return_id"]) for x in s.sales_returns), default=0) + 1  # type: ignore
            ret_no = f"SR-{ret_date[:4]}-{new_id:06d}"
            rec = {
                "return_id": new_id, "return_no": ret_no, "return_date": ret_date,
                "original_invoice_id": orig_inv_id, "original_invoice_no": inv["invoice_no"],
                "customer_id": cus_id, "customer_name": cus["customer_name"],
                "branch_id": br_id, "store_id": store_id, "currency_id": cur_id,
                "exchange_rate": legacy_exact_number(inv_rate, 6), "refund_type": refund_type,
                "cash_box_id": cash_box_id, "bank_account_id": bank_acc_id,
                "subtotal_foreign": legacy_exact_number(tot_sub_f), "vat_amount_foreign": legacy_exact_number(tot_vat_f),
                "net_total_foreign": legacy_exact_number(tot_net_f), "taxable_base": legacy_exact_number(tot_taxable_b),
                "vat_amount_base": legacy_exact_number(tot_vat_b), "net_total_base": legacy_exact_number(tot_net_b),
                "total_cogs_reversed_base": legacy_exact_number(tot_cogs_b), "status": "POSTED",
                "stock_trans_id": stock_trans_id, "journal_id": jv_id,
                "reason": reason, "created_by": actor_id, "created_at": now_iso,
            }
            s.sales_returns.append(rec)  # type: ignore
            next_lid = max((int(x["return_line_id"]) for x in s.sales_return_lines), default=0) + 1  # type: ignore
            ret_lines_saved = []
            for i, pl in enumerate(prepared):
                row = {"return_line_id": next_lid + i, "return_id": new_id, **pl}
                s.sales_return_lines.append(row)  # type: ignore
                ret_lines_saved.append(row)
            self.store.write_audit_log("SalesReturns", new_id, "ADD", f"{ret_no} مرتجع مبيعات بمبلغ {legacy_exact_number(tot_net_b):,.2f}", actor_id)
            return {**rec, "lines": ret_lines_saved}

        # Single-owner SQL transaction: one connection across stock, GL, ItemCosts, Return header/lines, AuditLog & read-back
        sql_store: SqlServerDataStore = self.store  # type: ignore
        conn = sql_store._connect()
        owns_conn = not isinstance(conn, BorrowedConnection)
        try:
            cur = conn.cursor()
            # Re-verify remaining returnable qty inside locked transaction
            locked_ret_map = self._returned_qty_map("SALES", orig_inv_id, conn=conn, for_update=True)
            for pl in prepared:
                olid = pl["original_line_id"]
                orig_q = quant(decimal_value(orig_line_map[olid]["quantity"]), 4)
                rem_q = quant(orig_q - locked_ret_map.get(olid, Decimal("0.0000")), 4)
                if quant(decimal_value(pl["quantity"]), 4) > rem_q:
                    raise ValueError(f"الكمية المرتجعة تتجاوز المتبقي القابل للإرجاع ({rem_q}) بعد التحديث المتزامن.")

            stock_res = self.ops.save_transaction(stock_payload, actor_id=actor_id, conn=conn)
            stock_trans_id = int(stock_res.get("trans_id") or stock_res.get("transaction", {}).get("trans_id") or 0)
            jv = self.gl.create_journal(
                journal_date=ret_date,
                description=f"مرتجع مبيعات للفاتورة {inv['invoice_no']} — {cus['customer_name']}",
                lines=gl_lines, actor_id=actor_id, branch_id=br_id,
                source_module="SALES_RET", status_val="POSTED", conn=conn,
            )
            jv_id = int(jv["journal_id"])
            for pl in prepared:
                cur_c = self.purchasing.get_item_cost(pl["item_id"], conn=conn, for_update=True)
                self.purchasing._update_item_wac(
                    pl["item_id"], pl["base_quantity"], pl["line_cogs_reversed_base"],
                    cur_c.get("last_purchase_cost_base", pl["unit_wac_base"]), conn=conn,
                )
            cur.execute("SELECT ISNULL(MAX(ReturnId), 0) + 1 FROM dbo.SalesReturns WITH (UPDLOCK, HOLDLOCK);")
            seq = int(cur.fetchone()[0])
            ret_no = f"SR-{ret_date[:4]}-{seq:06d}"
            cur.execute(
                """
                INSERT INTO dbo.SalesReturns
                    (ReturnNo, ReturnDate, OriginalInvoiceId, CustomerId, BranchId, StoreId,
                     CurrencyId, ExchangeRate, RefundType, CashBoxId, BankAccountId,
                     SubtotalForeign, VatAmountForeign, NetTotalForeign,
                     TaxableBase, VatAmountBase, NetTotalBase, TotalCogsReversedBase,
                     Status, StockTransId, JournalId, Reason, CreatedBy)
                OUTPUT INSERTED.ReturnId
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, N'POSTED', ?, ?, ?, ?);
                """,
                (
                    ret_no, ret_date, orig_inv_id, cus_id, br_id, store_id,
                    cur_id, legacy_exact_number(inv_rate, 6), refund_type, cash_box_id, bank_acc_id,
                    legacy_exact_number(tot_sub_f), legacy_exact_number(tot_vat_f), legacy_exact_number(tot_net_f),
                    legacy_exact_number(tot_taxable_b), legacy_exact_number(tot_vat_b), legacy_exact_number(tot_net_b), legacy_exact_number(tot_cogs_b),
                    stock_trans_id or None, jv_id, reason, actor_id,
                ),
            )
            new_id = int(cur.fetchone()[0])
            for pl in prepared:
                cur.execute(
                    """
                    INSERT INTO dbo.SalesReturnLines
                        (ReturnId, OriginalLineId, ItemId, UnitId, Quantity, ConversionFactor, BaseQuantity,
                         UnitPriceForeign, LineTaxableBase, LineVatBase, LineTotalBase, UnitWacBase, LineCogsReversedBase)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        new_id, pl["original_line_id"], pl["item_id"], pl["unit_id"], pl["quantity"],
                        pl["conversion_factor"], pl["base_quantity"], pl["unit_price_foreign"],
                        pl["line_taxable_base"], pl["line_vat_base"], pl["line_total_base"],
                        pl["unit_wac_base"], pl["line_cogs_reversed_base"],
                    ),
                )
            self.store.write_audit_log("SalesReturns", new_id, "ADD", f"{ret_no} مرتجع مبيعات بمبلغ {legacy_exact_number(tot_net_b):,.2f}", actor_id, conn=conn)
            result = {
                "return_id": new_id, "return_no": ret_no, "return_date": ret_date,
                "original_invoice_id": orig_inv_id, "original_invoice_no": inv["invoice_no"],
                "customer_id": cus_id, "customer_name": cus["customer_name"],
                "refund_type": refund_type, "taxable_base": legacy_exact_number(tot_taxable_b),
                "vat_amount_base": legacy_exact_number(tot_vat_b), "net_total_base": legacy_exact_number(tot_net_b),
                "total_cogs_reversed_base": legacy_exact_number(tot_cogs_b), "status": "POSTED",
                "stock_trans_id": stock_trans_id, "journal_id": jv_id, "reason": reason,
            }
            if owns_conn:
                conn.commit()
            return result
        except Exception:
            if owns_conn:
                conn.rollback()
            raise
        finally:
            if owns_conn:
                conn.close()

    # ------------------------------------------------------------------
    # Create Partial / Full Purchase Return (Debit Note)
    # ------------------------------------------------------------------
    @financial_operation
    def create_purchase_return(self, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        if self.policies is not None:
            self.policies.assert_module_enabled("mod_returns")

        orig_inv_id = int(data.get("original_invoice_id") or 0)
        if orig_inv_id <= 0:
            raise ValueError("يجب تحديد رقم فاتورة المشتريات الأصلية.")
        inv = self.purchasing.get_purchase_invoice(orig_inv_id)
        if inv.get("status") != "POSTED":
            raise ValueError("لا يمكن عمل مرتجع على فاتورة مشتريات ملغاة أو غير مرحّلة.")

        ret_date = validate_iso_date(data.get("return_date") or dt.date.today().strftime("%Y-%m-%d"), "تاريخ المرتجع")
        if ret_date < str(inv["invoice_date"])[:10]:
            raise ValueError("تاريخ المرتجع لا يمكن أن يسبق تاريخ الفاتورة الأصلية.")

        refund_type = str(data.get("refund_type") or "DEBIT_NOTE").strip().upper()
        if refund_type not in PURCHASE_REFUND_TYPES:
            raise ValueError("نوع تسوية مرتجع المشتريات يجب أن يكون DEBIT_NOTE أو CASH أو BANK.")

        raw_lines = data.get("lines") or []
        if not raw_lines:
            raise ValueError("يجب إدخال سطر واحد على الأقل في مرتجع المشتريات.")

        orig_line_map = {int(ln["line_id"]): ln for ln in inv.get("lines") or []}
        # Older SQL releases omitted line tax snapshots. Do not silently guess
        # allocations of historical multi-line taxable documents from header totals.
        if len(orig_line_map) > 1 and inv.get("vat_mode", "DISABLED") != "DISABLED" and any(
                "line_taxable_base" not in ln for ln in orig_line_map.values()):
            raise ValueError("لا تتوفر تفاصيل الضريبة التاريخية لجميع سطور الفاتورة؛ يلزم تدقيق المستند الأصلي قبل الإرجاع.")
        prev_ret_map = self._returned_qty_map("PURCHASE", orig_inv_id)
        prev_amounts = self._posted_return_amounts("PURCHASE", orig_inv_id) if prev_ret_map else {}
        prev_costs = self._posted_cost_map("PURCHASE", orig_inv_id) if prev_ret_map else {}
        seen_orig_lines = set()

        inv_subtotal_f = quant(decimal_value(inv.get("subtotal_foreign", 0)), 4)
        inv_vat_b = quant(decimal_value(inv.get("vat_amount_base", 0)), 4)
        inv_net_b = quant(decimal_value(inv.get("net_total_base", 0)), 4)
        inv_rate = quant(decimal_value(inv.get("exchange_rate", 1.0)), 6)

        if inv_subtotal_f <= Decimal("0") or inv_net_b <= Decimal("0"):
            raise ValueError("بيانات مبالغ فاتورة المشتريات الأصلية غير صالحة للمرتجع.")

        prepared: List[Dict[str, Any]] = []
        tot_sub_f = Decimal("0.0000")
        tot_taxable_b = Decimal("0.0000")
        tot_vat_b = Decimal("0.0000")
        tot_net_b = Decimal("0.0000")
        tot_landed_b = Decimal("0.0000")
        tot_inv_cost_b = Decimal("0.0000")

        for idx, rl in enumerate(raw_lines, start=1):
            olid = int(rl.get("original_line_id") or 0)
            if olid not in orig_line_map:
                raise ValueError(f"السطر ({idx}): السطر الأصلي #{olid} غير موجود في فاتورة المشتريات.")
            if olid in seen_orig_lines:
                raise ValueError(f"السطر ({idx}): لا يجوز تكرار السطر الأصلي #{olid} في نفس المرتجع.")
            seen_orig_lines.add(olid)

            oln = orig_line_map[olid]
            qty_d = quant(stock_quantity(rl.get("quantity")), 4)
            orig_qty_d = quant(decimal_value(oln["quantity"]), 4)
            prev_qty_d = prev_ret_map.get(olid, Decimal("0.0000"))
            rem_qty_d = quant(orig_qty_d - prev_qty_d, 4)

            if qty_d > rem_qty_d:
                raise ValueError(
                    f"الكمية المرتجعة ({qty_d}) تتجاوز الكمية المتبقية القابلة للإرجاع ({rem_qty_d}) للصنف (#{oln['item_id']})."
                )

            cf_d = quant(decimal_value(oln.get("conversion_factor", 1.0)), 6)
            base_qty_d = quant(stock_quantity(qty_d * cf_d), 4)
            up_f = quant(decimal_value(oln["unit_price_foreign"]), 4)
            line_sub_f = quant(qty_d * up_f, 4)
            l_ratio = qty_d / orig_qty_d

            if oln.get("vat_treatment") in ("STANDARD", "ZERO_RATED", "EXEMPT") or oln.get("line_taxable_base") is not None:
                orig_l_tax_b = quant(decimal_value(oln.get("line_taxable_base", 0)), 4)
                recorded_vat = quant(decimal_value(oln.get("line_vat_base", 0)), 4)
                orig_l_vat_b = recorded_vat if oln.get("is_vat_recoverable", True) else Decimal("0.0000")
                if not oln.get("is_vat_recoverable", True):
                    orig_l_tax_b += recorded_vat  # non-recoverable tax is inventory cost and supplier liability
                orig_l_net_b = quant(orig_l_tax_b + orig_l_vat_b, 4)
                if qty_d == rem_qty_d and prev_qty_d > Decimal("0"):
                    prev_tax_b, prev_vat_b = prev_amounts[olid]
                    line_taxable_b, line_vat_b, line_net_b = remaining_return_amounts(
                        orig_l_tax_b, orig_l_vat_b, prev_tax_b, prev_vat_b)
                else:
                    line_net_b = quant(orig_l_net_b * l_ratio, 4)
                    line_vat_b = quant(orig_l_vat_b * l_ratio, 4)
                    line_taxable_b = quant(line_net_b - line_vat_b, 4)
            else:
                ratio = line_sub_f / inv_subtotal_f
                line_net_b = quant(inv_net_b * ratio, 4)
                line_vat_b = quant(inv_vat_b * ratio, 4)
                line_taxable_b = quant(line_net_b - line_vat_b, 4)

            # Separate allocated landed cost from VAT taxable base (IAS 2):
            # Supplier Debit Note & VAT use invoice taxable base only; Inventory reversal includes allocated landed cost.
            orig_landed_b = quant(decimal_value(oln.get("allocated_landed_cost_base", 0)), 4)
            prior_landed = prev_costs[olid] if prev_qty_d else 0
            if prior_landed is None:
                raise ValueError("تكلفة توريد مرتجع تاريخي غير موثقة؛ يلزم تدقيق المستند قبل ترحيل مرتجع جديد.")
            line_landed_b = cumulative_return_cost(orig_landed_b, orig_qty_d, prev_qty_d, qty_d, prior_landed)
            line_inv_cost_b = quant(line_taxable_b + line_landed_b, 4)
            unit_cost_b = quant(line_inv_cost_b / base_qty_d, 6)

            tot_sub_f += line_sub_f
            tot_taxable_b += line_taxable_b
            tot_vat_b += line_vat_b
            tot_net_b += line_net_b
            tot_landed_b += line_landed_b
            tot_inv_cost_b += line_inv_cost_b

            prepared.append({
                "original_line_id": olid,
                "item_id": int(oln["item_id"]),
                "unit_id": int(oln["unit_id"]),
                "quantity": legacy_exact_number(qty_d, 4),
                "conversion_factor": legacy_exact_number(cf_d, 6),
                "base_quantity": legacy_exact_number(base_qty_d, 4),
                "unit_price_foreign": legacy_exact_number(up_f, 4),
                "line_taxable_base": legacy_exact_number(line_taxable_b, 4),
                "line_vat_base": legacy_exact_number(line_vat_b, 4),
                "line_total_base": legacy_exact_number(line_net_b, 4),
                "line_landed_cost_base": legacy_exact_number(line_landed_b, 4),
                "line_inventory_cost_base": legacy_exact_number(line_inv_cost_b, 4),
                "unit_cost_reversed_base": legacy_exact_number(unit_cost_b, 6),
            })

        tot_sub_f = quant(tot_sub_f, 4)
        tot_taxable_b = quant(tot_taxable_b, 4)
        tot_vat_b = quant(tot_vat_b, 4)
        tot_net_b = quant(tot_net_b, 4)
        tot_net_f = quant(tot_net_b / inv_rate, 4)
        tot_vat_f = quant(tot_vat_b / inv_rate, 4)

        sup_id = int(inv["supplier_id"])
        suppliers = {int(x["supplier_id"]): x for x in self.purchasing.list_suppliers(include_inactive=True)}
        sup = suppliers[sup_id]
        cash_box_id = int(data["cash_box_id"]) if data.get("cash_box_id") else None
        bank_acc_id = int(data["bank_account_id"]) if data.get("bank_account_id") else None
        debit_refund_acc = self._resolve_refund_account(refund_type, int(sup["account_id"]), cash_box_id, bank_acc_id)

        reason = str(data.get("reason") or "").strip()[:400]
        br_id = int(inv["branch_id"])
        store_id = int(inv["store_id"])
        cur_id = int(inv["currency_id"])

        tot_landed_b = quant(tot_landed_b, 4)
        tot_inv_cost_b = quant(tot_inv_cost_b, 4)

        settings = self.gl.get_settings()
        inv_acc = int(settings.get("INVENTORY_ASSET") or 0)
        vat_in_acc = int(settings.get("VAT_INPUT") or 0)
        cogs_acc = int(settings.get("COGS") or 0)
        if not inv_acc:
            raise ValueError("حساب المخزون السلعي (1105) غير مهيأ.")
        if tot_vat_b > Decimal("0") and not vat_in_acc:
            raise ValueError("حساب ضريبة المدخلات (1107) غير مهيأ.")

        base_cur = next(c for c in self.acct.list_currencies() if c["is_base"])
        base_cur_id = int(base_cur["currency_id"])
        ccs = self.acct.list_cost_centers(include_inactive=False)
        cc_id = int(ccs[0]["cost_center_id"]) if ccs else None

        gl_lines = [
            {
                "account_id": debit_refund_acc, "currency_id": cur_id, "exchange_rate": legacy_exact_number(inv_rate, 6),
                "debit_foreign": legacy_exact_number(tot_net_f), "credit_foreign": 0.0,
                "line_notes": f"إشعار مدين / تسوية مرتجع مشتريات ({refund_type}) — {sup['supplier_name']}",
            },
            {
                "account_id": inv_acc, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": 0.0, "credit_foreign": legacy_exact_number(tot_inv_cost_b),
                "line_notes": f"تخفيض المخزون لمرتجع مشتريات الفاتورة {inv['invoice_no']}",
            },
        ]
        if tot_landed_b > Decimal("0"):
            if not cogs_acc:
                raise ValueError("حساب تكلفة البضاعة المباعة (COGS) غير مهيأ لتسوية فرق تكلفة التوريد في المرتجع.")
            gl_lines.append({
                "account_id": cogs_acc, "cost_center_id": cc_id, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": legacy_exact_number(tot_landed_b), "credit_foreign": 0.0,
                "line_notes": f"فرق تكلفة توريد غير مستردة لمرتجع الفاتورة {inv['invoice_no']}",
            })
        if tot_vat_b > Decimal("0"):
            gl_lines.append({
                "account_id": vat_in_acc, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": 0.0, "credit_foreign": legacy_exact_number(tot_vat_b),
                "line_notes": f"عكس ضريبة مدخلات لمرتجع الفاتورة {inv['invoice_no']}",
            })

        stock_payload = {
            "trans_type": "OUT",
            "trans_date": ret_date,
            "from_store_id": store_id,
            "_skip_gl_autopost": True,
            "_lot_origin": {"kind":"Purchase","invoice_id":orig_inv_id},
            "_lot_return_rows": data.get("lot_returns"),
            "notes": f"مرتجع مشتريات آلي للفاتورة ({inv['invoice_no']}) {reason}".strip(),
            "lines": [
                {"item_id": pl["item_id"], "unit_id": pl["unit_id"], "quantity": pl["quantity"]}
                for pl in prepared
            ],
        }

        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if self.is_demo:
            stock_res = self.ops.save_transaction(stock_payload, actor_id=actor_id)
            stock_trans_id = int(stock_res.get("trans_id") or stock_res.get("transaction", {}).get("trans_id") or 0)
            jv = self.gl.create_journal(
                journal_date=ret_date,
                description=f"مرتجع مشتريات للفاتورة {inv['invoice_no']} — {sup['supplier_name']}",
                lines=gl_lines, actor_id=actor_id, branch_id=br_id,
                source_module="PURCH_RET", status_val="POSTED",
            )
            jv_id = int(jv["journal_id"])
            for pl in prepared:
                cur_c = self.purchasing.get_item_cost(pl["item_id"])
                self.purchasing._update_item_wac(
                    pl["item_id"], -pl["base_quantity"], -pl["line_inventory_cost_base"],
                    cur_c.get("last_purchase_cost_base", pl["unit_cost_reversed_base"]),
                )
            s: DemoDataStore = self.store  # type: ignore
            new_id = max((int(x["return_id"]) for x in s.purchase_returns), default=0) + 1  # type: ignore
            ret_no = f"PR-{ret_date[:4]}-{new_id:06d}"
            rec = {
                "return_id": new_id, "return_no": ret_no, "return_date": ret_date,
                "original_invoice_id": orig_inv_id, "original_invoice_no": inv["invoice_no"],
                "supplier_id": sup_id, "supplier_name": sup["supplier_name"],
                "branch_id": br_id, "store_id": store_id, "currency_id": cur_id,
                "exchange_rate": legacy_exact_number(inv_rate, 6), "refund_type": refund_type,
                "cash_box_id": cash_box_id, "bank_account_id": bank_acc_id,
                "subtotal_foreign": legacy_exact_number(tot_sub_f), "vat_amount_foreign": legacy_exact_number(tot_vat_f),
                "net_total_foreign": legacy_exact_number(tot_net_f), "taxable_base": legacy_exact_number(tot_taxable_b),
                "vat_amount_base": legacy_exact_number(tot_vat_b), "net_total_base": legacy_exact_number(tot_net_b),
                "landed_cost_reversed_base": legacy_exact_number(tot_landed_b),
                "inventory_cost_reversed_base": legacy_exact_number(tot_inv_cost_b),
                "status": "POSTED", "stock_trans_id": stock_trans_id, "journal_id": jv_id,
                "reason": reason, "created_by": actor_id, "created_at": now_iso,
            }
            s.purchase_returns.append(rec)  # type: ignore
            next_lid = max((int(x["return_line_id"]) for x in s.purchase_return_lines), default=0) + 1  # type: ignore
            ret_lines_saved = []
            for i, pl in enumerate(prepared):
                row = {"return_line_id": next_lid + i, "return_id": new_id, **pl}
                s.purchase_return_lines.append(row)  # type: ignore
                ret_lines_saved.append(row)
            self.store.write_audit_log("PurchaseReturns", new_id, "ADD", f"{ret_no} مرتجع مشتريات بمبلغ {legacy_exact_number(tot_net_b):,.2f}", actor_id)
            return {**rec, "lines": ret_lines_saved}

        sql_store: SqlServerDataStore = self.store  # type: ignore
        conn = sql_store._connect()
        owns_conn = not isinstance(conn, BorrowedConnection)
        try:
            cur = conn.cursor()
            locked_ret_map = self._returned_qty_map("PURCHASE", orig_inv_id, conn=conn, for_update=True)
            for pl in prepared:
                olid = pl["original_line_id"]
                orig_q = quant(decimal_value(orig_line_map[olid]["quantity"]), 4)
                rem_q = quant(orig_q - locked_ret_map.get(olid, Decimal("0.0000")), 4)
                if quant(decimal_value(pl["quantity"]), 4) > rem_q:
                    raise ValueError(f"الكمية المرتجعة تتجاوز المتبقي القابل للإرجاع ({rem_q}) بعد التحديث المتزامن.")

            stock_res = self.ops.save_transaction(stock_payload, actor_id=actor_id, conn=conn)
            stock_trans_id = int(stock_res.get("trans_id") or stock_res.get("transaction", {}).get("trans_id") or 0)
            jv = self.gl.create_journal(
                journal_date=ret_date,
                description=f"مرتجع مشتريات للفاتورة {inv['invoice_no']} — {sup['supplier_name']}",
                lines=gl_lines, actor_id=actor_id, branch_id=br_id,
                source_module="PURCH_RET", status_val="POSTED", conn=conn,
            )
            jv_id = int(jv["journal_id"])
            for pl in prepared:
                cur_c = self.purchasing.get_item_cost(pl["item_id"], conn=conn, for_update=True)
                self.purchasing._update_item_wac(
                    pl["item_id"], -pl["base_quantity"], -pl["line_inventory_cost_base"],
                    cur_c.get("last_purchase_cost_base", pl["unit_cost_reversed_base"]), conn=conn,
                )
            cur.execute("SELECT ISNULL(MAX(ReturnId), 0) + 1 FROM dbo.PurchaseReturns WITH (UPDLOCK, HOLDLOCK);")
            seq = int(cur.fetchone()[0])
            ret_no = f"PR-{ret_date[:4]}-{seq:06d}"
            cur.execute(
                """
                INSERT INTO dbo.PurchaseReturns
                    (ReturnNo, ReturnDate, OriginalInvoiceId, SupplierId, BranchId, StoreId,
                     CurrencyId, ExchangeRate, RefundType, CashBoxId, BankAccountId,
                     SubtotalForeign, VatAmountForeign, NetTotalForeign,
                     TaxableBase, VatAmountBase, NetTotalBase,
                     Status, StockTransId, JournalId, Reason, CreatedBy)
                OUTPUT INSERTED.ReturnId
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, N'POSTED', ?, ?, ?, ?);
                """,
                (
                    ret_no, ret_date, orig_inv_id, sup_id, br_id, store_id,
                    cur_id, legacy_exact_number(inv_rate, 6), refund_type, cash_box_id, bank_acc_id,
                    legacy_exact_number(tot_sub_f), legacy_exact_number(tot_vat_f), legacy_exact_number(tot_net_f),
                    legacy_exact_number(tot_taxable_b), legacy_exact_number(tot_vat_b), legacy_exact_number(tot_net_b),
                    stock_trans_id or None, jv_id, reason, actor_id,
                ),
            )
            new_id = int(cur.fetchone()[0])
            for pl in prepared:
                cur.execute(
                    """
                    INSERT INTO dbo.PurchaseReturnLines
                        (ReturnId, OriginalLineId, ItemId, UnitId, Quantity, ConversionFactor, BaseQuantity,
                         UnitPriceForeign, LineTaxableBase, LineVatBase, LineTotalBase, UnitCostReversedBase, LineInventoryCostBase)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        new_id, pl["original_line_id"], pl["item_id"], pl["unit_id"], pl["quantity"],
                        pl["conversion_factor"], pl["base_quantity"], pl["unit_price_foreign"],
                        pl["line_taxable_base"], pl["line_vat_base"], pl["line_total_base"],
                        pl["unit_cost_reversed_base"], quant(pl["line_inventory_cost_base"]),
                    ),
                )
            self.store.write_audit_log("PurchaseReturns", new_id, "ADD", f"{ret_no} مرتجع مشتريات بمبلغ {legacy_exact_number(tot_net_b):,.2f}", actor_id, conn=conn)
            result = {
                "return_id": new_id, "return_no": ret_no, "return_date": ret_date,
                "original_invoice_id": orig_inv_id, "original_invoice_no": inv["invoice_no"],
                "supplier_id": sup_id, "supplier_name": sup["supplier_name"],
                "refund_type": refund_type, "taxable_base": legacy_exact_number(tot_taxable_b),
                "vat_amount_base": legacy_exact_number(tot_vat_b), "net_total_base": legacy_exact_number(tot_net_b),
                "landed_cost_reversed_base": legacy_exact_number(tot_landed_b),
                "inventory_cost_reversed_base": legacy_exact_number(tot_inv_cost_b),
                "status": "POSTED", "stock_trans_id": stock_trans_id, "journal_id": jv_id, "reason": reason,
            }
            if owns_conn:
                conn.commit()
            return result
        except Exception:
            if owns_conn:
                conn.rollback()
            raise
        finally:
            if owns_conn:
                conn.close()

    # ------------------------------------------------------------------
    # Historical Reads (Always Allowed Even When mod_returns=False)
    # ------------------------------------------------------------------
    def list_sales_returns(self, invoice_id: Optional[int] = None) -> List[Dict[str, Any]]:
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            rows = [
                dict(r) for r in s.sales_returns  # type: ignore
                if invoice_id is None or int(r["original_invoice_id"]) == int(invoice_id)
            ]
            rows.sort(key=lambda x: int(x["return_id"]), reverse=True)
            return rows
        with self.store.connect() as conn:  # type: ignore
            cur = conn.cursor()
            where = "WHERE sr.OriginalInvoiceId = ?" if invoice_id is not None else ""
            params = (int(invoice_id),) if invoice_id is not None else ()
            cur.execute(
                f"""
                SELECT sr.ReturnId, sr.ReturnNo, CONVERT(NVARCHAR(10), sr.ReturnDate, 23),
                       sr.OriginalInvoiceId, si.InvoiceNo, sr.CustomerId, c.CustomerName,
                       sr.RefundType, sr.TaxableBase, sr.VatAmountBase, sr.NetTotalBase,
                       sr.TotalCogsReversedBase, sr.Status, sr.JournalId, sr.Reason
                FROM dbo.SalesReturns sr
                INNER JOIN dbo.SalesInvoices si ON si.InvoiceId = sr.OriginalInvoiceId
                INNER JOIN dbo.Customers c ON c.CustomerId = sr.CustomerId
                {where}
                ORDER BY sr.ReturnId DESC;
                """,
                params,
            )
            return [
                {
                    "return_id": int(r[0]), "return_no": str(r[1]), "return_date": str(r[2]),
                    "original_invoice_id": int(r[3]), "original_invoice_no": str(r[4]),
                    "customer_id": int(r[5]), "customer_name": str(r[6]),
                    "refund_type": str(r[7]), "taxable_base": float(r[8]),
                    "vat_amount_base": float(r[9]), "net_total_base": float(r[10]),
                    "total_cogs_reversed_base": float(r[11]), "status": str(r[12]),
                    "journal_id": int(r[13]) if r[13] else None, "reason": str(r[14] or ""),
                }
                for r in cur.fetchall()
            ]

    def list_purchase_returns(self, invoice_id: Optional[int] = None) -> List[Dict[str, Any]]:
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            rows = [
                dict(r) for r in s.purchase_returns  # type: ignore
                if invoice_id is None or int(r["original_invoice_id"]) == int(invoice_id)
            ]
            rows.sort(key=lambda x: int(x["return_id"]), reverse=True)
            return rows
        with self.store.connect() as conn:  # type: ignore
            cur = conn.cursor()
            where = "WHERE pr.OriginalInvoiceId = ?" if invoice_id is not None else ""
            params = (int(invoice_id),) if invoice_id is not None else ()
            cur.execute(
                f"""
                SELECT pr.ReturnId, pr.ReturnNo, CONVERT(NVARCHAR(10), pr.ReturnDate, 23),
                       pr.OriginalInvoiceId, pi.InvoiceNo, pr.SupplierId, s.SupplierName,
                       pr.RefundType, pr.TaxableBase, pr.VatAmountBase, pr.NetTotalBase,
                       pr.Status, pr.JournalId, pr.Reason
                FROM dbo.PurchaseReturns pr
                INNER JOIN dbo.PurchaseInvoices pi ON pi.InvoiceId = pr.OriginalInvoiceId
                INNER JOIN dbo.Suppliers s ON s.SupplierId = pr.SupplierId
                {where}
                ORDER BY pr.ReturnId DESC;
                """,
                params,
            )
            return [
                {
                    "return_id": int(r[0]), "return_no": str(r[1]), "return_date": str(r[2]),
                    "original_invoice_id": int(r[3]), "original_invoice_no": str(r[4]),
                    "supplier_id": int(r[5]), "supplier_name": str(r[6]),
                    "refund_type": str(r[7]), "taxable_base": float(r[8]),
                    "vat_amount_base": float(r[9]), "net_total_base": float(r[10]),
                    "status": str(r[11]), "journal_id": int(r[12]) if r[12] else None,
                    "reason": str(r[13] or ""),
                }
                for r in cur.fetchall()
            ]

    # ------------------------------------------------------------------
    # Reverse Sales Return & Purchase Return (v19.0.1-rc2 Single-Owner Transaction)
    # ------------------------------------------------------------------
    @financial_operation
    def reverse_sales_return(self, return_id: int, reversal_date: str, reason: str, actor_id: int) -> Dict[str, Any]:
        rdate = validate_iso_date(reversal_date, "تاريخ عكس مرتجع المبيعات")
        clean_reason = str(reason or "").strip()[:300]
        if not clean_reason:
            raise ValueError("يجب ذكر سبب عكس مرتجع المبيعات.")
        # Validate fiscal period is open for reversal date
        self.gl._resolve_open_period(rdate, skip_window=True)

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            ret = next((x for x in s.sales_returns if int(x["return_id"]) == int(return_id)), None)  # type: ignore
            if not ret:
                raise LookupError(f"مرتجع المبيعات رقم #{return_id} غير موجود.")
            if ret.get("status") != "POSTED":
                raise ValueError("مرتجع المبيعات معكوس أو غير مرحّل مسبقًا.")
            if rdate < str(ret["return_date"])[:10]:
                raise ValueError("تاريخ عكس المرتجع لا يمكن أن يسبق تاريخ المرتجع الأصلي.")
            rlines = [ln for ln in s.sales_return_lines if int(ln["return_id"]) == int(return_id)]  # type: ignore
            st_res = self.ops.save_transaction(
                {
                    "trans_type": "OUT", "trans_date": rdate, "from_store_id": int(ret["store_id"]),
                    "_skip_gl_autopost": True, "_lot_unsupported": True,
                    "notes": f"عكس مرتجع مبيعات {ret['return_no']}: {clean_reason}",
                    "lines": [{"item_id": int(l["item_id"]), "unit_id": int(l["unit_id"]), "quantity": float(l["quantity"])} for l in rlines],
                },
                actor_id=actor_id,
            )
            rev_st_id = int(st_res.get("trans_id") or st_res.get("transaction", {}).get("trans_id") or 0)
            rev_jv = self.gl.reverse_journal(int(ret["journal_id"]), rdate, f"عكس مرتجع مبيعات {ret['return_no']}: {clean_reason}", actor_id)
            rev_jv_id = int(rev_jv["journal_id"])
            for l in rlines:
                cur_c = self.purchasing.get_item_cost(int(l["item_id"]))
                self.purchasing._update_item_wac(
                    int(l["item_id"]), -float(l["base_quantity"]), -float(l["line_cogs_reversed_base"]),
                    cur_c.get("last_purchase_cost_base", float(l["unit_wac_base"])),
                )
            ret["status"] = "REVERSED"
            ret["reversal_date"] = rdate
            ret["reversal_journal_id"] = rev_jv_id
            ret["reversal_stock_trans_id"] = rev_st_id
            self.store.write_audit_log("SalesReturns", int(return_id), "REVERSE", f"عكس {ret['return_no']}: {clean_reason}", actor_id)
            return dict(ret)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        conn = sql_store._connect()
        owns_conn = not isinstance(conn, BorrowedConnection)
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT ReturnNo, CONVERT(NVARCHAR(10), ReturnDate, 23), StoreId, JournalId, Status, StockTransId FROM dbo.SalesReturns WITH (UPDLOCK, HOLDLOCK) WHERE ReturnId=?;",
                (int(return_id),),
            )
            r = cur.fetchone()
            if not r:
                raise LookupError(f"مرتجع المبيعات رقم #{return_id} غير موجود.")
            if str(r[4]) != "POSTED":
                raise ValueError("مرتجع المبيعات معكوس أو غير مرحّل مسبقًا.")
            if rdate < str(r[1]):
                raise ValueError("تاريخ عكس المرتجع لا يمكن أن يسبق تاريخ المرتجع الأصلي.")
            cur.execute(
                "SELECT ItemId, UnitId, Quantity, BaseQuantity, UnitWacBase, LineCogsReversedBase FROM dbo.SalesReturnLines WHERE ReturnId=?;",
                (int(return_id),),
            )
            rlines = cur.fetchall()
            st_res = self.ops.save_transaction(
                {
                    "trans_type": "OUT", "trans_date": rdate, "from_store_id": int(r[2]),
                    "_skip_gl_autopost": True, "_lot_reverse_trans": r[5], "_lot_unsupported": not r[5], "notes": f"عكس مرتجع مبيعات {r[0]}: {clean_reason}",
                    "lines": [{"item_id": int(l[0]), "unit_id": int(l[1]), "quantity": float(l[2])} for l in rlines],
                },
                actor_id=actor_id,
                conn=conn,
            )
            rev_st_id = int(st_res.get("trans_id") or st_res.get("transaction", {}).get("trans_id") or 0)
            rev_jv = self.gl.reverse_journal(
                int(r[3]), rdate, f"عكس مرتجع مبيعات {r[0]}: {clean_reason}", actor_id, conn=conn,
            )
            rev_jv_id = int(rev_jv["journal_id"])
            for l in rlines:
                cur_c = self.purchasing.get_item_cost(int(l[0]), conn=conn, for_update=True)
                self.purchasing._update_item_wac(
                    int(l[0]), -float(l[3]), -float(l[5]),
                    cur_c.get("last_purchase_cost_base", float(l[4])),
                    conn=conn,
                )
            cur.execute(
                "UPDATE dbo.SalesReturns SET Status=N'REVERSED', ReversalDate=?, ReversalJournalId=?, ReversalStockTransId=? WHERE ReturnId=? AND Status=N'POSTED';",
                (rdate, rev_jv_id, rev_st_id, int(return_id)),
            )
            if getattr(cur, "rowcount", 1) == 0:
                raise ValueError("مرتجع المبيعات معكوس مسبقًا بالتزامن.")
            self.store.write_audit_log("SalesReturns", int(return_id), "REVERSE", f"عكس {r[0]}: {clean_reason}", actor_id, conn=conn)
            cur.execute(
                "SELECT ReturnId, ReturnNo, Status, CONVERT(NVARCHAR(10), ReversalDate, 23), ReversalJournalId, ReversalStockTransId FROM dbo.SalesReturns WHERE ReturnId=?;",
                (int(return_id),),
            )
            chk = cur.fetchone()
            if owns_conn:
                conn.commit()
            return {
                "return_id": int(chk[0]) if chk else int(return_id),
                "return_no": str(chk[1]) if chk else str(r[0]),
                "status": str(chk[2]) if chk else "REVERSED",
                "reversal_date": str(chk[3]) if chk else rdate,
                "reversal_journal_id": int(chk[4]) if (chk and chk[4] is not None) else rev_jv_id,
                "reversal_stock_trans_id": int(chk[5]) if (chk and chk[5] is not None) else rev_st_id,
            }
        except Exception:
            if owns_conn:
                conn.rollback()
            raise
        finally:
            if owns_conn:
                conn.close()

    @financial_operation
    def reverse_purchase_return(self, return_id: int, reversal_date: str, reason: str, actor_id: int) -> Dict[str, Any]:
        rdate = validate_iso_date(reversal_date, "تاريخ عكس مرتجع المشتريات")
        clean_reason = str(reason or "").strip()[:300]
        if not clean_reason:
            raise ValueError("يجب ذكر سبب عكس مرتجع المشتريات.")
        # Validate fiscal period is open for reversal date
        self.gl._resolve_open_period(rdate, skip_window=True)

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            ret = next((x for x in s.purchase_returns if int(x["return_id"]) == int(return_id)), None)  # type: ignore
            if not ret:
                raise LookupError(f"مرتجع المشتريات رقم #{return_id} غير موجود.")
            if ret.get("status") != "POSTED":
                raise ValueError("مرتجع المشتريات معكوس أو غير مرحّل مسبقًا.")
            if rdate < str(ret["return_date"])[:10]:
                raise ValueError("تاريخ عكس المرتجع لا يمكن أن يسبق تاريخ المرتجع الأصلي.")
            rlines = [ln for ln in s.purchase_return_lines if int(ln["return_id"]) == int(return_id)]  # type: ignore
            st_res = self.ops.save_transaction(
                {
                    "trans_type": "IN", "trans_date": rdate, "to_store_id": int(ret["store_id"]),
                    "_skip_gl_autopost": True, "_lot_unsupported": True,
                    "notes": f"عكس مرتجع مشتريات {ret['return_no']}: {clean_reason}",
                    "lines": [{"item_id": int(l["item_id"]), "unit_id": int(l["unit_id"]), "quantity": float(l["quantity"])} for l in rlines],
                },
                actor_id=actor_id,
            )
            rev_st_id = int(st_res.get("trans_id") or st_res.get("transaction", {}).get("trans_id") or 0)
            rev_jv = self.gl.reverse_journal(int(ret["journal_id"]), rdate, f"عكس مرتجع مشتريات {ret['return_no']}: {clean_reason}", actor_id)
            rev_jv_id = int(rev_jv["journal_id"])
            for l in rlines:
                cur_c = self.purchasing.get_item_cost(int(l["item_id"]))
                inv_cost_restore = legacy_exact_number(l["line_inventory_cost_base"]) if l.get("line_inventory_cost_base") is not None else None
                if inv_cost_restore is None:
                    original = next(x for x in self.purchasing.get_purchase_invoice(ret["original_invoice_id"])["lines"] if x["line_id"] == l["original_line_id"])
                    if decimal_value(original["allocated_landed_cost_base"]) != 0:
                        raise ValueError("تكلفة مرتجع تاريخي غير موثقة؛ يلزم التدقيق قبل العكس.")
                    inv_cost_restore = legacy_exact_number(l["line_taxable_base"])
                self.purchasing._update_item_wac(
                    int(l["item_id"]), float(l["base_quantity"]), inv_cost_restore,
                    cur_c.get("last_purchase_cost_base", float(l["unit_cost_reversed_base"])),
                )
            ret["status"] = "REVERSED"
            ret["reversal_date"] = rdate
            ret["reversal_journal_id"] = rev_jv_id
            ret["reversal_stock_trans_id"] = rev_st_id
            self.store.write_audit_log("PurchaseReturns", int(return_id), "REVERSE", f"عكس {ret['return_no']}: {clean_reason}", actor_id)
            return dict(ret)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        conn = sql_store._connect()
        owns_conn = not isinstance(conn, BorrowedConnection)
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT ReturnNo, CONVERT(NVARCHAR(10), ReturnDate, 23), StoreId, JournalId, Status, StockTransId FROM dbo.PurchaseReturns WITH (UPDLOCK, HOLDLOCK) WHERE ReturnId=?;",
                (int(return_id),),
            )
            r = cur.fetchone()
            if not r:
                raise LookupError(f"مرتجع المشتريات رقم #{return_id} غير موجود.")
            if str(r[4]) != "POSTED":
                raise ValueError("مرتجع المشتريات معكوس أو غير مرحّل مسبقًا.")
            if rdate < str(r[1]):
                raise ValueError("تاريخ عكس المرتجع لا يمكن أن يسبق تاريخ المرتجع الأصلي.")
            cur.execute(
                """SELECT L.ItemId,L.UnitId,L.Quantity,L.BaseQuantity,L.UnitCostReversedBase,L.LineTaxableBase,
                          CASE WHEN L.LineInventoryCostBase IS NOT NULL THEN L.LineInventoryCostBase
                               WHEN O.AllocatedLandedCostBase=0 THEN L.LineTaxableBase ELSE NULL END
                   FROM dbo.PurchaseReturnLines L JOIN dbo.PurchaseInvoiceLines O ON O.LineId=L.OriginalLineId
                   WHERE L.ReturnId=?;""",
                (int(return_id),),
            )
            rlines = cur.fetchall()
            if not rlines or any(l[6] is None for l in rlines):
                raise ValueError("تكلفة مرتجع تاريخي غير موثقة؛ يلزم التدقيق قبل العكس.")
            st_res = self.ops.save_transaction(
                {
                    "trans_type": "IN", "trans_date": rdate, "to_store_id": int(r[2]),
                    "_skip_gl_autopost": True, "_lot_reverse_trans": r[5], "_lot_unsupported": not r[5], "notes": f"عكس مرتجع مشتريات {r[0]}: {clean_reason}",
                    "lines": [{"item_id": int(l[0]), "unit_id": int(l[1]), "quantity": float(l[2])} for l in rlines],
                },
                actor_id=actor_id,
                conn=conn,
            )
            rev_st_id = int(st_res.get("trans_id") or st_res.get("transaction", {}).get("trans_id") or 0)
            rev_jv = self.gl.reverse_journal(
                int(r[3]), rdate, f"عكس مرتجع مشتريات {r[0]}: {clean_reason}", actor_id, conn=conn,
            )
            rev_jv_id = int(rev_jv["journal_id"])
            for l in rlines:
                cur_c = self.purchasing.get_item_cost(int(l[0]), conn=conn, for_update=True)
                inv_cost_restore = legacy_exact_number(l[6])
                self.purchasing._update_item_wac(
                    int(l[0]), float(l[3]), inv_cost_restore,
                    cur_c.get("last_purchase_cost_base", float(l[4])),
                    conn=conn,
                )
            cur.execute(
                "UPDATE dbo.PurchaseReturns SET Status=N'REVERSED', ReversalDate=?, ReversalJournalId=?, ReversalStockTransId=? WHERE ReturnId=? AND Status=N'POSTED';",
                (rdate, rev_jv_id, rev_st_id, int(return_id)),
            )
            if getattr(cur, "rowcount", 1) == 0:
                raise ValueError("مرتجع المشتريات معكوس مسبقًا بالتزامن.")
            self.store.write_audit_log("PurchaseReturns", int(return_id), "REVERSE", f"عكس {r[0]}: {clean_reason}", actor_id, conn=conn)
            cur.execute(
                "SELECT ReturnId, ReturnNo, Status, CONVERT(NVARCHAR(10), ReversalDate, 23), ReversalJournalId, ReversalStockTransId FROM dbo.PurchaseReturns WHERE ReturnId=?;",
                (int(return_id),),
            )
            chk = cur.fetchone()
            if owns_conn:
                conn.commit()
            return {
                "return_id": int(chk[0]) if chk else int(return_id),
                "return_no": str(chk[1]) if chk else str(r[0]),
                "status": str(chk[2]) if chk else "REVERSED",
                "reversal_date": str(chk[3]) if chk else rdate,
                "reversal_journal_id": int(chk[4]) if (chk and chk[4] is not None) else rev_jv_id,
                "reversal_stock_trans_id": int(chk[5]) if (chk and chk[5] is not None) else rev_st_id,
            }
        except Exception:
            if owns_conn:
                conn.rollback()
            raise
        finally:
            if owns_conn:
                conn.close()
