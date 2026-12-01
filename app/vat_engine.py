"""v19.0 Phase 2 — Value Added Tax (VAT) Calculation Engine & VAT Return Reporting Service.

Authoritative Accounting Compliance:
- IFRS 15: Output VAT collected on behalf of tax authorities is excluded from Sales Revenue (4101)
  and credited to Output VAT Liability (210401).
- IAS 2: Recoverable Input VAT on purchases is excluded from Inventory Cost / WAC (1105)
  and debited to Input VAT Recoverable Asset (1107).
- Exact Decimal arithmetic with ROUND_HALF_UP via app.amounts guarantees zero DR/CR rounding drift.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from .amounts import allocate_amount, decimal_value, quant
from .db import DataStore, DemoDataStore


VALID_VAT_MODES = ("DISABLED", "EXCLUSIVE", "INCLUSIVE")
VALID_VAT_TREATMENTS = ("STANDARD", "ZERO_RATED", "EXEMPT", "DISABLED")

VAT_TREATMENT_AR = {
    "STANDARD": "خاضع بالنسبة القياسية",
    "ZERO_RATED": "خاضع بنسبة 0% (صفري)",
    "EXEMPT": "معفى من الضريبة",
    "DISABLED": "بدون ضريبة (غير مفعّل)",
}

VAT_MODE_AR = {
    "DISABLED": "معطّل",
    "EXCLUSIVE": "السعر غير شامل للضريبة",
    "INCLUSIVE": "السعر شامل للضريبة",
}


def compute_invoice_vat(
    *,
    subtotal_foreign: Any,
    discount_foreign: Any,
    exchange_rate: Any,
    policies_values: Optional[Dict[str, Any]] = None,
    requested_vat_mode: Optional[str] = None,
    requested_vat_treatment: Optional[str] = None,
    requested_vat_rate: Optional[Any] = None,
    manual_tax_foreign: Any = 0,
) -> Dict[str, Any]:
    """Compute exact VAT breakdown for a Sales or Purchase invoice.

    Returns:
      - vat_enabled: bool
      - vat_mode: DISABLED | EXCLUSIVE | INCLUSIVE
      - vat_treatment: STANDARD | ZERO_RATED | EXEMPT | DISABLED
      - vat_rate: float (4dp)
      - taxable_foreign: float (4dp)
      - vat_foreign: float (4dp)
      - net_total_foreign: float (4dp)
      - taxable_base: float (4dp)
      - vat_amount_base: float (4dp)
      - net_total_base: float (4dp)
    """
    sub_d = quant(decimal_value(subtotal_foreign), 4)
    disc_d = quant(decimal_value(discount_foreign), 4)
    rate_fx = quant(decimal_value(exchange_rate), 6)
    manual_tax_d = quant(decimal_value(manual_tax_foreign or 0), 4)

    if rate_fx <= Decimal("0"):
        raise ValueError("سعر الصرف يجب أن يكون موجبًا.")
    if disc_d > sub_d:
        raise ValueError("الخصم لا يمكن أن يتجاوز المجموع الفرعي للفاتورة.")

    pvals = policies_values or {}
    mod_vat = bool(pvals.get("mod_vat", False))
    pol_mode = str(pvals.get("vat_mode") or "DISABLED").strip().upper()
    pol_rate = quant(decimal_value(pvals.get("default_vat_rate", "0.0000")), 4)

    req_mode = str(requested_vat_mode).strip().upper() if requested_vat_mode else None
    req_treat = str(requested_vat_treatment).strip().upper() if requested_vat_treatment else None

    if req_mode is not None and req_mode not in VALID_VAT_MODES:
        raise ValueError(f"نمط الضريبة غير صالح: {req_mode}. المسموح: {', '.join(VALID_VAT_MODES)}.")
    if req_treat is not None and req_treat not in VALID_VAT_TREATMENTS:
        raise ValueError(f"المعالجة الضريبية غير صالحة: {req_treat}. المسموح: {', '.join(VALID_VAT_TREATMENTS)}.")

    # Enforce Phase 1 policy gate when mod_vat is disabled
    if not mod_vat:
        if req_mode in ("EXCLUSIVE", "INCLUSIVE") or (
            requested_vat_rate is not None and decimal_value(requested_vat_rate) > Decimal("0")
        ):
            raise ValueError(
                "وحدة ضريبة القيمة المضافة (VAT) معطّلة في إعدادات المنشأة؛ يرجى تفعيلها أولًا من شاشة إعدادات المنشأة."
            )
        # Backward-compatible RC1 path when VAT module is disabled
        net_f = quant(sub_d - disc_d + manual_tax_d, 4)
        net_b = quant(net_f * rate_fx, 4)
        return {
            "vat_enabled": False,
            "vat_mode": "DISABLED",
            "vat_treatment": "DISABLED",
            "vat_rate": 0.0,
            "taxable_foreign": float(quant(sub_d - disc_d, 4)),
            "vat_foreign": float(manual_tax_d),
            "net_total_foreign": float(net_f),
            "taxable_base": float(net_b),
            "vat_amount_base": 0.0,
            "net_total_base": float(net_b),
        }

    # mod_vat is True
    eff_mode = req_mode or pol_mode
    if eff_mode == "DISABLED":
        net_f = quant(sub_d - disc_d + manual_tax_d, 4)
        net_b = quant(net_f * rate_fx, 4)
        return {
            "vat_enabled": False,
            "vat_mode": "DISABLED",
            "vat_treatment": "DISABLED",
            "vat_rate": 0.0,
            "taxable_foreign": float(quant(sub_d - disc_d, 4)),
            "vat_foreign": float(manual_tax_d),
            "net_total_foreign": float(net_f),
            "taxable_base": float(net_b),
            "vat_amount_base": 0.0,
            "net_total_base": float(net_b),
        }

    eff_treat = req_treat or "STANDARD"
    if eff_treat == "DISABLED":
        eff_treat = "STANDARD"

    after_disc_d = quant(sub_d - disc_d, 4)

    if eff_treat in ("ZERO_RATED", "EXEMPT"):
        eff_rate = Decimal("0.0000")
        taxable_f = after_disc_d
        vat_f = Decimal("0.0000")
        net_f = after_disc_d
    else:
        if requested_vat_rate is not None:
            eff_rate = quant(decimal_value(requested_vat_rate), 4)
        else:
            eff_rate = pol_rate
        if eff_rate < Decimal("0") or eff_rate > Decimal("100"):
            raise ValueError("نسبة ضريبة القيمة المضافة يجب أن تكون بين 0% و100%.")

        if eff_mode == "EXCLUSIVE":
            taxable_f = after_disc_d
            vat_f = quant((taxable_f * eff_rate) / Decimal("100"), 4)
            net_f = quant(taxable_f + vat_f, 4)
        else:
            # INCLUSIVE: after_disc_d already includes VAT
            net_f = after_disc_d
            divisor = Decimal("1") + (eff_rate / Decimal("100"))
            taxable_f = quant(net_f / divisor, 4)
            vat_f = quant(net_f - taxable_f, 4)

    # Convert to base currency guaranteeing exact reconciliation: taxable_base + vat_amount_base == net_total_base
    net_b = quant(net_f * rate_fx, 4)
    vat_b = quant(vat_f * rate_fx, 4)
    taxable_b = quant(net_b - vat_b, 4)

    return {
        "vat_enabled": True,
        "vat_mode": eff_mode,
        "vat_treatment": eff_treat,
        "vat_rate": float(eff_rate),
        "taxable_foreign": float(taxable_f),
        "vat_foreign": float(vat_f),
        "net_total_foreign": float(net_f),
        "taxable_base": float(taxable_b),
        "vat_amount_base": float(vat_b),
        "net_total_base": float(net_b),
    }




def _normalize_treatment(raw: Optional[str]) -> Optional[str]:
    if raw is None or str(raw).strip() == "":
        return None
    t = str(raw).strip().upper()
    if t == "ZERO":
        t = "ZERO_RATED"
    if t not in VALID_VAT_TREATMENTS:
        raise ValueError(f"تصنيف ضريبة السطر غير صالح: {raw}. القيم المسموحة: STANDARD، ZERO_RATED، EXEMPT.")
    return t


def compute_lines_vat(
    *,
    lines: List[Dict[str, Any]],
    discount_foreign: Any,
    exchange_rate: Any,
    policies_values: Optional[Dict[str, Any]] = None,
    header_vat_mode: Optional[str] = None,
    header_vat_treatment: Optional[str] = None,
    header_vat_rate: Optional[Any] = None,
    manual_tax_foreign: Any = 0,
    is_purchase: bool = False,
) -> Dict[str, Any]:
    """v19.0.1 Fix 4: Compute exact line-level mixed VAT snapshots (Decimal + ROUND_HALF_UP).

    Guarantees:
      - sum(line_vat_foreign) == header vat_foreign
      - sum(line_vat_base) == header vat_amount_base == GL VAT posting at 4 decimal places
      - Unknown or conflicting line VAT fields (e.g. EXEMPT with rate > 0) raise ValueError (HTTP 400).
    """
    if not lines:
        raise ValueError("يجب وجود سطر واحد على الأقل لاحتساب الضريبة.")

    disc_d = quant(decimal_value(discount_foreign or 0), 4)
    rate_fx = quant(decimal_value(exchange_rate), 6)
    if rate_fx <= Decimal("0"):
        raise ValueError("سعر الصرف يجب أن يكون موجبًا.")

    sub_d = quant(sum((decimal_value(ln["line_total_foreign"]) for ln in lines), Decimal("0")), 4)
    if disc_d > sub_d:
        raise ValueError("الخصم لا يمكن أن يتجاوز المجموع الفرعي للفاتورة.")

    pvals = policies_values or {}
    mod_vat = bool(pvals.get("mod_vat", False))
    pol_mode = str(pvals.get("vat_mode") or "DISABLED").strip().upper()
    pol_rate = quant(decimal_value(pvals.get("default_vat_rate", "0.0000")), 4)

    hdr_mode = str(header_vat_mode).strip().upper() if header_vat_mode else None
    if hdr_mode is not None and hdr_mode not in VALID_VAT_MODES:
        raise ValueError(f"نمط الضريبة غير صالح: {hdr_mode}.")
    hdr_treat = _normalize_treatment(header_vat_treatment)

    weights = [float(ln["line_total_foreign"]) for ln in lines]
    disc_shares = allocate_amount(float(disc_d), weights) if disc_d > Decimal("0") else [0.0] * len(lines)

    # Check if any line explicitly specifies VAT while mod_vat is disabled
    if not mod_vat:
        for idx, ln in enumerate(lines, start=1):
            lt = _normalize_treatment(ln.get("vat_treatment"))
            lm = str(ln.get("vat_mode")).strip().upper() if ln.get("vat_mode") else None
            lr = ln.get("vat_rate")
            if lm in ("EXCLUSIVE", "INCLUSIVE") or (lr is not None and decimal_value(lr) > Decimal("0")):
                raise ValueError(
                    f"السطر ({idx}): وحدة ضريبة القيمة المضافة (VAT) معطّلة في إعدادات المنشأة."
                )
        base_calc = compute_invoice_vat(
            subtotal_foreign=sub_d, discount_foreign=disc_d, exchange_rate=rate_fx,
            policies_values=pvals, requested_vat_mode=hdr_mode,
            requested_vat_treatment=hdr_treat, requested_vat_rate=header_vat_rate,
            manual_tax_foreign=manual_tax_foreign,
        )
        net_shares_b = allocate_amount(base_calc["net_total_base"], weights)
        for ln, d_sh, nb in zip(lines, disc_shares, net_shares_b):
            lf = quant(decimal_value(ln["line_total_foreign"]) - decimal_value(d_sh), 4)
            ln.update({
                "vat_treatment": "DISABLED", "vat_rate": 0.0, "vat_mode": "DISABLED",
                "is_vat_recoverable": True, "line_discount_foreign": float(quant(decimal_value(d_sh), 4)),
                "line_taxable_foreign": float(lf), "line_vat_foreign": 0.0,
                "line_taxable_base": float(quant(decimal_value(nb), 4)), "line_vat_base": 0.0,
            })
        base_calc["recoverable_vat_base"] = 0.0
        base_calc["non_recoverable_vat_base"] = 0.0
        return base_calc

    tot_taxable_f = Decimal("0.0000")
    tot_vat_f = Decimal("0.0000")
    tot_net_f = Decimal("0.0000")
    tot_taxable_b = Decimal("0.0000")
    tot_vat_b = Decimal("0.0000")
    tot_rec_vat_b = Decimal("0.0000")
    tot_nonrec_vat_b = Decimal("0.0000")
    tot_net_b = Decimal("0.0000")
    seen_treatments = set()
    seen_modes = set()
    seen_rates = set()

    for idx, (ln, d_sh) in enumerate(zip(lines, disc_shares), start=1):
        l_mode_raw = ln.get("vat_mode")
        l_mode = str(l_mode_raw).strip().upper() if l_mode_raw else (hdr_mode or pol_mode)
        if l_mode not in VALID_VAT_MODES:
            raise ValueError(f"السطر ({idx}): نمط الضريبة غير صالح ({l_mode}).")

        l_treat = _normalize_treatment(ln.get("vat_treatment")) or hdr_treat or ("STANDARD" if l_mode != "DISABLED" else "DISABLED")
        if l_mode == "DISABLED":
            l_treat = "DISABLED"

        l_rate_raw = ln.get("vat_rate")
        # Reject conflicting treatment + positive rate (e.g. EXEMPT with 15%)
        if l_treat in ("EXEMPT", "ZERO_RATED", "DISABLED"):
            if l_rate_raw is not None and decimal_value(l_rate_raw) > Decimal("0"):
                raise ValueError(f"السطر ({idx}): تعارض في الضريبة — لا يجوز تحديد نسبة موجبة ({l_rate_raw}%) لسطر {l_treat}.")
            eff_rate = Decimal("0.0000")
        else:
            if l_rate_raw is not None:
                eff_rate = quant(decimal_value(l_rate_raw), 4)
            elif header_vat_rate is not None:
                eff_rate = quant(decimal_value(header_vat_rate), 4)
            else:
                eff_rate = pol_rate
            if eff_rate < Decimal("0") or eff_rate > Decimal("100"):
                raise ValueError(f"السطر ({idx}): نسبة الضريبة يجب أن تكون بين 0% و100%.")

        is_rec = True if ln.get("is_vat_recoverable") is None else bool(ln.get("is_vat_recoverable"))
        d_line = quant(decimal_value(d_sh), 4)
        after_disc = quant(decimal_value(ln["line_total_foreign"]) - d_line, 4)

        if l_treat in ("EXEMPT", "ZERO_RATED", "DISABLED") or l_mode == "DISABLED":
            l_tax_f = after_disc
            l_vat_f = Decimal("0.0000")
            l_net_f = after_disc
        elif l_mode == "EXCLUSIVE":
            l_tax_f = after_disc
            l_vat_f = quant((l_tax_f * eff_rate) / Decimal("100"), 4)
            l_net_f = quant(l_tax_f + l_vat_f, 4)
        else:
            # INCLUSIVE
            l_net_f = after_disc
            divisor = Decimal("1") + (eff_rate / Decimal("100"))
            l_tax_f = quant(l_net_f / divisor, 4)
            l_vat_f = quant(l_net_f - l_tax_f, 4)

        l_net_b = quant(l_net_f * rate_fx, 4)
        l_vat_b = quant(l_vat_f * rate_fx, 4)
        l_tax_b = quant(l_net_b - l_vat_b, 4)

        ln.update({
            "vat_treatment": l_treat,
            "vat_rate": float(eff_rate),
            "vat_mode": l_mode,
            "is_vat_recoverable": is_rec,
            "line_discount_foreign": float(d_line),
            "line_taxable_foreign": float(l_tax_f),
            "line_vat_foreign": float(l_vat_f),
            "line_taxable_base": float(l_tax_b),
            "line_vat_base": float(l_vat_b),
            "line_net_base": float(l_net_b),
        })

        tot_taxable_f += l_tax_f
        tot_vat_f += l_vat_f
        tot_net_f += l_net_f
        tot_taxable_b += l_tax_b
        tot_vat_b += l_vat_b
        tot_net_b += l_net_b
        if is_purchase and not is_rec:
            tot_nonrec_vat_b += l_vat_b
        else:
            tot_rec_vat_b += l_vat_b
        seen_treatments.add(l_treat)
        seen_modes.add(l_mode)
        seen_rates.add(float(eff_rate))

    hdr_tr_out = next(iter(seen_treatments)) if len(seen_treatments) == 1 else "MIXED"
    hdr_mode_out = next(iter(seen_modes)) if len(seen_modes) == 1 else "MIXED"
    hdr_rate_out = next(iter(seen_rates)) if len(seen_rates) == 1 else (float(pol_rate) if "STANDARD" in seen_treatments else 0.0)

    return {
        "vat_enabled": any(m != "DISABLED" for m in seen_modes),
        "vat_mode": hdr_mode_out,
        "vat_treatment": hdr_tr_out,
        "vat_rate": hdr_rate_out,
        "taxable_foreign": float(quant(tot_taxable_f, 4)),
        "vat_foreign": float(quant(tot_vat_f, 4)),
        "net_total_foreign": float(quant(tot_net_f, 4)),
        "taxable_base": float(quant(tot_taxable_b, 4)),
        "vat_amount_base": float(quant(tot_vat_b, 4)),
        "recoverable_vat_base": float(quant(tot_rec_vat_b, 4)),
        "non_recoverable_vat_base": float(quant(tot_nonrec_vat_b, 4)),
        "net_total_base": float(quant(tot_net_b, 4)),
    }


class VatReportService:
    """Generates official VAT Return (إقرار ضريبة القيمة المضافة) with live GL reconciliation."""

    def __init__(self, store: DataStore, gl_svc: Any, policies_svc: Any = None) -> None:
        self.store = store
        self.gl = gl_svc
        self.policies = policies_svc
        self.is_demo = isinstance(store, DemoDataStore)

    def _gl_period_balance(self, account_id: int, date_from: str, date_to: str, normal_side: str, branch_id: Optional[int] = None) -> Decimal:
        """Return net period movement for a VAT GL account in [date_from, date_to] for POSTED journals."""
        if not account_id:
            return Decimal("0.0000")
        dr = Decimal("0.0000")
        cr = Decimal("0.0000")
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            posted_jvs = {
                int(j["journal_id"]): j
                for j in s.journal_headers  # type: ignore
                if j.get("status") in ("POSTED", "REVERSED")
                and date_from <= str(j.get("journal_date", ""))[:10] <= date_to
                and (branch_id is None or int(j.get("branch_id") or 0) == int(branch_id))
            }
            for ln in s.journal_lines:  # type: ignore
                if int(ln["journal_id"]) in posted_jvs and int(ln["account_id"]) == int(account_id):
                    dr += decimal_value(ln.get("debit_base", 0))
                    cr += decimal_value(ln.get("credit_base", 0))
        else:
            with self.store.connect() as conn:  # type: ignore
                cur = conn.cursor()
                where = "je.Status IN (N'POSTED', N'REVERSED') AND je.JournalDate >= ? AND je.JournalDate <= ? AND jl.AccountId = ?"
                params: List[Any] = [date_from, date_to, int(account_id)]
                if branch_id is not None:
                    where += " AND je.BranchId = ?"
                    params.append(int(branch_id))
                cur.execute(
                    f"""
                    SELECT ISNULL(SUM(jl.DebitBase), 0), ISNULL(SUM(jl.CreditBase), 0)
                    FROM dbo.JournalLines jl
                    INNER JOIN dbo.JournalHeaders je ON je.JournalId = jl.JournalId
                    WHERE {where};
                    """,
                    tuple(params),
                )
                r = cur.fetchone()
                if r:
                    dr = decimal_value(r[0])
                    cr = decimal_value(r[1])
        return quant((cr - dr) if normal_side == "CREDIT" else (dr - cr), 4)

    def get_vat_return(
        self,
        date_from: str,
        date_to: str,
        branch_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        if not date_from or not date_to:
            raise ValueError("يجب تحديد تاريخ البداية وتاريخ النهاية لإقرار ضريبة القيمة المضافة.")
        if date_to < date_from:
            raise ValueError("تاريخ النهاية لا يمكن أن يسبق تاريخ البداية.")

        sales_rows: List[Dict[str, Any]] = []
        purchase_rows: List[Dict[str, Any]] = []

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            cus_map = {int(c["customer_id"]): c for c in s.customers}  # type: ignore
            sup_map = {int(x["supplier_id"]): x for x in s.suppliers}  # type: ignore
            for inv in s.sales_invoices:  # type: ignore
                if inv.get("status") != "POSTED":
                    continue
                d = str(inv.get("invoice_date", ""))[:10]
                if not (date_from <= d <= date_to):
                    continue
                if branch_id is not None and int(inv.get("branch_id") or 0) != int(branch_id):
                    continue
                c = cus_map.get(int(inv["customer_id"]), {})
                sales_rows.append({
                    "invoice_id": int(inv["invoice_id"]),
                    "invoice_no": inv["invoice_no"],
                    "invoice_date": d,
                    "party_name": c.get("customer_name", ""),
                    "party_tax_no": c.get("tax_no", ""),
                    "vat_mode": inv.get("vat_mode", "DISABLED"),
                    "vat_treatment": inv.get("vat_treatment", "DISABLED"),
                    "vat_rate": float(inv.get("vat_rate", 0.0)),
                    "taxable_base": float(inv.get("taxable_base", inv.get("net_total_base", 0.0))),
                    "vat_amount_base": float(inv.get("vat_amount_base", 0.0)),
                    "net_total_base": float(inv.get("net_total_base", 0.0)),
                })
            for inv in s.purchase_invoices:  # type: ignore
                if inv.get("status") != "POSTED":
                    continue
                d = str(inv.get("invoice_date", ""))[:10]
                if not (date_from <= d <= date_to):
                    continue
                if branch_id is not None and int(inv.get("branch_id") or 0) != int(branch_id):
                    continue
                sup = sup_map.get(int(inv["supplier_id"]), {})
                purchase_rows.append({
                    "invoice_id": int(inv["invoice_id"]),
                    "invoice_no": inv["invoice_no"],
                    "supplier_invoice_no": inv.get("supplier_invoice_no", ""),
                    "invoice_date": d,
                    "party_name": sup.get("supplier_name", ""),
                    "party_tax_no": sup.get("tax_no", ""),
                    "vat_mode": inv.get("vat_mode", "DISABLED"),
                    "vat_treatment": inv.get("vat_treatment", "DISABLED"),
                    "vat_rate": float(inv.get("vat_rate", 0.0)),
                    "taxable_base": float(inv.get("taxable_base", inv.get("net_total_base", 0.0))),
                    "vat_amount_base": float(inv.get("vat_amount_base", 0.0)),
                    "net_total_base": float(inv.get("net_total_base", 0.0)),
                })
        else:
            with self.store.connect() as conn:  # type: ignore
                cur = conn.cursor()
                b_clause = " AND si.BranchId = ?" if branch_id is not None else ""
                p_sales: List[Any] = [date_from, date_to] + ([int(branch_id)] if branch_id is not None else [])
                cur.execute(
                    f"""
                    SELECT si.InvoiceId, si.InvoiceNo, CONVERT(NVARCHAR(10), si.InvoiceDate, 23),
                           c.CustomerName, ISNULL(c.TaxNo, N''),
                           ISNULL(si.VatMode, N'DISABLED'), ISNULL(si.VatTreatment, N'DISABLED'),
                           ISNULL(si.VatRate, 0), ISNULL(si.TaxableBase, si.NetTotalBase),
                           ISNULL(si.VatAmountBase, 0), si.NetTotalBase
                    FROM dbo.SalesInvoices si
                    INNER JOIN dbo.Customers c ON c.CustomerId = si.CustomerId
                    WHERE si.Status = N'POSTED' AND si.InvoiceDate >= ? AND si.InvoiceDate <= ?{b_clause}
                    ORDER BY si.InvoiceDate ASC, si.InvoiceId ASC;
                    """,
                    tuple(p_sales),
                )
                for r in cur.fetchall():
                    sales_rows.append({
                        "invoice_id": int(r[0]), "invoice_no": str(r[1]), "invoice_date": str(r[2]),
                        "party_name": str(r[3]), "party_tax_no": str(r[4] or ""),
                        "vat_mode": str(r[5]), "vat_treatment": str(r[6]),
                        "vat_rate": float(r[7]), "taxable_base": float(r[8]),
                        "vat_amount_base": float(r[9]), "net_total_base": float(r[10]),
                    })

                b_clause_p = " AND pi.BranchId = ?" if branch_id is not None else ""
                p_purch: List[Any] = [date_from, date_to] + ([int(branch_id)] if branch_id is not None else [])
                cur.execute(
                    f"""
                    SELECT pi.InvoiceId, pi.InvoiceNo, ISNULL(pi.SupplierInvoiceNo, N''),
                           CONVERT(NVARCHAR(10), pi.InvoiceDate, 23),
                           s.SupplierName, ISNULL(s.TaxNo, N''),
                           ISNULL(pi.VatMode, N'DISABLED'), ISNULL(pi.VatTreatment, N'DISABLED'),
                           ISNULL(pi.VatRate, 0), ISNULL(pi.TaxableBase, pi.NetTotalBase),
                           ISNULL(pi.VatAmountBase, 0), pi.NetTotalBase
                    FROM dbo.PurchaseInvoices pi
                    INNER JOIN dbo.Suppliers s ON s.SupplierId = pi.SupplierId
                    WHERE pi.Status = N'POSTED' AND pi.InvoiceDate >= ? AND pi.InvoiceDate <= ?{b_clause_p}
                    ORDER BY pi.InvoiceDate ASC, pi.InvoiceId ASC;
                    """,
                    tuple(p_purch),
                )
                for r in cur.fetchall():
                    purchase_rows.append({
                        "invoice_id": int(r[0]), "invoice_no": str(r[1]), "supplier_invoice_no": str(r[2] or ""),
                        "invoice_date": str(r[3]), "party_name": str(r[4]), "party_tax_no": str(r[5] or ""),
                        "vat_mode": str(r[6]), "vat_treatment": str(r[7]),
                        "vat_rate": float(r[8]), "taxable_base": float(r[9]),
                        "vat_amount_base": float(r[10]), "net_total_base": float(r[11]),
                    })

        # Aggregate boxes with exact Decimal precision (line-level aware for MIXED invoices!)
        s_std_base = s_std_vat = s_zero = s_exempt = s_non = Decimal("0.0000")
        s_lines_by_inv: Dict[int, List[Dict[str, Any]]] = {}
        if self.is_demo:
            for ln in getattr(self.store, "sales_invoice_lines", []):
                if ln.get("vat_treatment"):
                    s_lines_by_inv.setdefault(int(ln["invoice_id"]), []).append(ln)
        for r in sales_rows:
            inv_lns = s_lines_by_inv.get(int(r["invoice_id"]))
            if inv_lns and any(x.get("vat_treatment") in ("STANDARD", "ZERO_RATED", "EXEMPT") for x in inv_lns):
                for ln in inv_lns:
                    ltr = ln.get("vat_treatment", "DISABLED")
                    ltb = decimal_value(ln.get("line_taxable_base", 0))
                    lvb = decimal_value(ln.get("line_vat_base", 0))
                    if ltr == "STANDARD":
                        s_std_base += ltb
                        s_std_vat += lvb
                    elif ltr == "ZERO_RATED":
                        s_zero += ltb
                    elif ltr == "EXEMPT":
                        s_exempt += ltb
                    else:
                        s_non += ltb
            else:
                tr = r["vat_treatment"]
                tb = decimal_value(r["taxable_base"])
                vb = decimal_value(r["vat_amount_base"])
                if tr == "STANDARD":
                    s_std_base += tb
                    s_std_vat += vb
                elif tr == "ZERO_RATED":
                    s_zero += tb
                elif tr == "EXEMPT":
                    s_exempt += tb
                else:
                    s_non += tb

        p_std_base = p_std_vat = p_zero = p_exempt = p_non = Decimal("0.0000")
        p_lines_by_inv: Dict[int, List[Dict[str, Any]]] = {}
        if self.is_demo:
            for ln in getattr(self.store, "purchase_invoice_lines", []):
                if ln.get("vat_treatment"):
                    p_lines_by_inv.setdefault(int(ln["invoice_id"]), []).append(ln)
        for r in purchase_rows:
            inv_lns = p_lines_by_inv.get(int(r["invoice_id"]))
            if inv_lns and any(x.get("vat_treatment") in ("STANDARD", "ZERO_RATED", "EXEMPT") for x in inv_lns):
                for ln in inv_lns:
                    ltr = ln.get("vat_treatment", "DISABLED")
                    ltb = decimal_value(ln.get("line_taxable_base", 0))
                    lvb = decimal_value(ln.get("line_vat_base", 0)) if ln.get("is_vat_recoverable", True) else Decimal("0")
                    if ltr == "STANDARD":
                        p_std_base += ltb
                        p_std_vat += lvb
                    elif ltr == "ZERO_RATED":
                        p_zero += ltb
                    elif ltr == "EXEMPT":
                        p_exempt += ltb
                    else:
                        p_non += ltb
            else:
                tr = r["vat_treatment"]
                tb = decimal_value(r["taxable_base"])
                vb = decimal_value(r["vat_amount_base"])
                if tr == "STANDARD":
                    p_std_base += tb
                    p_std_vat += vb
                elif tr == "ZERO_RATED":
                    p_zero += tb
                elif tr == "EXEMPT":
                    p_exempt += tb
                else:
                    p_non += tb

        # v19.0 Phase 3: Deduct POSTED Partial Sales & Purchase Returns from VAT Return
        sr_taxable = sr_vat = pr_taxable = pr_vat = Decimal("0.0000")
        if self.is_demo:
            s_d: DemoDataStore = self.store  # type: ignore
            for sr in getattr(s_d, "sales_returns", []):
                if sr.get("status") != "POSTED":
                    continue
                rd = str(sr.get("return_date", ""))[:10]
                if not (date_from <= rd <= date_to):
                    continue
                if branch_id is not None and int(sr.get("branch_id") or 0) != int(branch_id):
                    continue
                if decimal_value(sr.get("vat_amount_base", 0)) > Decimal("0"):
                    sr_taxable += decimal_value(sr.get("taxable_base", 0))
                    sr_vat += decimal_value(sr.get("vat_amount_base", 0))
            for pr in getattr(s_d, "purchase_returns", []):
                if pr.get("status") != "POSTED":
                    continue
                rd = str(pr.get("return_date", ""))[:10]
                if not (date_from <= rd <= date_to):
                    continue
                if branch_id is not None and int(pr.get("branch_id") or 0) != int(branch_id):
                    continue
                if decimal_value(pr.get("vat_amount_base", 0)) > Decimal("0"):
                    pr_taxable += decimal_value(pr.get("taxable_base", 0))
                    pr_vat += decimal_value(pr.get("vat_amount_base", 0))
        else:
            with self.store.connect() as conn:  # type: ignore
                cur = conn.cursor()
                b_sr = " AND BranchId = ?" if branch_id is not None else ""
                p_sr: List[Any] = [date_from, date_to] + ([int(branch_id)] if branch_id is not None else [])
                cur.execute(
                    f"SELECT ISNULL(SUM(TaxableBase), 0), ISNULL(SUM(VatAmountBase), 0) FROM dbo.SalesReturns WHERE Status = N'POSTED' AND VatAmountBase > 0 AND ReturnDate >= ? AND ReturnDate <= ?{b_sr};",
                    tuple(p_sr),
                )
                r_sr = cur.fetchone()
                if r_sr:
                    sr_taxable, sr_vat = decimal_value(r_sr[0]), decimal_value(r_sr[1])
                cur.execute(
                    f"SELECT ISNULL(SUM(TaxableBase), 0), ISNULL(SUM(VatAmountBase), 0) FROM dbo.PurchaseReturns WHERE Status = N'POSTED' AND VatAmountBase > 0 AND ReturnDate >= ? AND ReturnDate <= ?{b_sr};",
                    tuple(p_sr),
                )
                r_pr = cur.fetchone()
                if r_pr:
                    pr_taxable, pr_vat = decimal_value(r_pr[0]), decimal_value(r_pr[1])

        s_std_base = quant(s_std_base - sr_taxable, 4)
        p_std_base = quant(p_std_base - pr_taxable, 4)
        output_vat = quant(s_std_vat - sr_vat, 4)
        input_vat = quant(p_std_vat - pr_vat, 4)
        net_vat_payable = quant(output_vat - input_vat, 4)

        # Live GL Reconciliation against 210401 (VAT_OUTPUT) & 1107 (VAT_INPUT)
        settings = self.gl.get_settings()
        vat_out_acc = int(settings.get("VAT_OUTPUT") or 0)
        vat_in_acc = int(settings.get("VAT_INPUT") or 0)
        gl_output = self._gl_period_balance(vat_out_acc, date_from, date_to, "CREDIT", branch_id=branch_id)
        gl_input = self._gl_period_balance(vat_in_acc, date_from, date_to, "DEBIT", branch_id=branch_id)
        var_output = quant(output_vat - gl_output, 4)
        var_input = quant(input_vat - gl_input, 4)

        pvals = self.policies.get_effective_policies()["values"] if self.policies else {}

        return {
            "period": {"date_from": date_from, "date_to": date_to, "branch_id": branch_id},
            "organization": {
                "org_display_name": str(pvals.get("org_display_name") or ""),
                "org_tax_no": str(pvals.get("org_tax_no") or ""),
                "mod_vat": bool(pvals.get("mod_vat", False)),
                "vat_mode": str(pvals.get("vat_mode") or "DISABLED"),
                "default_vat_rate": float(decimal_value(pvals.get("default_vat_rate", 0))),
            },
            "sales_summary": {
                "standard_taxable_base": float(quant(s_std_base, 4)),
                "output_vat_base": float(output_vat),
                "sales_returns_vat_base": float(quant(sr_vat, 4)),
                "zero_rated_base": float(quant(s_zero, 4)),
                "exempt_base": float(quant(s_exempt, 4)),
                "non_vat_base": float(quant(s_non, 4)),
                "total_sales_taxable_base": float(quant(s_std_base + s_zero + s_exempt + s_non, 4)),
                "invoices_count": len(sales_rows),
            },
            "purchases_summary": {
                "standard_taxable_base": float(quant(p_std_base, 4)),
                "input_vat_base": float(input_vat),
                "purchase_returns_vat_base": float(quant(pr_vat, 4)),
                "zero_rated_base": float(quant(p_zero, 4)),
                "exempt_base": float(quant(p_exempt, 4)),
                "non_vat_base": float(quant(p_non, 4)),
                "total_purchases_taxable_base": float(quant(p_std_base + p_zero + p_exempt + p_non, 4)),
                "invoices_count": len(purchase_rows),
            },
            "net_position": {
                "output_vat_base": float(output_vat),
                "input_vat_base": float(input_vat),
                "net_vat_payable_base": float(net_vat_payable),
                "position_label_ar": (
                    "صافي ضريبة مستحقة السداد للهيئة"
                    if net_vat_payable > 0
                    else ("رصيد ضريبي قابل للاسترداد / الترحيل" if net_vat_payable < 0 else "متعادل (صفر)")
                ),
            },
            "gl_reconciliation": {
                "vat_output_account_id": vat_out_acc,
                "vat_input_account_id": vat_in_acc,
                "gl_output_vat_base": float(gl_output),
                "gl_input_vat_base": float(gl_input),
                "variance_output_base": float(var_output),
                "variance_input_base": float(var_input),
                "is_reconciled": (var_output == Decimal("0.0000") and var_input == Decimal("0.0000")),
            },
            "sales_invoices": sales_rows,
            "purchase_invoices": purchase_rows,
        }
