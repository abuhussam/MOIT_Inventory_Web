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

from .amounts import allocate_amount, decimal_value, quant, legacy_exact_number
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
            "taxable_foreign": legacy_exact_number(quant(sub_d - disc_d, 4)),
            "vat_foreign": legacy_exact_number(manual_tax_d),
            "net_total_foreign": legacy_exact_number(net_f),
            "taxable_base": legacy_exact_number(net_b),
            "vat_amount_base": 0.0,
            "net_total_base": legacy_exact_number(net_b),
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
            "taxable_foreign": legacy_exact_number(quant(sub_d - disc_d, 4)),
            "vat_foreign": legacy_exact_number(manual_tax_d),
            "net_total_foreign": legacy_exact_number(net_f),
            "taxable_base": legacy_exact_number(net_b),
            "vat_amount_base": 0.0,
            "net_total_base": legacy_exact_number(net_b),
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
        "vat_rate": legacy_exact_number(eff_rate),
        "taxable_foreign": legacy_exact_number(taxable_f),
        "vat_foreign": legacy_exact_number(vat_f),
        "net_total_foreign": legacy_exact_number(net_f),
        "taxable_base": legacy_exact_number(taxable_b),
        "vat_amount_base": legacy_exact_number(vat_b),
        "net_total_base": legacy_exact_number(net_b),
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

    weights = [decimal_value(ln["line_total_foreign"]) for ln in lines]
    disc_shares = allocate_amount(disc_d, weights) if disc_d > Decimal("0") else [0.0] * len(lines)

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
                "is_vat_recoverable": True, "line_discount_foreign": legacy_exact_number(quant(decimal_value(d_sh), 4)),
                "line_taxable_foreign": legacy_exact_number(lf), "line_vat_foreign": 0.0,
                "line_taxable_base": legacy_exact_number(quant(decimal_value(nb), 4)), "line_vat_base": 0.0,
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
            "vat_rate": legacy_exact_number(eff_rate),
            "vat_mode": l_mode,
            "is_vat_recoverable": is_rec,
            "line_discount_foreign": legacy_exact_number(d_line),
            "line_taxable_foreign": legacy_exact_number(l_tax_f),
            "line_vat_foreign": legacy_exact_number(l_vat_f),
            "line_taxable_base": legacy_exact_number(l_tax_b),
            "line_vat_base": legacy_exact_number(l_vat_b),
            "line_net_base": legacy_exact_number(l_net_b),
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
        seen_rates.add(legacy_exact_number(eff_rate))

    hdr_tr_out = next(iter(seen_treatments)) if len(seen_treatments) == 1 else "MIXED"
    hdr_mode_out = next(iter(seen_modes)) if len(seen_modes) == 1 else "MIXED"
    hdr_rate_out = next(iter(seen_rates)) if len(seen_rates) == 1 else (legacy_exact_number(pol_rate) if "STANDARD" in seen_treatments else 0.0)

    return {
        "vat_enabled": any(m != "DISABLED" for m in seen_modes),
        "vat_mode": hdr_mode_out,
        "vat_treatment": hdr_tr_out,
        "vat_rate": hdr_rate_out,
        "taxable_foreign": legacy_exact_number(quant(tot_taxable_f, 4)),
        "vat_foreign": legacy_exact_number(quant(tot_vat_f, 4)),
        "net_total_foreign": legacy_exact_number(quant(tot_net_f, 4)),
        "taxable_base": legacy_exact_number(quant(tot_taxable_b, 4)),
        "vat_amount_base": legacy_exact_number(quant(tot_vat_b, 4)),
        "recoverable_vat_base": legacy_exact_number(quant(tot_rec_vat_b, 4)),
        "non_recoverable_vat_base": legacy_exact_number(quant(tot_nonrec_vat_b, 4)),
        "net_total_base": legacy_exact_number(quant(tot_net_b, 4)),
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
                        "vat_rate": float(r[7]), "taxable_base": r[8],
                        "vat_amount_base": r[9], "net_total_base": r[10],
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
                        "vat_rate": float(r[8]), "taxable_base": r[9],
                        "vat_amount_base": r[10], "net_total_base": r[11],
                    })

        # Report source lines and return classifications using the original recorded snapshot,
        # never the current tax policy. Unverifiable history must not look reconciled.
        issues = []
        buckets = {k: {t: Decimal("0") for t in (*VALID_VAT_TREATMENTS, "UNCLASSIFIED", "VAT", "RETURN_VAT", "NONREC_BASE", "NONREC_VAT")} for k in ("sales", "purchase")}

        def issue(kind, doc_id, reason):
            issues.append({"kind": kind, "document_id": int(doc_id), "reason": reason})

        def recorded(line):
            return (line.get("vat_snapshot_recorded", True) and
                    line.get("vat_treatment") in VALID_VAT_TREATMENTS and
                    line.get("line_taxable_base") is not None and line.get("line_vat_base") is not None)

        def accumulate(kind, tr, base, vat, recoverable=True, sign=1):
            bucket = buckets[kind]
            tr = tr if tr in VALID_VAT_TREATMENTS else "UNCLASSIFIED"
            bucket[tr] += sign * base
            if kind == "purchase" and not recoverable:
                bucket["NONREC_BASE"] += sign * base
                bucket["NONREC_VAT"] += sign * vat
            else:
                bucket["VAT"] += sign * vat
                if sign < 0:
                    bucket["RETURN_VAT"] += vat

        def report_lines(kind, headers):
            if self.is_demo:
                ids = {int(h["invoice_id"]) for h in headers}
                lines = [ln for ln in getattr(self.store, kind + "_invoice_lines", []) if int(ln["invoice_id"]) in ids]
            else:
                prefix = "Sales" if kind == "sales" else "Purchase"
                recoverable = "l.IsVatRecoverable" if kind == "purchase" else "CAST(1 AS bit)"
                with self.store.connect() as conn:
                    cur = conn.cursor()
                    cur.execute(f"""SELECT l.InvoiceId,l.LineId,l.VatSnapshotRecorded,l.VatTreatment,
                        l.LineTaxableBase,l.LineVatBase,{recoverable} FROM dbo.{prefix}InvoiceLines l
                        JOIN dbo.{prefix}Invoices h ON h.InvoiceId=l.InvoiceId
                        WHERE h.Status=N'POSTED' AND h.InvoiceDate>=? AND h.InvoiceDate<=?"""
                        + (" AND h.BranchId=?" if branch_id is not None else ""),
                        (date_from, date_to) + ((int(branch_id),) if branch_id is not None else ()))
                    lines = [dict(zip(("invoice_id", "line_id", "vat_snapshot_recorded", "vat_treatment",
                        "line_taxable_base", "line_vat_base", "is_vat_recoverable"), r)) for r in cur.fetchall()]
            by_invoice = {}
            for ln in lines:
                by_invoice.setdefault(int(ln["invoice_id"]), []).append(ln)
            for h in headers:
                iid = int(h["invoice_id"])
                group = by_invoice.get(iid, [])
                if group and all(recorded(ln) for ln in group):
                    for ln in group:
                        accumulate(kind, ln["vat_treatment"], decimal_value(ln["line_taxable_base"]),
                                   decimal_value(ln["line_vat_base"]), bool(ln.get("is_vat_recoverable", True)))
                else:
                    # Header remains a useful historical total but not evidence of line allocations.
                    tr = h["vat_treatment"]
                    if tr == "MIXED" or (tr == "STANDARD" and kind == "purchase"):
                        issue(kind, iid, "LEGACY_SNAPSHOT_MISSING")
                    accumulate(kind, tr, decimal_value(h["taxable_base"]), decimal_value(h["vat_amount_base"]))

        def report_returns(kind):
            if self.is_demo:
                originals = {int(l["line_id"]): l for l in getattr(self.store, kind + "_invoice_lines", [])}
                invoices = {int(h["invoice_id"]): h for h in getattr(self.store, kind + "_invoices", [])}
                hdrs = {int(h["return_id"]): h for h in getattr(self.store, kind + "_returns", [])
                        if h.get("status") == "POSTED" and date_from <= str(h["return_date"])[:10] <= date_to
                        and (branch_id is None or int(h.get("branch_id") or 0) == int(branch_id))}
                rows = []
                for l in getattr(self.store, kind + "_return_lines", []):
                    rid = int(l["return_id"])
                    if rid in hdrs:
                        orig = originals.get(int(l["original_line_id"]), {})
                        rows.append((rid, l["line_taxable_base"], l["line_vat_base"], l["quantity"], orig,
                                     invoices.get(int(hdrs[rid]["original_invoice_id"]), {}).get("vat_treatment", "UNKNOWN")))
            else:
                prefix = "Sales" if kind == "sales" else "Purchase"
                recoverable = "l.IsVatRecoverable" if kind == "purchase" else "CAST(1 AS bit)"
                with self.store.connect() as conn:
                    cur = conn.cursor()
                    cur.execute(f"""SELECT h.ReturnId,r.LineTaxableBase,r.LineVatBase,r.Quantity,
                        l.VatSnapshotRecorded,l.VatTreatment,l.LineTaxableBase,l.LineVatBase,l.Quantity,{recoverable},i.VatTreatment
                        FROM dbo.{prefix}ReturnLines r JOIN dbo.{prefix}Returns h ON h.ReturnId=r.ReturnId
                        JOIN dbo.{prefix}InvoiceLines l ON l.LineId=r.OriginalLineId AND l.InvoiceId=h.OriginalInvoiceId
                        JOIN dbo.{prefix}Invoices i ON i.InvoiceId=h.OriginalInvoiceId
                        WHERE h.Status=N'POSTED' AND h.ReturnDate>=? AND h.ReturnDate<=?"""
                        + (" AND h.BranchId=?" if branch_id is not None else ""),
                        (date_from, date_to) + ((int(branch_id),) if branch_id is not None else ()))
                    rows = [(r[0],r[1],r[2],r[3],dict(zip(("vat_snapshot_recorded","vat_treatment",
                        "line_taxable_base","line_vat_base","quantity","is_vat_recoverable"),r[4:10])),r[10]) for r in cur.fetchall()]
            for rid, base, vat, qty, orig, header_treatment in rows:
                base, vat = decimal_value(base), decimal_value(vat)
                if recorded(orig):
                    tr = orig["vat_treatment"]
                    rec = bool(orig.get("is_vat_recoverable", True))
                    if kind == "purchase" and not rec:
                        # The return stores nonrecoverable tax in inventory cost, not its tax column.
                        # Full original quantity is exact; partial historical allocation is not proven.
                        if decimal_value(qty) == decimal_value(orig["quantity"]) and base == decimal_value(orig["line_taxable_base"]) + decimal_value(orig["line_vat_base"]):
                            base, vat = decimal_value(orig["line_taxable_base"]), decimal_value(orig["line_vat_base"])
                        else:
                            issue(kind + "_return", rid, "NONRECOVERABLE_PARTIAL_ALLOCATION_UNVERIFIED")
                            tr = "UNCLASSIFIED"
                    accumulate(kind, tr, base, vat, rec, -1)
                else:
                    if header_treatment == "MIXED" or (kind == "purchase" and header_treatment == "STANDARD"):
                        issue(kind + "_return", rid, "LEGACY_RETURN_CLASSIFICATION_UNVERIFIED")
                    accumulate(kind, header_treatment, base, vat, sign=-1)

        report_lines("sales", sales_rows)
        report_lines("purchase", purchase_rows)
        report_returns("sales")
        report_returns("purchase")
        sb, pb = buckets["sales"], buckets["purchase"]
        s_std_base, s_zero, s_exempt, s_non = (sb[t] for t in VALID_VAT_TREATMENTS)
        p_std_base, p_zero, p_exempt, p_non = (pb[t] for t in VALID_VAT_TREATMENTS)
        output_vat, input_vat = quant(sb["VAT"], 4), quant(pb["VAT"], 4)
        sr_vat, pr_vat = sb["RETURN_VAT"], pb["RETURN_VAT"]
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
                "unclassified_base": float(quant(sb["UNCLASSIFIED"], 4)),
                "total_sales_taxable_base": float(quant(s_std_base + s_zero + s_exempt + s_non + sb["UNCLASSIFIED"], 4)),
                "invoices_count": len(sales_rows),
            },
            "purchases_summary": {
                "standard_taxable_base": float(quant(p_std_base, 4)),
                "input_vat_base": float(input_vat),
                "purchase_returns_vat_base": float(quant(pr_vat, 4)),
                "zero_rated_base": float(quant(p_zero, 4)),
                "exempt_base": float(quant(p_exempt, 4)),
                "non_vat_base": float(quant(p_non, 4)),
                "unclassified_base": float(quant(pb["UNCLASSIFIED"], 4)),
                "nonrecoverable_taxable_base": float(quant(pb["NONREC_BASE"], 4)),
                "nonrecoverable_vat_base": float(quant(pb["NONREC_VAT"], 4)),
                "total_purchases_taxable_base": float(quant(p_std_base + p_zero + p_exempt + p_non + pb["UNCLASSIFIED"], 4)),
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
                "is_reconciled": (not issues and var_output == Decimal("0.0000") and var_input == Decimal("0.0000")),
            },
            "data_quality": {"complete": not issues, "issues": issues},
            "sales_invoices": sales_rows,
            "purchase_invoices": purchase_rows,
        }
