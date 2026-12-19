"""ERP Phase 7 — Foreign Exchange (FX) Revaluation (IAS 21) & Fiscal Year-End Closing Engine (v13.6).

Enforces strict IFRS / GAAP accounting controls in both SQL Server & Demo Mode:
  1. FX Revaluation (IAS 21):
     - Evaluates monetary ASSET & LIABILITY accounts held in any non-base foreign currency up to RevalDate
     - Computes Book Base vs Revalued Base (NetForeign * ClosingRate) -> Unrealized FX Gain (4202) / FX Loss (5204)
     - Posts a single atomic balanced Double-Entry Journal (source_module='FX_REVAL')
  2. Fiscal Year-End Closing:
     - Verifies Trial Balance is balanced and Fiscal Year is open
     - Zeros out ALL Revenue & Expense accounts via a balanced Closing Journal (source_module='YEAR_CLOSE')
     - Transfers exact Net Income / (Loss) to Retained Earnings (3103)
     - Locks ALL 12 monthly FiscalPeriods AND marks FiscalYears.IsClosed = 1 to permanently prevent backdated posting
"""
from __future__ import annotations
from .amounts import product, quant
from .validators import nvarchar
from .posting_transaction import financial_operation

import datetime as dt
from typing import Any, Dict, List, Optional

from .accounting_store import AccountingCoreService
from .db import DataStore, DemoDataStore, SqlServerDataStore
from .fin_reports_store import FinancialReportsService
from .gl_store import GeneralLedgerService
from .validators import validate_finite_number, validate_iso_date


class FiscalClosingService:
    """Enterprise FX Revaluation & Fiscal Year-End Closing Service."""

    def __init__(
        self,
        store: DataStore,
        acct_svc: AccountingCoreService,
        gl_svc: GeneralLedgerService,
        fin_svc: FinancialReportsService,
    ):
        self.store = store
        self.acct = acct_svc
        self.gl = gl_svc
        self.fin = fin_svc
        self.is_demo = isinstance(store, DemoDataStore)
        if self.is_demo:
            self._init_demo_closing()

    def _init_demo_closing(self) -> None:
        s: DemoDataStore = self.store  # type: ignore
        if hasattr(s, "_closing_ready"):
            return
        s._closing_ready = True  # type: ignore
        s.fx_reval_runs = []  # type: ignore
        s.fiscal_closing_runs = []  # type: ignore

    @staticmethod
    def _is_account_monetary(acc: Dict[str, Any]) -> bool:
        """IAS 21.23(a)-(b): Only monetary ASSET/LIABILITY accounts are revalued; Inventory (1105*) & Fixed Assets (12*/13*) are excluded."""
        if not acc or acc.get("root_type") not in ("ASSET", "LIABILITY"):
            return False
        if "is_monetary" in acc and acc["is_monetary"] is not None:
            return bool(acc["is_monetary"])
        code = str(acc.get("account_code") or "").strip()
        if code.startswith(("1105", "12", "13")):
            return False
        return True

    # ---------------- 1. FX REVALUATION (IAS 21) ----------------
    def preview_fx_revaluation(
        self, currency_id: int, reval_date: str, closing_rate: float, branch_id: Optional[int] = None
    ) -> Dict[str, Any]:
        rdate = validate_iso_date(reval_date, "تاريخ إعادة التقييم")
        rate = float(validate_finite_number(closing_rate, "سعر الصرف الختامي", strictly_positive=True) or 0.0)

        rate = float(quant(rate,6))
        if rate <= 0:
            raise ValueError("سعر الإقفال بعد التقريب يجب أن يكون موجباً.")
        curs = {int(c["currency_id"]): c for c in self.acct.list_currencies()}
        cur_obj = curs.get(int(currency_id))
        if not cur_obj:
            raise KeyError("العملة المحددة غير موجودة.")
        if cur_obj["is_base"]:
            raise ValueError("لا يمكن إعادة تقييم العملة الأساسية؛ اختر عملة أجنبية.")

        accts = {int(a["account_id"]): a for a in self.acct.list_accounts(include_inactive=True) if a["is_posting"]}

        # Gather posted lines for this foreign currency up to rdate on ASSET/LIABILITY accounts
        agg: Dict[int, Dict[str, float]] = {}
        if self.is_demo:
            hmap = {
                int(h["journal_id"]): h
                for h in self.store.journal_headers  # type: ignore
                if h["status"] in ("POSTED", "REVERSED") and h["journal_date"] <= rdate
                and (not branch_id or int(h["branch_id"]) == int(branch_id))
            }
            valuation_journals = {jid for run in self.store.fx_reval_runs if run["currency_id"] == currency_id
                                  for jid in (run["journal_id"],run.get("auto_reverse_journal_id")) if jid}
            for ln in self.store.journal_lines:  # type: ignore
                valuation = ln["journal_id"] in valuation_journals
                if not valuation and int(ln["currency_id"]) != int(currency_id):
                    continue
                if int(ln["journal_id"]) not in hmap:
                    continue
                aid = int(ln["account_id"])
                acc = accts.get(aid)
                if not self._is_account_monetary(acc or {}):
                    continue
                d = agg.setdefault(aid, {"net_f": 0.0, "book_b": 0.0})
                if not valuation:
                    d["net_f"] = round(d["net_f"] + float(ln["debit_foreign"]) - float(ln["credit_foreign"]), 4)
                d["book_b"] = round(d["book_b"] + float(ln["debit_base"]) - float(ln["credit_base"]), 4)
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT L.AccountId,
                           ISNULL(SUM(CASE WHEN L.CurrencyId=? THEN L.DebitForeign - L.CreditForeign ELSE 0 END), 0),
                           ISNULL(SUM(L.DebitBase - L.CreditBase), 0)
                    FROM dbo.JournalLines L
                    INNER JOIN dbo.JournalHeaders H ON H.JournalId = L.JournalId
                    INNER JOIN dbo.ChartOfAccounts A ON A.AccountId = L.AccountId
                    WHERE H.Status IN (N'POSTED', N'REVERSED')
                      AND H.JournalDate <= CAST(? AS DATE)
                      AND (L.CurrencyId = ? OR EXISTS (SELECT 1 FROM dbo.FxRevaluationRuns F
                        WHERE F.CurrencyId=? AND (H.JournalId=F.JournalId OR H.JournalId=F.AutoReverseJournalId)))
                      AND A.RootType IN (N'ASSET', N'LIABILITY')
                      AND A.IsMonetary = 1
                      AND (? IS NULL OR H.BranchId = ?)
                    GROUP BY L.AccountId;
                    """,
                    (int(currency_id),rdate,int(currency_id),int(currency_id),branch_id,branch_id),
                )
                for r in cur.fetchall():
                    agg[int(r[0])] = {"net_f": round(float(r[1]), 4), "book_b": round(float(r[2]), 4)}

        items = []
        tot_f = tot_book = tot_reval = tot_gl = 0.0
        for aid, d in sorted(agg.items(), key=lambda kv: accts[kv[0]]["account_code"]):
            if abs(d["net_f"]) < 0.0001 and abs(d["book_b"]) < 0.0001:
                continue
            reval_b = product(d["net_f"],rate)
            diff_b = round(reval_b - d["book_b"], 4)
            if diff_b == 0:
                continue
            acc = accts[aid]
            tot_f = round(tot_f + d["net_f"], 4)
            tot_book = round(tot_book + d["book_b"], 4)
            tot_reval = round(tot_reval + reval_b, 4)
            tot_gl = round(tot_gl + diff_b, 4)
            items.append({
                "account_id": aid,
                "account_code": acc["account_code"],
                "account_name": acc["account_name"],
                "root_type": acc["root_type"],
                "net_foreign": d["net_f"],
                "book_value_base": d["book_b"],
                "revalued_base": reval_b,
                "gain_loss_base": diff_b,
            })

        return {
            "currency": cur_obj,
            "reval_date": rdate,
            "closing_rate": round(rate, 6),
            "items": items,
            "total_net_foreign": tot_f,
            "total_book_base": tot_book,
            "total_revalued_base": tot_reval,
            "total_gain_loss_base": tot_gl,
            "has_adjustments": len(items) > 0,
            "monetary_only": True,
            "next_day_reverse_date": (dt.date.fromisoformat(rdate) + dt.timedelta(days=1)).isoformat(),
        }

    @financial_operation
    def execute_fx_revaluation(
        self,
        currency_id: int,
        reval_date: str,
        closing_rate: float,
        actor_id: int,
        branch_id: Optional[int] = None,
        notes: str = "",
        auto_reverse: bool = True,
        reverse_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        branches_chk = self.acct.list_branches()
        br_chk = int(branch_id or next((b["branch_id"] for b in branches_chk if b.get("is_main")), branches_chk[0]["branch_id"]))
        prev = self.preview_fx_revaluation(currency_id, reval_date, closing_rate, br_chk)
        # Duplicate revaluation guard for same (currency, reval_date, branch)
        if self.is_demo:
            dup = next(
                (r for r in self.store.fx_reval_runs  # type: ignore
                 if int(r["currency_id"]) == int(currency_id) and str(r["reval_date"]) == prev["reval_date"] and int(r["branch_id"]) == br_chk),
                None,
            )
            if dup:
                raise ValueError(f"تم تنفيذ إعادة تقييم لهذه العملة بتاريخ {prev['reval_date']} مسبقاً (رقم العملية {dup['run_no']}).")
        else:
            sql_store_chk: SqlServerDataStore = self.store  # type: ignore
            with sql_store_chk._connect() as conn_chk:
                cur_chk = conn_chk.cursor()
                cur_chk.execute(
                    "SELECT TOP 1 RunNo FROM dbo.FxRevaluationRuns WHERE CurrencyId = ? AND RevalDate = CAST(? AS DATE) AND BranchId = ?;",
                    (int(currency_id), prev["reval_date"], br_chk),
                )
                dup_r = cur_chk.fetchone()
                if dup_r:
                    raise ValueError(f"تم تنفيذ إعادة تقييم لهذه العملة بتاريخ {prev['reval_date']} مسبقاً (رقم العملية {dup_r[0]}).")

        if not prev["has_adjustments"]:
            raise ValueError("لا توجد فروق إعادة تقييم عملة مستحقة للتسوية بهذا السعر.")

        settings = self.gl.get_settings()
        gain_acc = int(settings.get("FX_GAIN") or 0)
        loss_acc = int(settings.get("FX_LOSS") or 0)
        if not gain_acc or not loss_acc:
            raise ValueError("حسابات أرباح وخسائر فروق العملة (4202 / 5204) غير مهيأة في إعدادات النظام.")

        curs = self.acct.list_currencies()
        base_cur = next(c for c in curs if c["is_base"])
        base_cur_id = int(base_cur["currency_id"])
        ccs = self.acct.list_cost_centers(include_inactive=False)
        default_cc = int(ccs[0]["cost_center_id"]) if ccs else None
        branches = self.acct.list_branches()
        br_id = int(branch_id or next((b["branch_id"] for b in branches if b.get("is_main")), branches[0]["branch_id"]))

        gl_lines = []
        for it in prev["items"]:
            diff = float(it["gain_loss_base"])
            if diff > 0:
                gl_lines.append({
                    "account_id": it["account_id"], "currency_id": base_cur_id, "exchange_rate": 1.0,
                    "debit_foreign": diff, "credit_foreign": 0.0,
                    "line_notes": f"فرق إعادة تقييم عملة ({prev['currency']['currency_code']}) بسعر {prev['closing_rate']}",
                })
                gl_lines.append({
                    "account_id": gain_acc, "cost_center_id": default_cc, "currency_id": base_cur_id, "exchange_rate": 1.0,
                    "debit_foreign": 0.0, "credit_foreign": diff,
                    "line_notes": f"أرباح فروق تقييم عملة — {it['account_name']}",
                })
            else:
                amt = abs(diff)
                gl_lines.append({
                    "account_id": loss_acc, "cost_center_id": default_cc, "currency_id": base_cur_id, "exchange_rate": 1.0,
                    "debit_foreign": amt, "credit_foreign": 0.0,
                    "line_notes": f"خسائر فروق تقييم عملة — {it['account_name']}",
                })
                gl_lines.append({
                    "account_id": it["account_id"], "currency_id": base_cur_id, "exchange_rate": 1.0,
                    "debit_foreign": 0.0, "credit_foreign": amt,
                    "line_notes": f"فرق إعادة تقييم عملة ({prev['currency']['currency_code']}) بسعر {prev['closing_rate']}",
                })

        jv = self.gl.create_journal(
            journal_date=prev["reval_date"],
            description=f"قيد إعادة تقييم العملة ({prev['currency']['currency_code']}) بسعر {prev['closing_rate']} {notes}".strip(),
            lines=gl_lines,
            actor_id=actor_id,
            branch_id=br_id,
            source_module="FX_REVAL",
            status_val="POSTED",
        )
        jv_id = int(jv["journal_id"])
        clean_notes = nvarchar(notes, 300)
        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # IAS 21.23 Auto-Reversal on Day 1 of next period (mirrors every debit/credit line 100%)
        auto_rev_id: Optional[int] = None
        auto_rev_no: str = ""
        auto_rev_date: Optional[str] = None
        if auto_reverse:
            rev_dt = validate_iso_date(reverse_date, "تاريخ القيد العكسي") if reverse_date else prev["next_day_reverse_date"]
            if rev_dt <= prev["reval_date"]:
                raise ValueError("تاريخ العكس يجب أن يلي تاريخ إعادة التقييم.")
            rev_lines = [
                {
                    **ln,
                    "debit_foreign": ln["credit_foreign"],
                    "credit_foreign": ln["debit_foreign"],
                    "line_notes": f"عكس تلقائي — {ln['line_notes']}",
                }
                for ln in gl_lines
            ]
            try:
                rev_jv = self.gl.create_journal(
                    journal_date=rev_dt,
                    description=f"قيد عكسي تلقائي لإعادة تقييم ({prev['currency']['currency_code']}) المرجع {jv['journal_no']}",
                    lines=rev_lines,
                    actor_id=actor_id,
                    branch_id=br_id,
                    source_module="FX_REVAL_REV",
                    source_ref_id=jv_id,
                    status_val="POSTED",
                )
                auto_rev_id = int(rev_jv["journal_id"])
                auto_rev_no = str(rev_jv["journal_no"])
                auto_rev_date = rev_dt
            except ValueError as exc:
                raise ValueError(f"تعذّر قيد العكس المطلوب: {exc}") from exc

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            new_id = max((int(r["run_id"]) for r in s.fx_reval_runs), default=0) + 1  # type: ignore
            run_no = f"FXR-{prev['reval_date'][:4]}-{new_id:06d}"
            row = {
                "run_id": new_id, "run_no": run_no, "reval_date": prev["reval_date"], "branch_id": br_id,
                "currency_id": int(currency_id), "currency_code": prev["currency"]["currency_code"],
                "closing_rate": prev["closing_rate"], "total_net_foreign": prev["total_net_foreign"],
                "book_value_base": prev["total_book_base"], "revalued_base": prev["total_revalued_base"],
                "gain_loss_base": prev["total_gain_loss_base"], "journal_id": jv_id, "journal_no": jv["journal_no"],
                "auto_reverse_journal_id": auto_rev_id, "auto_reverse_journal_no": auto_rev_no,
                "auto_reverse_date": auto_rev_date,
                "notes": clean_notes, "created_by": actor_id, "created_at": now_iso,
            }
            s.fx_reval_runs.append(row)  # type: ignore
            rev_note = f" (قيد عكسي {auto_rev_no} بتاريخ {auto_rev_date})" if auto_rev_no else ""
            self.store.write_audit_log("FxRevaluationRuns", new_id, "ADD", f"{run_no} صافي فرق {prev['total_gain_loss_base']:,.2f}{rev_note}", actor_id)
            return row

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ISNULL(MAX(RunId), 0) + 1 FROM dbo.FxRevaluationRuns WITH (UPDLOCK, HOLDLOCK);")
            seq = int(cur.fetchone()[0])
            run_no = f"FXR-{prev['reval_date'][:4]}-{seq:06d}"
            cur.execute(
                """
                INSERT INTO dbo.FxRevaluationRuns
                    (RunNo, RevalDate, BranchId, CurrencyId, ClosingRate, TotalNetForeign, BookValueBase, RevaluedBase, GainLossBase, JournalId, AutoReverseJournalId, AutoReverseDate, Notes, CreatedBy)
                OUTPUT INSERTED.RunId
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    run_no, prev["reval_date"], br_id, int(currency_id), prev["closing_rate"],
                    prev["total_net_foreign"], prev["total_book_base"], prev["total_revalued_base"],
                    prev["total_gain_loss_base"], jv_id, auto_rev_id, auto_rev_date, clean_notes, actor_id,
                ),
            )
            new_id = int(cur.fetchone()[0])
            conn.commit()
        rev_note = f" (قيد عكسي {auto_rev_no} بتاريخ {auto_rev_date})" if auto_rev_no else ""
        self.store.write_audit_log("FxRevaluationRuns", new_id, "ADD", f"{run_no} صافي فرق {prev['total_gain_loss_base']:,.2f}{rev_note}", actor_id)
        return {
            "run_id": new_id, "run_no": run_no, "reval_date": prev["reval_date"], "branch_id": br_id,
            "currency_id": int(currency_id), "currency_code": prev["currency"]["currency_code"],
            "closing_rate": prev["closing_rate"], "total_net_foreign": prev["total_net_foreign"],
            "book_value_base": prev["total_book_base"], "revalued_base": prev["total_revalued_base"],
            "gain_loss_base": prev["total_gain_loss_base"], "journal_id": jv_id, "journal_no": jv["journal_no"],
            "auto_reverse_journal_id": auto_rev_id, "auto_reverse_journal_no": auto_rev_no,
            "auto_reverse_date": auto_rev_date,
            "notes": clean_notes,
        }

    def list_fx_revaluation_history(self) -> List[Dict[str, Any]]:
        curs = {int(c["currency_id"]): c["currency_code"] for c in self.acct.list_currencies()}
        if self.is_demo:
            return list(reversed(self.store.fx_reval_runs))  # type: ignore
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT RunId, RunNo, CONVERT(NVARCHAR(10), RevalDate, 23), BranchId, CurrencyId,
                       ClosingRate, TotalNetForeign, BookValueBase, RevaluedBase, GainLossBase, JournalId, Notes
                FROM dbo.FxRevaluationRuns ORDER BY RunId DESC;
                """
            )
            return [
                {
                    "run_id": int(r[0]), "run_no": str(r[1]), "reval_date": str(r[2]), "branch_id": int(r[3]),
                    "currency_id": int(r[4]), "currency_code": curs.get(int(r[4]), ""),
                    "closing_rate": float(r[5]), "total_net_foreign": float(r[6]), "book_value_base": float(r[7]),
                    "revalued_base": float(r[8]), "gain_loss_base": float(r[9]), "journal_id": int(r[10]), "notes": str(r[11] or ""),
                }
                for r in cur.fetchall()
            ]

    # ---------------- 2. FISCAL YEAR-END CLOSING (الإقفال السنوي) ----------------
    def preview_year_closing(self, fiscal_year_id: int) -> Dict[str, Any]:
        fys = self.acct.list_fiscal_years()
        fy = next((y for y in fys if int(y["fiscal_year_id"]) == int(fiscal_year_id)), None)
        if not fy:
            raise KeyError("السنة المالية المحددة غير موجودة.")

        tb = self.fin.get_trial_balance(fy["start_date"], fy["end_date"])
        inc = self.fin.get_income_statement(fy["start_date"], fy["end_date"])
        settings = self.gl.get_settings()
        re_acc_id = int(settings.get("RETAINED_EARNINGS") or 0)
        accts = {int(a["account_id"]): a for a in self.acct.list_accounts(include_inactive=True)}
        re_acc = accts.get(re_acc_id, {})

        return {
            "fiscal_year": fy,
            "is_already_closed": bool(fy["is_closed"]),
            "trial_balance_balanced": bool(tb["is_balanced"]),
            "total_revenue_base": inc["total_revenue"],
            "total_expense_base": round(inc["total_cogs"] + inc["total_operating_expenses"], 4),
            "net_income_base": inc["net_income"],
            "revenues": inc["revenues"],
            "expenses": inc["cogs"] + inc["expenses"],
            "retained_earnings_account": {
                "account_id": re_acc_id,
                "account_code": re_acc.get("account_code", "3103"),
                "account_name": re_acc.get("account_name", "الأرباح المحتجزة"),
            },
            "can_close": (not fy["is_closed"]) and bool(tb["is_balanced"]) and bool(re_acc_id),
        }

    @financial_operation
    def execute_year_closing(self, fiscal_year_id: int, actor_id: int, notes: str = "") -> Dict[str, Any]:
        prev = self.preview_year_closing(fiscal_year_id)
        if prev["is_already_closed"]:
            raise ValueError("هذه السنة المالية مقفلة بالفعل ولا يمكن إعادة إقفالها.")
        if not prev["trial_balance_balanced"]:
            raise ValueError("لا يمكن إقفال السنة المالية لأن ميزان المراجعة غير متوازن.")

        fy = prev["fiscal_year"]
        re_acc_id = int(prev["retained_earnings_account"]["account_id"])
        if not re_acc_id:
            raise ValueError("حساب الأرباح المحتجزة (3103) غير مهيأ.")

        curs = self.acct.list_currencies()
        base_cur = next(c for c in curs if c["is_base"])
        base_cur_id = int(base_cur["currency_id"])
        ccs = self.acct.list_cost_centers(include_inactive=False)
        default_cc = int(ccs[0]["cost_center_id"]) if ccs else None
        accts = {int(a["account_id"]): a for a in self.acct.list_accounts(include_inactive=True)}

        # Ensure the closing period (last period of FY) is temporarily open if needed? No — require open or use end_date
        gl_lines = []
        for rev in prev["revenues"]:
            amt = float(rev["amount_base"])
            if abs(amt) < 0.0001:
                continue
            req_cc = default_cc if accts.get(rev["account_id"], {}).get("require_cost_center") else None
            if amt > 0:
                gl_lines.append({"account_id": rev["account_id"], "cost_center_id": req_cc, "currency_id": base_cur_id, "exchange_rate": 1.0, "debit_foreign": amt, "credit_foreign": 0.0, "line_notes": f"إقفال إيرادات {fy['year_name']}"})
            else:
                gl_lines.append({"account_id": rev["account_id"], "cost_center_id": req_cc, "currency_id": base_cur_id, "exchange_rate": 1.0, "debit_foreign": 0.0, "credit_foreign": abs(amt), "line_notes": f"إقفال إيرادات {fy['year_name']}"})

        for exp in prev["expenses"]:
            amt = float(exp["amount_base"])
            if abs(amt) < 0.0001:
                continue
            req_cc = default_cc if accts.get(exp["account_id"], {}).get("require_cost_center") else None
            if amt > 0:
                gl_lines.append({"account_id": exp["account_id"], "cost_center_id": req_cc, "currency_id": base_cur_id, "exchange_rate": 1.0, "debit_foreign": 0.0, "credit_foreign": amt, "line_notes": f"إقفال مصروفات {fy['year_name']}"})
            else:
                gl_lines.append({"account_id": exp["account_id"], "cost_center_id": req_cc, "currency_id": base_cur_id, "exchange_rate": 1.0, "debit_foreign": abs(amt), "credit_foreign": 0.0, "line_notes": f"إقفال مصروفات {fy['year_name']}"})

        net_inc = float(prev["net_income_base"])
        if abs(net_inc) >= 0.0001:
            if net_inc > 0:
                gl_lines.append({"account_id": re_acc_id, "currency_id": base_cur_id, "exchange_rate": 1.0, "debit_foreign": 0.0, "credit_foreign": net_inc, "line_notes": f"ترحيل صافي ربح السنة {fy['year_name']} إلى الأرباح المحتجزة"})
            else:
                gl_lines.append({"account_id": re_acc_id, "currency_id": base_cur_id, "exchange_rate": 1.0, "debit_foreign": abs(net_inc), "credit_foreign": 0.0, "line_notes": f"ترحيل صافي خسارة السنة {fy['year_name']} إلى الأرباح المحتجزة"})

        if len(gl_lines) < 2:
            raise ValueError("لا توجد أرصدة إيرادات أو مصروفات لإقفالها في هذه السنة المالية.")

        jv = self.gl.create_journal(
            journal_date=fy["end_date"],
            description=f"قيد الإقفال السنوي للسنة المالية ({fy['year_name']}) وترحيل النتيجة للأرباح المحتجزة {notes}".strip(),
            lines=gl_lines,
            actor_id=actor_id,
            source_module="YEAR_CLOSE",
            status_val="POSTED",
        )
        jv_id = int(jv["journal_id"])
        clean_notes = nvarchar(notes, 300)
        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Lock ALL 12 periods & close Fiscal Year
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            for fy_row in s.fiscal_years:  # type: ignore
                if int(fy_row["fiscal_year_id"]) == int(fiscal_year_id):
                    fy_row["is_closed"] = True
            for pr in s.fiscal_periods:  # type: ignore
                if int(pr["fiscal_year_id"]) == int(fiscal_year_id):
                    pr["is_closed"] = True
                    pr["period_status"] = "HARD_CLOSE"
            new_id = max((int(r["closing_id"]) for r in s.fiscal_closing_runs), default=0) + 1  # type: ignore
            row = {
                "closing_id": new_id, "fiscal_year_id": int(fiscal_year_id), "year_name": fy["year_name"],
                "closing_date": fy["end_date"], "total_revenue_base": prev["total_revenue_base"],
                "total_expense_base": prev["total_expense_base"], "net_income_base": net_inc,
                "retained_earnings_account_id": re_acc_id, "closing_journal_id": jv_id,
                "closing_journal_no": jv["journal_no"], "notes": clean_notes, "created_by": actor_id, "created_at": now_iso,
            }
            s.fiscal_closing_runs.append(row)  # type: ignore
            self.store.write_audit_log("FiscalClosingRuns", new_id, "CLOSE", f"إقفال السنة {fy['year_name']} بصافي نتيجة {net_inc:,.2f}", actor_id)
            return row

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("UPDATE dbo.FiscalPeriods SET IsClosed = 1, PeriodStatus = N'HARD_CLOSE' WHERE FiscalYearId = ?;", (int(fiscal_year_id),))
            cur.execute("UPDATE dbo.FiscalYears SET IsClosed = 1 WHERE FiscalYearId = ?;", (int(fiscal_year_id),))
            cur.execute(
                """
                INSERT INTO dbo.FiscalClosingRuns
                    (FiscalYearId, ClosingDate, TotalRevenueBase, TotalExpenseBase, NetIncomeBase, RetainedEarningsAccountId, ClosingJournalId, Notes, CreatedBy)
                OUTPUT INSERTED.ClosingId
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (int(fiscal_year_id), fy["end_date"], prev["total_revenue_base"], prev["total_expense_base"], net_inc, re_acc_id, jv_id, clean_notes, actor_id),
            )
            new_id = int(cur.fetchone()[0])
            conn.commit()
        self.store.write_audit_log("FiscalClosingRuns", new_id, "CLOSE", f"إقفال السنة {fy['year_name']} بصافي نتيجة {net_inc:,.2f}", actor_id)
        return {
            "closing_id": new_id, "fiscal_year_id": int(fiscal_year_id), "year_name": fy["year_name"],
            "closing_date": fy["end_date"], "total_revenue_base": prev["total_revenue_base"],
            "total_expense_base": prev["total_expense_base"], "net_income_base": net_inc,
            "retained_earnings_account_id": re_acc_id, "closing_journal_id": jv_id,
            "closing_journal_no": jv["journal_no"], "notes": clean_notes,
        }

    def list_year_closing_history(self) -> List[Dict[str, Any]]:
        fys = {int(y["fiscal_year_id"]): y["year_name"] for y in self.acct.list_fiscal_years()}
        if self.is_demo:
            return list(reversed(self.store.fiscal_closing_runs))  # type: ignore
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT ClosingId, FiscalYearId, CONVERT(NVARCHAR(10), ClosingDate, 23),
                       TotalRevenueBase, TotalExpenseBase, NetIncomeBase, RetainedEarningsAccountId, ClosingJournalId, Notes
                FROM dbo.FiscalClosingRuns ORDER BY ClosingId DESC;
                """
            )
            return [
                {
                    "closing_id": int(r[0]), "fiscal_year_id": int(r[1]), "year_name": fys.get(int(r[1]), ""),
                    "closing_date": str(r[2]), "total_revenue_base": float(r[3]), "total_expense_base": float(r[4]),
                    "net_income_base": float(r[5]), "retained_earnings_account_id": int(r[6]),
                    "closing_journal_id": int(r[7]), "notes": str(r[8] or ""),
                }
                for r in cur.fetchall()
            ]
