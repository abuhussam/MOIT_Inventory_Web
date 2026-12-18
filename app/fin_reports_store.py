"""ERP Phase 6 — Financial Statements & AR/AP Aging Engine (v13.5).

Produces audited IFRS-aligned financial statements directly from POSTED/REVERSED JournalLines:
  1. Trial Balance (Opening Dr/Cr, Period Dr/Cr, Closing Dr/Cr + strict balance verification)
  2. Income Statement / P&L (Revenue, COGS, Gross Profit, Operating Expenses, Net Income)
  3. Balance Sheet (Assets, Liabilities, Equity + Unclosed Current Net Income -> Assets == Liabilities + Equity)
  4. AR & AP Aging (5 standard buckets: Current, 1-30, 31-60, 61-90, 90+ days)
  5. RTL Excel Export for all 4 financial reports with formula-injection sanitization
"""
from __future__ import annotations
from functools import lru_cache
from .amounts import decimal_value, quant, legacy_exact_number
from decimal import Decimal


def _numeric_report(value):
    """Keep numeric response compatibility, reject lossy totals at serialization."""
    if isinstance(value, Decimal):
        return legacy_exact_number(value)
    if isinstance(value, dict):
        return {k:_numeric_report(v) for k,v in value.items()}
    if isinstance(value, list):
        return [_numeric_report(v) for v in value]
    return value

import datetime as dt
import io
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .accounting_store import AccountingCoreService, ROOT_TYPE_AR
from .posting_transaction import finish_sql_cursor
from .db import DataStore, DemoDataStore, SqlServerDataStore
from .gl_store import GeneralLedgerService, _safe_excel_val
from .purchasing_store import PurchasingService
from .sales_store import SalesService
from .validators import validate_date_range, validate_iso_date


class FinancialReportsService:
    """Enterprise Financial Statements & AR/AP Aging Service."""

    def __init__(
        self,
        store: DataStore,
        acct_svc: AccountingCoreService,
        gl_svc: GeneralLedgerService,
        purchasing_svc: PurchasingService,
        sales_svc: SalesService,
    ):
        self.store = store
        self.acct = acct_svc
        self.gl = gl_svc
        self.purchasing = purchasing_svc
        self.sales = sales_svc
        self.is_demo = isinstance(store, DemoDataStore)

    def _fetch_posted_lines(
        self, branch_id: Optional[int] = None, cost_center_id: Optional[int] = None,
        date_from: Optional[str] = None, date_to: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        if self.is_demo:
            hmap = {
                int(h["journal_id"]): h
                for h in self.store.journal_headers  # type: ignore
                if h["status"] in ("POSTED", "REVERSED")
            }
            out = []
            for ln in self.store.journal_lines:  # type: ignore
                h = hmap.get(int(ln["journal_id"]))
                if not h:
                    continue
                if (date_from is not None and h['journal_date'] < date_from) or (date_to is not None and h['journal_date'] > date_to):
                    continue
                if branch_id and int(h["branch_id"]) != int(branch_id):
                    continue
                if cost_center_id and ln.get("cost_center_id") != int(cost_center_id):
                    continue
                out.append({
                    "journal_date": h["journal_date"],
                    "account_id": int(ln["account_id"]),
                    "debit_base": decimal_value(ln["debit_base"]),
                    "credit_base": decimal_value(ln["credit_base"]),
                })
            return out

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT CONVERT(NVARCHAR(10), H.JournalDate, 23), L.AccountId, SUM(L.DebitBase), SUM(L.CreditBase)
                FROM dbo.JournalLines L
                INNER JOIN dbo.JournalHeaders H ON H.JournalId = L.JournalId
                WHERE H.Status IN (N'POSTED', N'REVERSED')
                  AND (? IS NULL OR H.BranchId = ?)
                  AND (? IS NULL OR L.CostCenterId = ?)
                  AND (? IS NULL OR H.JournalDate >= ?)
                  AND (? IS NULL OR H.JournalDate <= ?)
                GROUP BY H.JournalDate,L.AccountId;
                """,
                (branch_id, branch_id, cost_center_id, cost_center_id,date_from,date_from,date_to,date_to),
            )
            return [
                {"journal_date": str(r[0]), "account_id": int(r[1]), "debit_base": decimal_value(r[2]), "credit_base": decimal_value(r[3])}
                for r in cur.fetchall()
            ]

    # ---------------- 1. TRIAL BALANCE (ميزان المراجعة) ----------------
    def _trial_data(self, df, dt_to, branch_id, cost_center_id):
        if not isinstance(self.store, SqlServerDataStore):
            return self._trial_lines(df, dt_to, branch_id, cost_center_id)

        # Preserve the chart (including inactive posting accounts), even when
        # the branch, cost centre or date filter leaves no matching movements.
        # Return four exact sums per account in one read, without hierarchy paths.
        query = """
            WITH Totals AS (
                SELECT L.AccountId,
                    SUM(CASE WHEN H.JournalDate < ? THEN L.DebitBase ELSE 0 END) AS OD,
                    SUM(CASE WHEN H.JournalDate < ? THEN L.CreditBase ELSE 0 END) AS OC,
                    SUM(CASE WHEN H.JournalDate >= ? THEN L.DebitBase ELSE 0 END) AS PD,
                    SUM(CASE WHEN H.JournalDate >= ? THEN L.CreditBase ELSE 0 END) AS PC
                FROM dbo.JournalLines L
                INNER JOIN dbo.JournalHeaders H ON H.JournalId=L.JournalId
                WHERE H.Status IN (N'POSTED',N'REVERSED') AND H.JournalDate<=?
                    AND (? IS NULL OR H.BranchId=?)
                    AND (? IS NULL OR L.CostCenterId=?)
                GROUP BY L.AccountId
            )
            SELECT C.AccountId, C.AccountCode, C.AccountName, C.RootType,
                   ISNULL(T.OD,0), ISNULL(T.OC,0), ISNULL(T.PD,0), ISNULL(T.PC,0)
            FROM dbo.ChartOfAccounts C
            LEFT JOIN Totals T ON T.AccountId=C.AccountId
            WHERE C.IsPosting=1;
        """
        with self.store._connect() as conn:
            cur = conn.cursor()
            try:
                cur.execute(query, (df, df, df, df, dt_to, branch_id, branch_id, cost_center_id, cost_center_id))
                records = cur.fetchall()
            finally:
                finish_sql_cursor(cur)
        accts, agg = [], {}
        for key, code, name, root, od, oc, pd, pc in records:
            accts.append(dict(account_id=int(key), account_code=str(code), account_name=str(name),
                              root_type=str(root), root_type_ar=ROOT_TYPE_AR.get(root, root)))
            agg[int(key)] = dict(op_dr=decimal_value(od), op_cr=decimal_value(oc),
                                 per_dr=decimal_value(pd), per_cr=decimal_value(pc))
        return accts, agg

    def _trial_lines(self, df, dt_to, branch_id, cost_center_id):
        accts = [a for a in self.acct.list_accounts(include_inactive=True) if a["is_posting"]]
        lines = self._fetch_posted_lines(branch_id, cost_center_id,None,dt_to)

        agg: Dict[int, Dict[str, Decimal]] = {
            int(a["account_id"]): {"op_dr": Decimal(0), "op_cr": Decimal(0), "per_dr": Decimal(0), "per_cr": Decimal(0)}
            for a in accts
        }
        for ln in lines:
            aid = ln["account_id"]
            if aid not in agg:
                continue
            jd = ln["journal_date"]
            if jd < df:
                agg[aid]["op_dr"] = (agg[aid]["op_dr"] + ln["debit_base"])
                agg[aid]["op_cr"] = (agg[aid]["op_cr"] + ln["credit_base"])
            elif jd <= dt_to:
                agg[aid]["per_dr"] = (agg[aid]["per_dr"] + ln["debit_base"])
                agg[aid]["per_cr"] = (agg[aid]["per_cr"] + ln["credit_base"])

        return accts, agg

    def get_trial_balance(
        self,
        date_from: str,
        date_to: str,
        branch_id: Optional[int] = None,
        cost_center_id: Optional[int] = None,
        hide_zero: bool = True,
    ) -> Dict[str, Any]:
        df = validate_iso_date(date_from, "من تاريخ")
        dt_to = validate_iso_date(date_to, "إلى تاريخ")
        validate_date_range(df, dt_to)

        accts, agg = self._trial_data(df, dt_to, branch_id, cost_center_id)
        rows = []
        tot_op_dr = tot_op_cr = tot_per_dr = tot_per_cr = tot_cl_dr = tot_cl_cr = Decimal(0)

        for a in sorted(accts, key=lambda x: x["account_code"]):
            st = agg[int(a["account_id"])]
            op_net = (st["op_dr"] - st["op_cr"])
            op_dr = op_net if op_net > 0 else Decimal(0)
            op_cr = abs(op_net) if op_net < 0 else Decimal(0)
            per_dr = st["per_dr"]
            per_cr = st["per_cr"]
            cl_net = ((op_dr + per_dr) - (op_cr + per_cr))
            cl_dr = cl_net if cl_net > 0 else Decimal(0)
            cl_cr = abs(cl_net) if cl_net < 0 else Decimal(0)

            if hide_zero and op_dr == 0 and op_cr == 0 and per_dr == 0 and per_cr == 0:
                continue

            tot_op_dr = (tot_op_dr + op_dr)
            tot_op_cr = (tot_op_cr + op_cr)
            tot_per_dr = (tot_per_dr + per_dr)
            tot_per_cr = (tot_per_cr + per_cr)
            tot_cl_dr = (tot_cl_dr + cl_dr)
            tot_cl_cr = (tot_cl_cr + cl_cr)

            rows.append({
                "account_id": a["account_id"],
                "account_code": a["account_code"],
                "account_name": a["account_name"],
                "root_type": a["root_type"],
                "root_type_ar": a["root_type_ar"],
                "opening_debit": op_dr,
                "opening_credit": op_cr,
                "period_debit": per_dr,
                "period_credit": per_cr,
                "closing_debit": cl_dr,
                "closing_credit": cl_cr,
            })

        return _numeric_report({
            "date_from": df,
            "date_to": dt_to,
            "rows": rows,
            "totals": {
                "opening_debit": tot_op_dr,
                "opening_credit": tot_op_cr,
                "period_debit": tot_per_dr,
                "period_credit": tot_per_cr,
                "closing_debit": tot_cl_dr,
                "closing_credit": tot_cl_cr,
            },
            "is_balanced": quant(tot_cl_dr) == quant(tot_cl_cr) and quant(tot_per_dr) == quant(tot_per_cr),
        })

    # ---------------- 2. INCOME STATEMENT (قائمة الدخل / الأرباح والخسائر) ----------------
    def get_income_statement(
        self,
        date_from: str,
        date_to: str,
        branch_id: Optional[int] = None,
        cost_center_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        df = validate_iso_date(date_from, "من تاريخ")
        dt_to = validate_iso_date(date_to, "إلى تاريخ")
        validate_date_range(df, dt_to)

        accts = {int(a["account_id"]): a for a in self.acct.list_accounts(include_inactive=True) if a["is_posting"]}
        lines = self._fetch_posted_lines(branch_id, cost_center_id,df,dt_to)
        settings = self.gl.get_settings()
        cogs_id = int(settings.get("COGS") or 0)

        bal: Dict[int, Decimal] = {}
        for ln in lines:
            if not (df <= ln["journal_date"] <= dt_to):
                continue
            aid = ln["account_id"]
            acc = accts.get(aid)
            if not acc or acc["root_type"] not in ("REVENUE", "EXPENSE"):
                continue
            delta = (ln["credit_base"] - ln["debit_base"]) if acc["root_type"] == "REVENUE" else (ln["debit_base"] - ln["credit_base"])
            bal[aid] = (bal.get(aid, Decimal(0)) + delta)

        revenues = []
        cogs_rows = []
        expenses = []
        for aid, amt in sorted(bal.items(), key=lambda kv: accts[kv[0]]["account_code"]):
            if abs(amt) < Decimal("0.0001"):
                continue
            acc = accts[aid]
            item = {"account_id": aid, "account_code": acc["account_code"], "account_name": acc["account_name"], "amount_base": amt}
            if acc["root_type"] == "REVENUE":
                revenues.append(item)
            elif aid == cogs_id or acc["account_code"] == "5101":
                cogs_rows.append(item)
            else:
                expenses.append(item)

        total_rev = (sum((x["amount_base"] for x in revenues), Decimal(0)))
        total_cogs = (sum((x["amount_base"] for x in cogs_rows), Decimal(0)))
        gross_profit = (total_rev - total_cogs)
        total_opex = (sum((x["amount_base"] for x in expenses), Decimal(0)))
        net_income = (gross_profit - total_opex)

        return _numeric_report({
            "date_from": df,
            "date_to": dt_to,
            "revenues": revenues,
            "cogs": cogs_rows,
            "expenses": expenses,
            "total_revenue": total_rev,
            "total_cogs": total_cogs,
            "gross_profit": gross_profit,
            "total_operating_expenses": total_opex,
            "net_income": net_income,
        })

    # ---------------- 3. BALANCE SHEET (الميزانية العمومية) ----------------
    def get_balance_sheet(self, as_of_date: str, branch_id: Optional[int] = None) -> Dict[str, Any]:
        as_of = validate_iso_date(as_of_date, "حتى تاريخ")
        accts = {int(a["account_id"]): a for a in self.acct.list_accounts(include_inactive=True) if a["is_posting"]}
        lines = self._fetch_posted_lines(branch_id, None,None,as_of)

        bal: Dict[int, Decimal] = {}
        unclosed_net_income = Decimal(0)
        for ln in lines:
            if ln["journal_date"] > as_of:
                continue
            aid = ln["account_id"]
            acc = accts.get(aid)
            if not acc:
                continue
            rt = acc["root_type"]
            if rt == "ASSET":
                bal[aid] = (bal.get(aid, Decimal(0)) + ln["debit_base"] - ln["credit_base"])
            elif rt in ("LIABILITY", "EQUITY"):
                bal[aid] = (bal.get(aid, Decimal(0)) + ln["credit_base"] - ln["debit_base"])
            elif rt == "REVENUE":
                unclosed_net_income = (unclosed_net_income + ln["credit_base"] - ln["debit_base"])
            elif rt == "EXPENSE":
                unclosed_net_income = (unclosed_net_income - (ln["debit_base"] - ln["credit_base"]))

        assets = []
        liabilities = []
        equity = []
        for aid, amt in sorted(bal.items(), key=lambda kv: accts[kv[0]]["account_code"]):
            if abs(amt) < Decimal("0.0001"):
                continue
            acc = accts[aid]
            item = {"account_id": aid, "account_code": acc["account_code"], "account_name": acc["account_name"], "amount_base": amt}
            if acc["root_type"] == "ASSET":
                assets.append(item)
            elif acc["root_type"] == "LIABILITY":
                liabilities.append(item)
            elif acc["root_type"] == "EQUITY":
                equity.append(item)

        if abs(unclosed_net_income) >= Decimal("0.0001"):
            equity.append({
                "account_id": 0,
                "account_code": "PNL-CUR",
                "account_name": "صافي ربح / (خسارة) الفترة الجاري غير المقفل",
                "amount_base": unclosed_net_income,
            })

        tot_assets = (sum((x["amount_base"] for x in assets), Decimal(0)))
        tot_liab = (sum((x["amount_base"] for x in liabilities), Decimal(0)))
        tot_eq = (sum((x["amount_base"] for x in equity), Decimal(0)))
        tot_liab_eq = (tot_liab + tot_eq)

        return _numeric_report({
            "as_of_date": as_of,
            "assets": assets,
            "liabilities": liabilities,
            "equity": equity,
            "total_assets": tot_assets,
            "total_liabilities": tot_liab,
            "total_equity": tot_eq,
            "unclosed_net_income": unclosed_net_income,
            "total_liabilities_and_equity": tot_liab_eq,
            "is_balanced": quant(tot_assets) == quant(tot_liab_eq),
        })

    # ---------------- 4. AR / AP AGING REPORT (أعمار ذمم العملاء والموردين) ----------------
    def _aging_invoices(self, sales, cutoff):
        kind = "SALES" if sales else "PURCHASE"
        party = "customer" if sales else "supplier"
        if self.is_demo:
            store = self.store
            parties = {p[party+"_id"]: p for p in (store.customers if sales else store.suppliers)}
            journals = {j["journal_id"]: j["journal_date"] for j in store.journal_headers}
            vouchers = {v["voucher_id"]: v for v in store.treasury_vouchers}
            paid_at, paid_now = {}, {}
            for a in store.invoice_settlement_allocations:
                if a["invoice_type"] != kind:
                    continue
                v = vouchers[a["voucher_id"]]
                iid, value = a["invoice_id"], decimal_value(a["allocated_base_at_invoice"])
                if not a["is_reversed"]:
                    paid_now[iid] = paid_now.get(iid, 0) + value
                reverse = journals.get(v.get("reversal_journal_id"))
                if v["voucher_date"] <= cutoff and (not a["is_reversed"] or (reverse and reverse > cutoff)):
                    paid_at[iid] = paid_at.get(iid, 0) + value
            # v19.0.1 Fix 2: Include CREDIT_NOTE (sales) / DEBIT_NOTE (purchases) returns as of cutoff date
            note_type = "CREDIT_NOTE" if sales else "DEBIT_NOTE"
            ret_list = getattr(store, "sales_returns", []) if sales else getattr(store, "purchase_returns", [])
            ret_at = {}
            for r in ret_list:
                if r.get("refund_type") != note_type:
                    continue
                if str(r.get("return_date", ""))[:10] > cutoff:
                    continue
                rev_d = r.get("reversal_date") or journals.get(r.get("reversal_journal_id"))
                if r.get("status") == "POSTED" or (rev_d and str(rev_d)[:10] > cutoff):
                    oiid = int(r["original_invoice_id"])
                    ret_at[oiid] = ret_at.get(oiid, 0) + decimal_value(r.get("net_total_base", 0))
            for inv in (store.sales_invoices if sales else store.purchase_invoices):
                if inv["payment_type"] not in (("CREDIT","MIXED") if sales else ("CREDIT",)) or inv["invoice_date"] > cutoff:
                    continue
                reverse = journals.get(inv.get("reversal_journal_id"))
                if inv["status"] != "POSTED" and (not reverse or reverse <= cutoff):
                    continue
                iid = inv["invoice_id"]
                p = parties[inv[party+"_id"]]
                initial=decimal_value(inv.get("initial_paid_base") or 0) if sales else decimal_value(0)
                yield {**inv, "net_total_base":decimal_value(inv["net_total_base"])-initial,
                       "paid_amount_base":decimal_value(inv["paid_amount_base"])-initial,
                       **{party+"_code": p[party+"_code"], party+"_name":p[party+"_name"]},
                       "known_paid": paid_at.get(iid, 0) + ret_at.get(iid, 0), "allocated_now": paid_now.get(iid, 0)}
            return
        table, parties, prefix = ("SalesInvoices","Customers","Customer") if sales else ("PurchaseInvoices","Suppliers","Supplier")
        ret_table, note_type = ("SalesReturns", "CREDIT_NOTE") if sales else ("PurchaseReturns", "DEBIT_NOTE")
        initial = "COALESCE(I.InitialPaidBase,0)" if sales else "0"
        types = "N'CREDIT',N'MIXED'" if sales else "N'CREDIT'"
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute(f"""
                SELECT I.{prefix}Id,P.{prefix}Code,P.{prefix}Name,I.DueDate,I.InvoiceDate,
                       I.NetTotalBase-{initial},I.PaidAmountBase-{initial},ISNULL(A.PaidAt,0),ISNULL(A.PaidNow,0),ISNULL(RT.RetAt,0)
                FROM dbo.{table} I JOIN dbo.{parties} P ON P.{prefix}Id=I.{prefix}Id
                LEFT JOIN dbo.JournalHeaders R ON R.JournalId=I.ReversalJournalId
                LEFT JOIN (
                    SELECT S.InvoiceId,
                      SUM(CASE WHEN V.VoucherDate<=? AND (S.IsReversed=0 OR JR.JournalDate>?)
                          THEN S.AllocatedBaseAtInvoice ELSE 0 END) PaidAt,
                      SUM(CASE WHEN S.IsReversed=0 THEN S.AllocatedBaseAtInvoice ELSE 0 END) PaidNow
                    FROM dbo.InvoiceSettlementAllocations S JOIN dbo.TreasuryVouchers V ON V.VoucherId=S.VoucherId
                    LEFT JOIN dbo.JournalHeaders JR ON JR.JournalId=V.ReversalJournalId
                    WHERE S.InvoiceType=? GROUP BY S.InvoiceId
                ) A ON I.InvoiceId=A.InvoiceId
                LEFT JOIN (
                    SELECT RT0.OriginalInvoiceId,
                      SUM(CASE WHEN RT0.ReturnDate<=? AND (RT0.Status=N'POSTED' OR RT0.ReversalDate>?)
                          THEN RT0.NetTotalBase ELSE 0 END) RetAt
                    FROM dbo.{ret_table} RT0
                    WHERE RT0.RefundType=? GROUP BY RT0.OriginalInvoiceId
                ) RT ON I.InvoiceId=RT.OriginalInvoiceId
                WHERE I.InvoiceDate<=? AND I.PaymentType IN ({types}) AND (I.Status=N'POSTED' OR R.JournalDate>?)
            """, (cutoff,cutoff,kind,cutoff,cutoff,note_type,cutoff,cutoff))
            for row in cur:
                # Adding two SQL SUM(DECIMAL(18,4)) results would reduce scale
                # from 4 to 3. Keep both aggregates separate until exact Python addition.
                data = dict(zip((party+"_id",party+"_code",party+"_name","due_date","invoice_date",
                                 "net_total_base","paid_amount_base","known_paid","allocated_now","returns_at"),row))
                data["known_paid"] = decimal_value(data["known_paid"]) + decimal_value(data.pop("returns_at"))
                yield data

    def get_aging_report(self, party_type: str = "CUSTOMERS", as_of_date: str = "") -> Dict[str, Any]:
        pt = (party_type or "CUSTOMERS").strip().upper()
        if pt not in ("CUSTOMERS", "SUPPLIERS"):
            raise ValueError("نوع تقرير أعمار الديون يجب أن يكون CUSTOMERS أو SUPPLIERS.")
        as_of_str = validate_iso_date(as_of_date, "حتى تاريخ") if as_of_date else dt.date.today().isoformat()
        as_of_dt = dt.date.fromisoformat(as_of_str)

        party = "customer" if pt == "CUSTOMERS" else "supplier"
        id_key, code_key, name_key = party+"_id", party+"_code", party+"_name"
        parties: Dict[int, Dict[str, Any]] = {}
        historical = as_of_dt < dt.date.today()
        @lru_cache(maxsize=512)
        def outstanding(net, paid, allocated, known):
            residual = decimal_value(paid) - decimal_value(allocated)
            if residual and historical:
                raise ValueError("تعذر تحديد تاريخ سداد دفعة قديمة. يلزم استكمال سجل التسويات قبل إصدار التقرير التاريخي.")
            return quant(decimal_value(net) - decimal_value(known) - residual)

        for inv in self._aging_invoices(pt == "CUSTOMERS", as_of_str):
            rem = outstanding(inv["net_total_base"], inv["paid_amount_base"], inv["allocated_now"], inv["known_paid"])
            if rem <= 0:
                continue
            pid = int(inv[id_key])
            if pid not in parties:
                parties[pid] = {
                    "party_id": pid,
                    "party_code": inv.get(code_key, ""),
                    "party_name": inv.get(name_key, ""),
                    "current": 0, "d1_30": 0, "d31_60": 0, "d61_90": 0, "d90_plus": 0, "total": 0,
                }
            due_str = inv.get("due_date") or inv.get("invoice_date") or as_of_str
            days_over = (as_of_dt - dt.date.fromisoformat(str(due_str))).days
            if days_over <= 0:
                bucket = "current"
            elif days_over <= 30:
                bucket = "d1_30"
            elif days_over <= 60:
                bucket = "d31_60"
            elif days_over <= 90:
                bucket = "d61_90"
            else:
                bucket = "d90_plus"
            parties[pid][bucket] += rem
            parties[pid]["total"] += rem

        rows = sorted(parties.values(), key=lambda x: x["total"], reverse=True)
        totals = {
            k: legacy_exact_number(sum((decimal_value(r[k]) for r in rows), Decimal(0)))
            for k in ("current", "d1_30", "d31_60", "d61_90", "d90_plus", "total")
        }
        for row in rows:
            for key in totals:
                row[key] = legacy_exact_number(row[key])
        return {"party_type": pt, "as_of_date": as_of_str, "rows": rows, "totals": totals}

    # ---------------- 5. RTL EXCEL EXPORT ----------------
    def export_excel(self, report_type: str, data: Dict[str, Any]) -> bytes:
        wb = Workbook()
        try:
            ws = wb.active
            ws.views.sheetView[0].rightToLeft = True
            hdr_fill = PatternFill(start_color="0F3D33", end_color="0F3D33", fill_type="solid")
            hdr_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            thin = Side(border_style="thin", color="CBD5E1")
            border = Border(left=thin, right=thin, top=thin, bottom=thin)

            rt = report_type.lower()
            if rt == "trial_balance":
                ws.title = "ميزان المراجعة"
                title = f"ميزان المراجعة ({data['date_from']} إلى {data['date_to']})"
                headers = ["كود الحساب", "اسم الحساب", "افتتاحي مدين", "افتتاحي دائن", "حركة مدين", "حركة دائن", "ختامي مدين", "ختامي دائن"]
                rows = [
                    [r["account_code"], r["account_name"], r["opening_debit"], r["opening_credit"], r["period_debit"], r["period_credit"], r["closing_debit"], r["closing_credit"]]
                    for r in data["rows"]
                ]
                t = data["totals"]
                rows.append(["", "الإجمالي", t["opening_debit"], t["opening_credit"], t["period_debit"], t["period_credit"], t["closing_debit"], t["closing_credit"]])
            elif rt == "income_statement":
                ws.title = "قائمة الدخل"
                title = f"قائمة الدخل ({data['date_from']} إلى {data['date_to']})"
                headers = ["القسم", "الكود", "الحساب", "المبلغ (أساسي)"]
                rows = []
                for x in data["revenues"]:
                    rows.append(["الإيرادات", x["account_code"], x["account_name"], x["amount_base"]])
                rows.append(["الإجمالي", "", "إجمالي الإيرادات", data["total_revenue"]])
                for x in data["cogs"]:
                    rows.append(["تكلفة المبيعات", x["account_code"], x["account_name"], x["amount_base"]])
                rows.append(["مجمل الربح", "", "مجمل الربح (Gross Profit)", data["gross_profit"]])
                for x in data["expenses"]:
                    rows.append(["المصروفات التشغيلية", x["account_code"], x["account_name"], x["amount_base"]])
                rows.append(["صافي الربح", "", "صافي الربح / (الخسارة)", data["net_income"]])
            elif rt == "balance_sheet":
                ws.title = "الميزانية العمومية"
                title = f"الميزانية العمومية كما في {data['as_of_date']}"
                headers = ["القسم", "الكود", "الحساب", "الرصيد (أساسي)"]
                rows = []
                for x in data["assets"]:
                    rows.append(["الأصول", x["account_code"], x["account_name"], x["amount_base"]])
                rows.append(["الإجمالي", "", "إجمالي الأصول", data["total_assets"]])
                for x in data["liabilities"]:
                    rows.append(["الخصوم", x["account_code"], x["account_name"], x["amount_base"]])
                rows.append(["الإجمالي", "", "إجمالي الخصوم", data["total_liabilities"]])
                for x in data["equity"]:
                    rows.append(["حقوق الملكية", x["account_code"], x["account_name"], x["amount_base"]])
                rows.append(["الإجمالي", "", "إجمالي الخصوم وحقوق الملكية", data["total_liabilities_and_equity"]])
            else:
                ws.title = "أعمار الديون"
                title = f"تقرير أعمار الذمم ({data['party_type']}) كما في {data['as_of_date']}"
                headers = ["الكود", "الاسم", "جاري", "1-30 يوم", "31-60 يوم", "61-90 يوم", "+90 يوم", "الإجمالي"]
                rows = [
                    [r["party_code"], r["party_name"], r["current"], r["d1_30"], r["d31_60"], r["d61_90"], r["d90_plus"], r["total"]]
                    for r in data["rows"]
                ]
                t = data["totals"]
                rows.append(["", "الإجمالي", t["current"], t["d1_30"], t["d31_60"], t["d61_90"], t["d90_plus"], t["total"]])

            ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
            ws["A1"] = _safe_excel_val(title)
            ws["A1"].font = Font(name="Calibri", size=13, bold=True, color="0F3D33")
            ws["A1"].alignment = Alignment(horizontal="center")

            for i, h in enumerate(headers, start=1):
                c = ws.cell(row=2, column=i, value=h)
                c.fill = hdr_fill
                c.font = hdr_font
                c.alignment = Alignment(horizontal="center", vertical="center")
                c.border = border
                ws.column_dimensions[get_column_letter(i)].width = 24 if i in (2, 3) else 16

            for r_idx, r in enumerate(rows, start=3):
                for c_idx, val in enumerate(r, start=1):
                    cell = ws.cell(row=r_idx, column=c_idx, value=_safe_excel_val(val))
                    cell.border = border
                    cell.alignment = Alignment(horizontal="center", vertical="center")

            buf = io.BytesIO()
            wb.save(buf)
            return buf.getvalue()
        finally:
            wb.close()
