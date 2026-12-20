"""ERP Phase 2 — General Ledger & Double-Entry Journal Service (v13.1).

Enforces strict accounting invariants in both SQL Server & Demo Mode:
  - Double-entry balance: SUM(DebitBase) == SUM(CreditBase) within 0.0001
  - Open fiscal period & open fiscal year enforcement
  - Active leaf/posting account enforcement (IsPosting=1, IsActive=1)
  - Optional mandatory Cost Center enforcement (RequireCostCenter=1)
  - Immutability after POSTED (corrections strictly via Reversal Entries)
  - Account Ledger with exact Opening Balance, Running Balance, Closing Balance & RTL Excel export
"""
from __future__ import annotations
from .posting_transaction import active, financial_operation, finish_sql_cursor
from .amounts import quant, product, stock_quantity, decimal_value, legacy_exact_number, add_amount, subtract_amount

import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
import io
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .accounting_store import AccountingCoreService
from .db import DataStore, DemoDataStore, SqlServerDataStore
from .validators import validate_document_references, nvarchar, validate_date_range, validate_finite_number, validate_iso_date

_EXCEL_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_excel_val(val: Any) -> Any:
    if isinstance(val, str) and val and val[0] in _EXCEL_FORMULA_PREFIXES:
        return "'" + val
    return val


DEFAULT_SETTING_CODES = {
    "CASH_PARENT": "1101",
    "BANK_PARENT": "1102",
    "PDC_RECEIVABLE": "1103",
    "CUSTOMERS_CONTROL": "1104",
    "INVENTORY_ASSET": "1105",
    "EMPLOYEE_ADVANCES": "1106",
    "SUPPLIERS_CONTROL": "2101",
    "PDC_PAYABLE": "2102",
    "RETAINED_EARNINGS": "3103",
    "CURRENT_PNL": "3104",
    "SALES_REVENUE": "4101",
    "SALES_RETURNS": "4102",
    "SALES_DISCOUNT": "4103",
    "FX_GAIN": "4202",
    "COGS": "5101",
    "INVENTORY_VARIANCE": "5102",
    "FX_LOSS": "5204",
    "VAT_INPUT": "1107",
    "VAT_OUTPUT": "210401",
    "FIXED_ASSETS_COST": "1201",
    "ACCUMULATED_DEPRECIATION": "1202",
    "DEPRECIATION_EXPENSE": "5205",
    "ASSET_DISPOSAL_LOSS": "5206",
    "ASSET_DISPOSAL_GAIN": "4201",
}

STATUS_AR = {
    "DRAFT": "مسودة",
    "POSTED": "مرحّل",
    "REVERSED": "معكوس",
}



def _d4(val: Any) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

def _d6(val: Any) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


class GeneralLedgerService:
    """Double-Entry General Ledger Service for SQL Server & Demo Mode."""

    def __init__(self, store: DataStore, acct_svc: AccountingCoreService):
        self.store = store
        self.acct = acct_svc
        self.is_demo = isinstance(store, DemoDataStore)
        if self.is_demo:
            self._init_demo_gl()

    def _init_demo_gl(self) -> None:
        s: DemoDataStore = self.store  # type: ignore
        if hasattr(s, "_gl_ready"):
            return
        s._gl_ready = True  # type: ignore
        s.journal_headers = []  # type: ignore
        s.journal_lines = []  # type: ignore
        accts_by_code = {a["account_code"]: a["account_id"] for a in self.acct.list_accounts(include_inactive=True)}
        s.accounting_settings = {  # type: ignore
            k: accts_by_code[v] for k, v in DEFAULT_SETTING_CODES.items() if v in accts_by_code
        }

    # ---------------- PERIOD & LINE VALIDATION ----------------
    def _resolve_open_period(self, jdate: str, allow_soft_close: bool = False, skip_window: bool = False) -> Tuple[int, int]:
        if not skip_window:
            pw = self.acct.get_posting_window()
            today_d = dt.date.today()
            jd = dt.date.fromisoformat(jdate)
            if pw.get("allowed_backdate_days") is not None:
                min_d = today_d - dt.timedelta(days=int(pw["allowed_backdate_days"]))
                if jd < min_d:
                    raise ValueError(f"تاريخ الترحيل ({jdate}) أقدم من نافذة السماح المعتمدة ({min_d.isoformat()}).")
            if pw.get("allowed_future_days") is not None:
                max_d = today_d + dt.timedelta(days=int(pw["allowed_future_days"]))
                if jd > max_d:
                    raise ValueError(f"تاريخ الترحيل ({jdate}) يتجاوز نافذة السماح المستقبلية ({max_d.isoformat()}).")

        years = self.acct.list_fiscal_years()
        for fy in years:
            if fy["start_date"] <= jdate <= fy["end_date"]:
                if fy["is_closed"]:
                    raise ValueError(f"السنة المالية ({fy['year_name']}) مقفلة ولا يُسمح بالترحيل فيها.")
                for pr in fy.get("periods", []):
                    if pr["start_date"] <= jdate <= pr["end_date"]:
                        pstat = str(pr.get("period_status") or ("HARD_CLOSE" if pr.get("is_closed") else "OPEN")).upper()
                        if pstat == "HARD_CLOSE":
                            raise ValueError(f"الفترة المحاسبية ({pr['period_name']}) مقفلة إغلاقاً نهائياً (HARD_CLOSE) ولا يُسمح بالترحيل بتاريخ {jdate}.")
                        if pstat == "SOFT_CLOSE" and not allow_soft_close:
                            raise ValueError(f"الفترة المحاسبية ({pr['period_name']}) مقفلة إغلاقاً مؤقتاً (SOFT_CLOSE)؛ يتطلب الترحيل صلاحية المدير المالي.")
                        return int(fy["fiscal_year_id"]), int(pr["period_id"])
                raise ValueError(f"لا توجد فترة شهرية مفتوحة تغطي التاريخ {jdate}.")
        raise ValueError(f"لا توجد سنة مالية معرّفة تغطي التاريخ {jdate}؛ أنشئ السنة المالية أولاً.")

    def _prepare_and_validate_lines(
        self, jdate: str, raw_lines: List[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], float, float]:
        if not raw_lines or len(raw_lines) < 2:
            raise ValueError("يجب أن يحتوي قيد اليومية على سطرين على الأقل (طرف مدين وطرف دائن).")

        accts = {int(a["account_id"]): a for a in self.acct.list_accounts(include_inactive=True)}
        curs = {int(c["currency_id"]): c for c in self.acct.list_currencies()}
        base_cur = next((c for c in curs.values() if c["is_base"]), None)
        if not base_cur:
            raise ValueError("لم يتم تعيين عملة أساسية للنظام؛ يرجى تعيينها من شاشة العملات.")
        ccs = {int(c["cost_center_id"]): c for c in self.acct.list_cost_centers(include_inactive=True)}

        prepared: List[Dict[str, Any]] = []
        tot_dr = Decimal(0)
        tot_cr = Decimal(0)

        for idx, ln in enumerate(raw_lines, start=1):
            aid = int(ln.get("account_id") or 0)
            acc = accts.get(aid)
            if not acc:
                raise ValueError(f"السطر {idx}: الحساب المحدد غير موجود.")
            if not acc["is_active"]:
                raise ValueError(f"السطر {idx}: الحساب ({acc['account_code']} — {acc['account_name']}) موقوف.")
            if not acc["is_posting"]:
                raise ValueError(f"السطر {idx}: الحساب ({acc['account_code']} — {acc['account_name']}) حساب تجميعي أب ولا يقبل الترحيل المباشر.")

            cc_id = ln.get("cost_center_id")
            cc_id = int(cc_id) if cc_id not in (None, "", 0) else None
            if acc.get("require_cost_center") and cc_id is None:
                raise ValueError(f"السطر {idx}: الحساب ({acc['account_code']} — {acc['account_name']}) يتطلب تحديد مركز تكلفة.")
            if cc_id is not None and cc_id not in ccs:
                raise ValueError(f"السطر {idx}: مركز التكلفة المحدد غير موجود.")

            cid = int(ln.get("currency_id") or base_cur["currency_id"])
            cur_obj = curs.get(cid)
            if not cur_obj:
                raise ValueError(f"السطر {idx}: العملة المحددة غير موجودة.")

            if cur_obj["is_base"]:
                rate = 1.0
            else:
                raw_rate = ln.get("exchange_rate")
                if raw_rate not in (None, "", 0):
                    rate = decimal_value(raw_rate)
                else:
                    rate = self.acct.get_effective_rate(cid, jdate)

            dr_f = decimal_value(ln.get("debit_foreign", ln.get("debit", 0)) or 0)
            cr_f = decimal_value(ln.get("credit_foreign", ln.get("credit", 0)) or 0)
            if dr_f < 0 or cr_f < 0:
                raise ValueError(f"السطر {idx}: مبالغ المدين والدائن لا تقبل السالب.")

            if dr_f > 0 and cr_f > 0:
                raise ValueError(f"السطر {idx}: لا يمكن إدخال مبلغ مدين ودائن في نفس السطر.")
            if dr_f <= 0 and cr_f <= 0:
                raise ValueError(f"السطر {idx}: يجب إدخال مبلغ أكبر من صفر في المدين أو الدائن.")

            rate = quant(rate, 6)
            dr_f, cr_f = quant(dr_f), quant(cr_f)
            if rate <= 0 or not (dr_f or cr_f):
                raise ValueError("مبلغ السطر أو سعره يساوي صفراً بعد التقريب.")
            dr_b = quant(dr_f * rate)
            cr_b = quant(cr_f * rate)
            tot_dr = quant(tot_dr + dr_b)
            tot_cr = quant(tot_cr + cr_b)

            if not (dr_b or cr_b):
                raise ValueError("مبلغ السطر بالعملة الأساسية يساوي صفراً بعد التقريب.")
            prepared.append({
                "line_no": idx,
                "account_id": aid,
                "cost_center_id": cc_id,
                "currency_id": cid,
                "exchange_rate": legacy_exact_number(rate, 6),
                "debit_foreign": legacy_exact_number(dr_f),
                "credit_foreign": legacy_exact_number(cr_f),
                "debit_base": legacy_exact_number(dr_b),
                "credit_base": legacy_exact_number(cr_b),
                "line_notes": nvarchar(ln.get("line_notes"), 300),
            })

        diff = round(abs(tot_dr - tot_cr), 4)
        if decimal_value(tot_dr) != decimal_value(tot_cr):
            raise ValueError(
                f"القيد غير متوازن: إجمالي المدين ({tot_dr:,.4f}) لا يساوي إجمالي الدائن ({tot_cr:,.4f}) — الفرق ({diff:,.4f})."
            )
        return prepared, legacy_exact_number(tot_dr), legacy_exact_number(tot_cr)

    # ---------------- CREATE & POST JOURNAL ----------------
    @financial_operation
    def create_journal(
        self,
        journal_date: str,
        description: str,
        lines: List[Dict[str, Any]],
        actor_id: int,
        branch_id: Optional[int] = None,
        source_module: str = "MANUAL",
        source_ref_id: Optional[int] = None,
        status_val: str = "POSTED",
        allow_soft_close: bool = False,
        conn: Any = None,
    ) -> Dict[str, Any]:
        jdate = validate_iso_date(journal_date, "تاريخ القيد", required=True)
        desc = nvarchar(description, 400)
        if source_module in ("MANUAL", "IMPORT"):
            for line in lines:
                nvarchar(line.get("line_notes"),300)
        if not desc:
            raise ValueError("بيان القيد (الوصف) إلزامي.")
        st_val = (status_val or "POSTED").strip().upper()
        if st_val not in ("DRAFT", "POSTED"):
            raise ValueError("حالة القيد يجب أن تكون DRAFT أو POSTED.")

        skip_win = source_module in ("FX_REVAL", "FX_REVAL_REV", "YEAR_CLOSE", "REVERSAL")
        fy_id, per_id = self._resolve_open_period(jdate, allow_soft_close=allow_soft_close, skip_window=skip_win)
        branches = self.acct.list_branches()
        if branch_id is None:
            main_b = next((b for b in branches if b.get("is_main")), branches[0] if branches else None)
            if not main_b:
                raise ValueError("لا يوجد فرع معرّف في النظام.")
            branch_id = int(main_b["branch_id"])
        else:
            if not any(int(b["branch_id"]) == int(branch_id) for b in branches):
                raise ValueError("الفرع المحدد غير موجود.")

        if source_module in ("MANUAL", "IMPORT"):
            if not any(int(b["branch_id"]) == int(branch_id) and b.get("is_active",True) for b in branches):
                raise ValueError("الفرع موقوف.")
            centers = {c["cost_center_id"] for c in self.acct.list_cost_centers(include_inactive=True) if c.get("is_active",True)}
            currencies = {c["currency_id"] for c in self.acct.list_currencies() if c.get("is_active",True)}
            validate_document_references({"branch_id":branch_id})
            for i,line in enumerate(lines,1):
                validate_document_references(line)
                if line.get("cost_center_id") and int(line["cost_center_id"]) not in centers:
                    raise ValueError(f"السطر {i}: مركز التكلفة غير موجود أو موقوف.")
                if line.get("currency_id") and int(line["currency_id"]) not in currencies:
                    raise ValueError(f"السطر {i}: العملة غير موجودة أو موقوفة.")
        prepared, tot_dr, tot_cr = self._prepare_and_validate_lines(jdate, lines)
        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            new_id = max((int(j["journal_id"]) for j in s.journal_headers), default=0) + 1  # type: ignore
            jno = f"JV-{jdate[:4]}-{new_id:06d}"
            hdr = {
                "journal_id": new_id,
                "journal_no": jno,
                "journal_date": jdate,
                "fiscal_year_id": fy_id,
                "period_id": per_id,
                "branch_id": int(branch_id),
                "source_module": source_module,
                "source_ref_id": source_ref_id,
                "description": desc,
                "status": st_val,
                "total_debit_base": tot_dr,
                "total_credit_base": tot_cr,
                "reversed_by_journal_id": None,
                "created_by": actor_id,
                "posted_by": actor_id if st_val == "POSTED" else None,
                "posted_at": now_iso if st_val == "POSTED" else None,
                "created_at": now_iso,
            }
            s.journal_headers.append(hdr)  # type: ignore
            next_lid = max((int(x["line_id"]) for x in s.journal_lines), default=0) + 1  # type: ignore
            for idx, ln in enumerate(prepared):
                s.journal_lines.append({"line_id": next_lid + idx, "journal_id": new_id, **ln})  # type: ignore
            self.store.write_audit_log("JournalHeaders", new_id, "ADD", f"قيد يومية {jno} ({st_val}) بمبلغ {tot_dr:,.2f}", actor_id)
            return self.get_journal_detail(new_id)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        external_conn = conn is not None
        active_conn = conn if external_conn else sql_store._connect()
        try:
            if not external_conn:
                active_conn.autocommit = False
            cur = active_conn.cursor()
            try:
                cur.execute("SELECT ISNULL(MAX(JournalId), 0) + 1 FROM dbo.JournalHeaders WITH (UPDLOCK, HOLDLOCK);")
                seq = int(cur.fetchone()[0])
                jno = f"JV-{jdate[:4]}-{seq:06d}"
                cur.execute(
                    """
                    INSERT INTO dbo.JournalHeaders
                    (JournalNo, JournalDate, FiscalYearId, PeriodId, BranchId, SourceModule, SourceRefId,
                     Description, Status, TotalDebitBase, TotalCreditBase, CreatedBy, PostedBy, PostedAt)
                    OUTPUT INSERTED.JournalId
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? = N'POSTED' THEN SYSDATETIME() ELSE NULL END);
                    """,
                    (
                        jno, jdate, fy_id, per_id, int(branch_id), source_module, source_ref_id,
                        desc, st_val, quant(tot_dr), quant(tot_cr), actor_id, actor_id if st_val == "POSTED" else None, st_val,
                    ),
                )
                new_id = int(cur.fetchone()[0])
                for ln in prepared:
                    cur.execute(
                        """
                        INSERT INTO dbo.JournalLines
                        (JournalId, [LineNo], AccountId, CostCenterId, CurrencyId, ExchangeRate,
                         DebitForeign, CreditForeign, DebitBase, CreditBase, LineNotes)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            new_id, ln["line_no"], ln["account_id"], ln["cost_center_id"], ln["currency_id"],
                            quant(ln["exchange_rate"], 6), quant(ln["debit_foreign"]), quant(ln["credit_foreign"]),
                            quant(ln["debit_base"]), quant(ln["credit_base"]), ln["line_notes"],
                        ),
                    )
                finish_sql_cursor(cur)
                self.store.write_audit_log("JournalHeaders", new_id, "ADD", f"قيد يومية {jno} ({st_val}) بمبلغ {tot_dr:,.2f}", actor_id, conn=active_conn)
                if not external_conn:
                    active_conn.commit()
            except Exception:
                if not external_conn:
                    active_conn.rollback()
                raise
        finally:
            if not external_conn:
                active_conn.close()
        if external_conn:
            return {
                "journal_id": new_id, "journal_no": jno, "journal_date": jdate,
                "status": st_val, "total_debit_base": tot_dr, "total_credit_base": tot_cr,
            }
        return self.get_journal_detail(new_id)

    def _link_new_invoice(self, journal_id: int, module: str, invoice_id: int) -> None:
        """Complete the reverse link only inside the creating document transaction."""
        tables = {"SALES_INV": "SalesInvoices", "PURCHASE_INV": "PurchaseInvoices"}
        unit = active(self.store)
        if unit is None or module not in tables:
            raise RuntimeError("Invoice transaction required")
        if self.is_demo:
            invoices = self.store.sales_invoices if module == "SALES_INV" else self.store.purchase_invoices
            header = next((h for h in reversed(self.store.journal_headers) if h["journal_id"] == journal_id), None)
            if (not header or header["source_module"] != module or header["source_ref_id"] is not None
                    or not any(i["invoice_id"] == invoice_id and i["journal_id"] == journal_id
                               for i in reversed(invoices))):
                raise ValueError("تعذّر مطابقة الفاتورة بقيدها.")
            header["source_ref_id"] = invoice_id
            return
        cur = unit.cursor()
        cur.execute(f"""UPDATE J SET SourceRefId=I.InvoiceId OUTPUT INSERTED.SourceRefId
                         FROM dbo.JournalHeaders J JOIN dbo.{tables[module]} I ON I.JournalId=J.JournalId
                         WHERE J.JournalId=? AND J.SourceModule=? AND J.SourceRefId IS NULL AND I.InvoiceId=?""",
                    (journal_id, module, invoice_id))
        row = cur.fetchone()
        finish_sql_cursor(cur)
        if not row or row[0] != invoice_id:
            raise ValueError("تعذّر مطابقة الفاتورة بقيدها.")

    # ---------------- LIST & DETAIL ----------------
    def list_journals(
        self,
        date_from: str = "",
        date_to: str = "",
        status_filter: str = "",
        search: str = "",
        page: int = 1,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        df = validate_iso_date(date_from, "من تاريخ") if date_from else ""
        dt_to = validate_iso_date(date_to, "إلى تاريخ") if date_to else ""
        if df and dt_to:
            validate_date_range(df, dt_to)
        st = (status_filter or "").strip().upper()
        q = (search or "").strip().lower()
        bmap = {b["branch_id"]: b["branch_name"] for b in self.acct.list_branches()}

        if self.is_demo:
            rows = []
            for h in sorted(self.store.journal_headers, key=lambda x: (x["journal_date"], x["journal_id"]), reverse=True):  # type: ignore
                if df and h["journal_date"] < df:
                    continue
                if dt_to and h["journal_date"] > dt_to:
                    continue
                if st and h["status"] != st:
                    continue
                if q and q not in h["journal_no"].lower() and q not in h["description"].lower():
                    continue
                rows.append({**h, "branch_name": bmap.get(h["branch_id"], ""), "status_ar": STATUS_AR.get(h["status"], h["status"])})
            total = len(rows)
            start = (page - 1) * page_size
            return {
                "items": rows[start:start + page_size],
                "total_count": total,
                "page": page,
                "page_size": page_size,
                "total_pages": max(1, (total + page_size - 1) // page_size),
            }

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT COUNT(1) FROM dbo.JournalHeaders
                WHERE (? = N'' OR JournalDate >= ?)
                  AND (? = N'' OR JournalDate <= ?)
                  AND (? = N'' OR Status = ?)
                  AND (? = N'' OR JournalNo LIKE N'%' + ? + N'%' OR Description LIKE N'%' + ? + N'%');
                """,
                (df, df or "1900-01-01", dt_to, dt_to or "2999-12-31", st, st, q, q, q),
            )
            total = int(cur.fetchone()[0])
            offset = (page - 1) * page_size
            cur.execute(
                """
                SELECT JournalId, JournalNo, CONVERT(NVARCHAR(10), JournalDate, 23), FiscalYearId, PeriodId,
                       BranchId, SourceModule, Description, Status, TotalDebitBase, TotalCreditBase, ReversedByJournalId
                FROM dbo.JournalHeaders
                WHERE (? = N'' OR JournalDate >= ?)
                  AND (? = N'' OR JournalDate <= ?)
                  AND (? = N'' OR Status = ?)
                  AND (? = N'' OR JournalNo LIKE N'%' + ? + N'%' OR Description LIKE N'%' + ? + N'%')
                ORDER BY JournalDate DESC, JournalId DESC
                OFFSET ? ROWS FETCH NEXT ? ROWS ONLY;
                """,
                (df, df or "1900-01-01", dt_to, dt_to or "2999-12-31", st, st, q, q, q, offset, page_size),
            )
            items = [
                {
                    "journal_id": int(r[0]), "journal_no": str(r[1]), "journal_date": str(r[2]),
                    "fiscal_year_id": int(r[3]), "period_id": int(r[4]), "branch_id": int(r[5]),
                    "branch_name": bmap.get(int(r[5]), ""), "source_module": str(r[6]),
                    "description": str(r[7]), "status": str(r[8]), "status_ar": STATUS_AR.get(str(r[8]), str(r[8])),
                    "total_debit_base": float(r[9]), "total_credit_base": float(r[10]),
                    "reversed_by_journal_id": int(r[11]) if r[11] is not None else None,
                }
                for r in cur.fetchall()
            ]
        return {
            "items": items, "total_count": total, "page": page, "page_size": page_size,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        }

    def get_journal_detail(self, journal_id: int, conn: Any = None) -> Dict[str, Any]:
        accts = {a["account_id"]: a for a in self.acct.list_accounts(include_inactive=True)}
        curs = {c["currency_id"]: c for c in self.acct.list_currencies()}
        ccs = {c["cost_center_id"]: c for c in self.acct.list_cost_centers(include_inactive=True)}
        bmap = {b["branch_id"]: b["branch_name"] for b in self.acct.list_branches()}

        if self.is_demo:
            hdr = next((h for h in self.store.journal_headers if int(h["journal_id"]) == int(journal_id)), None)  # type: ignore
            if not hdr:
                raise KeyError("قيد اليومية غير موجود.")
            lines = [
                {
                    **ln,
                    "account_code": accts.get(ln["account_id"], {}).get("account_code", ""),
                    "account_name": accts.get(ln["account_id"], {}).get("account_name", ""),
                    "currency_code": curs.get(ln["currency_id"], {}).get("currency_code", ""),
                    "cost_center_name": ccs.get(ln["cost_center_id"], {}).get("center_name", "—") if ln.get("cost_center_id") else "—",
                }
                for ln in self.store.journal_lines if int(ln["journal_id"]) == int(journal_id)  # type: ignore
            ]
            return {**hdr, "branch_name": bmap.get(hdr["branch_id"], ""), "status_ar": STATUS_AR.get(hdr["status"], hdr["status"]), "lines": lines}

        sql_store: SqlServerDataStore = self.store  # type: ignore
        owns_conn = conn is None
        active_conn = sql_store._connect() if owns_conn else conn
        try:
            cur = active_conn.cursor()
            cur.execute(
                """
                SELECT JournalId, JournalNo, CONVERT(NVARCHAR(10), JournalDate, 23), FiscalYearId, PeriodId,
                       BranchId, SourceModule, Description, Status, TotalDebitBase, TotalCreditBase, ReversedByJournalId
                FROM dbo.JournalHeaders WHERE JournalId = ?;
                """,
                (int(journal_id),),
            )
            r = cur.fetchone()
            if not r:
                raise KeyError("قيد اليومية غير موجود.")
            hdr = {
                "journal_id": int(r[0]), "journal_no": str(r[1]), "journal_date": str(r[2]),
                "fiscal_year_id": int(r[3]), "period_id": int(r[4]), "branch_id": int(r[5]),
                "branch_name": bmap.get(int(r[5]), ""), "source_module": str(r[6]),
                "description": str(r[7]), "status": str(r[8]), "status_ar": STATUS_AR.get(str(r[8]), str(r[8])),
                "total_debit_base": float(r[9]), "total_credit_base": float(r[10]),
                "reversed_by_journal_id": int(r[11]) if r[11] is not None else None,
            }
            cur.execute(
                """
                SELECT LineId, [LineNo], AccountId, CostCenterId, CurrencyId, ExchangeRate,
                       DebitForeign, CreditForeign, DebitBase, CreditBase, ISNULL(LineNotes, N'')
                FROM dbo.JournalLines WHERE JournalId = ? ORDER BY [LineNo];
                """,
                (int(journal_id),),
            )
            lines = []
            for lr in cur.fetchall():
                aid = int(lr[2])
                ccid = int(lr[3]) if lr[3] is not None else None
                cid = int(lr[4])
                lines.append({
                    "line_id": int(lr[0]), "journal_id": int(journal_id), "line_no": int(lr[1]),
                    "account_id": aid, "account_code": accts.get(aid, {}).get("account_code", ""),
                    "account_name": accts.get(aid, {}).get("account_name", ""),
                    "cost_center_id": ccid, "cost_center_name": ccs.get(ccid, {}).get("center_name", "—") if ccid else "—",
                    "currency_id": cid, "currency_code": curs.get(cid, {}).get("currency_code", ""),
                    "exchange_rate": float(lr[5]), "debit_foreign": float(lr[6]), "credit_foreign": float(lr[7]),
                    "debit_base": float(lr[8]), "credit_base": float(lr[9]), "line_notes": str(lr[10]),
                })
        finally:
            if owns_conn:
                active_conn.close()
        return {**hdr, "lines": lines}

    # ---------------- IMMUTABLE REVERSAL ENTRY ----------------
    @financial_operation
    def reverse_journal(self, journal_id: int, reverse_date: str, reason: str, actor_id: int, conn: Any = None) -> Dict[str, Any]:
        rdate = validate_iso_date(reverse_date, "تاريخ القيد العكسي")
        clean_reason = str(reason or "").strip()
        if not clean_reason:
            raise ValueError("يجب ذكر سبب عكس القيد لأغراض التدقيق المحاسبي.")

        if self.is_demo:
            orig = self.get_journal_detail(journal_id)
            if orig["status"] != "POSTED":
                raise ValueError("لا يمكن عكس إلا القيد المرحّل (POSTED) غير المعكوس مسبقاً.")
            mirrored_lines = [
                {
                    "account_id": ln["account_id"],
                    "cost_center_id": ln["cost_center_id"],
                    "currency_id": ln["currency_id"],
                    "exchange_rate": ln["exchange_rate"],
                    "debit_foreign": ln["credit_foreign"],
                    "credit_foreign": ln["debit_foreign"],
                    "line_notes": f"عكس السطر {ln['line_no']}: {ln['line_notes']}".strip(),
                }
                for ln in orig["lines"]
            ]
            rev = self.create_journal(
                journal_date=rdate,
                description=f"قيد عكسي للقيد {orig['journal_no']} — السبب: {clean_reason}",
                lines=mirrored_lines,
                actor_id=actor_id,
                branch_id=orig["branch_id"],
                source_module="REVERSAL",
                source_ref_id=orig["journal_id"],
                status_val="POSTED",
            )
            rev_id = int(rev["journal_id"])
            hdr = next(h for h in self.store.journal_headers if int(h["journal_id"]) == int(journal_id))  # type: ignore
            hdr["status"] = "REVERSED"
            hdr["reversed_by_journal_id"] = rev_id
            self.store.write_audit_log("JournalHeaders", int(journal_id), "REVERSE", f"عكس القيد {orig['journal_no']} بالقيد {rev['journal_no']}", actor_id)
            return rev

        sql_store: SqlServerDataStore = self.store  # type: ignore
        owns_conn = conn is None
        active_conn = sql_store._connect() if owns_conn else conn
        try:
            cur = active_conn.cursor()
            cur.execute("SELECT Status FROM dbo.JournalHeaders WITH (UPDLOCK, HOLDLOCK) WHERE JournalId = ?;", (int(journal_id),))
            st_row = cur.fetchone()
            finish_sql_cursor(cur)
            if not st_row:
                raise KeyError("قيد اليومية غير موجود.")
            if str(st_row[0]) != "POSTED":
                raise ValueError("لا يمكن عكس إلا القيد المرحّل (POSTED) غير المعكوس مسبقاً.")
            orig = self.get_journal_detail(journal_id, conn=active_conn)
            mirrored_lines = [
                {
                    "account_id": ln["account_id"],
                    "cost_center_id": ln["cost_center_id"],
                    "currency_id": ln["currency_id"],
                    "exchange_rate": ln["exchange_rate"],
                    "debit_foreign": ln["credit_foreign"],
                    "credit_foreign": ln["debit_foreign"],
                    "line_notes": f"عكس السطر {ln['line_no']}: {ln['line_notes']}".strip(),
                }
                for ln in orig["lines"]
            ]
            rev = self.create_journal(
                journal_date=rdate,
                description=f"قيد عكسي للقيد {orig['journal_no']} — السبب: {clean_reason}",
                lines=mirrored_lines,
                actor_id=actor_id,
                branch_id=orig["branch_id"],
                source_module="REVERSAL",
                source_ref_id=orig["journal_id"],
                status_val="POSTED",
                conn=active_conn,
            )
            rev_id = int(rev["journal_id"])
            cur = active_conn.cursor()
            cur.execute(
                "UPDATE dbo.JournalHeaders SET Status = N'REVERSED', ReversedByJournalId = ? WHERE JournalId = ? AND Status = N'POSTED';",
                (rev_id, int(journal_id)),
            )
            affected = getattr(cur, "rowcount", 1)
            finish_sql_cursor(cur)
            if affected == 0:
                raise ValueError("تم عكس القيد مسبقًا بالتزامن.")
            self.store.write_audit_log("JournalHeaders", int(journal_id), "REVERSE", f"عكس القيد {orig['journal_no']} بالقيد {rev['journal_no']}", actor_id, conn=active_conn)
            if owns_conn:
                active_conn.commit()
        except Exception:
            if owns_conn:
                active_conn.rollback()
            raise
        finally:
            if owns_conn:
                active_conn.close()
        return rev

    # ---------------- ACCOUNT LEDGER (دفتر الأستاذ العام) ----------------
    def get_account_ledger(
        self,
        account_id: int,
        date_from: str,
        date_to: str,
        branch_id: Optional[int] = None,
        cost_center_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        df = validate_iso_date(date_from, "من تاريخ")
        dt_to = validate_iso_date(date_to, "إلى تاريخ")
        validate_date_range(df, dt_to)

        accts = {a["account_id"]: a for a in self.acct.list_accounts(include_inactive=True)}
        acc = accts.get(int(account_id))
        if not acc:
            raise KeyError("الحساب غير موجود.")

        # Gather all posted/reversed lines for this account
        all_entries: List[Dict[str, Any]] = []
        if self.is_demo:
            hmap = {int(h["journal_id"]): h for h in self.store.journal_headers if h["status"] in ("POSTED", "REVERSED")}  # type: ignore
            for ln in self.store.journal_lines:  # type: ignore
                if int(ln["account_id"]) != int(account_id):
                    continue
                h = hmap.get(int(ln["journal_id"]))
                if not h:
                    continue
                if branch_id and int(h["branch_id"]) != int(branch_id):
                    continue
                if cost_center_id and ln.get("cost_center_id") != int(cost_center_id):
                    continue
                all_entries.append({
                    "journal_id": h["journal_id"], "journal_no": h["journal_no"], "journal_date": h["journal_date"],
                    "description": ln.get("line_notes") or h["description"],
                    "debit_base": float(ln["debit_base"]), "credit_base": float(ln["credit_base"]),
                })
            all_entries.sort(key=lambda x: (x["journal_date"], x["journal_id"]))
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT H.JournalId, H.JournalNo, CONVERT(NVARCHAR(10), H.JournalDate, 23),
                           CASE WHEN ISNULL(L.LineNotes, N'') <> N'' THEN L.LineNotes ELSE H.Description END,
                           L.DebitBase, L.CreditBase
                    FROM dbo.JournalLines L
                    INNER JOIN dbo.JournalHeaders H ON H.JournalId = L.JournalId
                    WHERE L.AccountId = ?
                      AND H.Status IN (N'POSTED', N'REVERSED')
                      AND (? IS NULL OR H.BranchId = ?)
                      AND (? IS NULL OR L.CostCenterId = ?)
                    ORDER BY H.JournalDate ASC, H.JournalId ASC, L.[LineNo] ASC;
                    """,
                    (int(account_id), branch_id, branch_id, cost_center_id, cost_center_id),
                )
                for r in cur.fetchall():
                    all_entries.append({
                        "journal_id": int(r[0]), "journal_no": str(r[1]), "journal_date": str(r[2]),
                        "description": str(r[3]), "debit_base": float(r[4]), "credit_base": float(r[5]),
                    })

        is_debit_nat = acc["account_nature"] == "DEBIT"
        opening = 0.0
        rows: List[Dict[str, Any]] = []
        tot_dr = 0.0
        tot_cr = 0.0

        for e in all_entries:
            delta = subtract_amount(e["debit_base"], e["credit_base"]) if is_debit_nat else subtract_amount(e["credit_base"], e["debit_base"])
            if e["journal_date"] < df:
                opening = add_amount(opening, delta)
            elif e["journal_date"] <= dt_to:
                tot_dr = add_amount(tot_dr, e["debit_base"])
                tot_cr = add_amount(tot_cr, e["credit_base"])
                rows.append(e)

        running = opening
        for r in rows:
            delta = subtract_amount(r["debit_base"], r["credit_base"]) if is_debit_nat else subtract_amount(r["credit_base"], r["debit_base"])
            running = add_amount(running, delta)
            r["running_balance"] = running

        return {
            "account": acc,
            "date_from": df,
            "date_to": dt_to,
            "opening_balance": opening,
            "total_debit": tot_dr,
            "total_credit": tot_cr,
            "closing_balance": running,
            "rows": rows,
        }

    def export_ledger_excel(self, ledger_data: Dict[str, Any]) -> bytes:
        wb = Workbook()
        try:
            ws = wb.active
            ws.title = "الأستاذ العام"
            ws.views.sheetView[0].rightToLeft = True
            ws.freeze_panes = "A4"

            acc = ledger_data["account"]
            ws.merge_cells("A1:F1")
            ws["A1"] = _safe_excel_val(f"كشف حساب الأستاذ العام: {acc['account_code']} — {acc['account_name']}")
            ws["A1"].font = Font(name="Calibri", size=13, bold=True, color="0F3D33")
            ws["A1"].alignment = Alignment(horizontal="center")

            ws.merge_cells("A2:F2")
            ws["A2"] = f"الفترة: {ledger_data['date_from']} إلى {ledger_data['date_to']} | الرصيد الافتتاحي: {ledger_data['opening_balance']:,.2f} | الرصيد الختامي: {ledger_data['closing_balance']:,.2f}"
            ws["A2"].alignment = Alignment(horizontal="center")

            hdr_fill = PatternFill(start_color="0F3D33", end_color="0F3D33", fill_type="solid")
            hdr_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            thin = Side(border_style="thin", color="CBD5E1")
            border = Border(left=thin, right=thin, top=thin, bottom=thin)

            headers = ["التاريخ", "رقم القيد", "البيان", "مدين", "دائن", "الرصيد التراكمي"]
            widths = [14, 18, 44, 16, 16, 18]
            for i, (h, w) in enumerate(zip(headers, widths), start=1):
                c = ws.cell(row=3, column=i, value=h)
                c.fill = hdr_fill
                c.font = hdr_font
                c.alignment = Alignment(horizontal="center", vertical="center")
                c.border = border
                ws.column_dimensions[get_column_letter(i)].width = w

            for r_idx, row in enumerate(ledger_data["rows"], start=4):
                vals = [
                    row["journal_date"], row["journal_no"], row["description"],
                    row["debit_base"], row["credit_base"], row["running_balance"],
                ]
                for c_idx, v in enumerate(vals, start=1):
                    cell = ws.cell(row=r_idx, column=c_idx, value=_safe_excel_val(v))
                    cell.border = border
                    cell.alignment = Alignment(horizontal="right" if c_idx == 3 else "center", vertical="center")

            buf = io.BytesIO()
            wb.save(buf)
            return buf.getvalue()
        finally:
            wb.close()

    # ---------------- ACCOUNTING SETTINGS ----------------
    def get_settings(self) -> Dict[str, int]:
        if self.is_demo:
            return dict(self.store.accounting_settings)  # type: ignore
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT SettingKey, AccountId FROM dbo.AccountingSettings;")
            return {str(r[0]): int(r[1]) for r in cur.fetchall()}
