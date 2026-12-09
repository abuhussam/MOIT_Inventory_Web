"""v19.0 Phase 4 — Fixed Assets Register, Straight-Line Depreciation & Disposal Engine (IAS 16).

Full integration with:
- Phase 1 SystemPoliciesService (`mod_fixed_assets` gate on writes, historical reads preserved)
- General Ledger (`1201` Asset Cost, `1202` Accumulated Depreciation, `5205` Depreciation Expense,
  `5206` Loss on Disposal, `4201` Gain on Disposal)
- Strict monthly idempotency (Unique AssetId + PeriodYm prevents duplicate monthly depreciation)
- Exact `Decimal` + `ROUND_HALF_UP` arithmetic and salvage value floor protection
"""
from __future__ import annotations

import calendar
import datetime as dt
import re
from decimal import Decimal
from typing import Any, Dict, List, Optional

from .amounts import decimal_value, quant, legacy_exact_number, positive_amount, nonnegative_amount
from .db import DataStore, DemoDataStore, SqlServerDataStore
from .posting_transaction import financial_operation
from .validators import validate_finite_number, validate_iso_date


PERIOD_YM_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _period_end_date(period_ym: str) -> str:
    if not PERIOD_YM_RE.match(period_ym):
        raise ValueError("صيغة فترة الإهلاك يجب أن تكون YYYY-MM (مثل 2026-11).")
    y, m = int(period_ym[:4]), int(period_ym[5:7])
    last_day = calendar.monthrange(y, m)[1]
    return f"{y:04d}-{m:02d}-{last_day:02d}"


class FixedAssetsService:
    """Manages Fixed Assets Register, Idempotent Monthly Straight-Line Depreciation, and Disposal."""

    def __init__(
        self,
        store: DataStore,
        acct_svc: Any,
        gl_svc: Any,
        policies_svc: Any = None,
    ) -> None:
        self.store = store
        self.acct = acct_svc
        self.gl = gl_svc
        self.policies = policies_svc
        self.is_demo = isinstance(store, DemoDataStore)
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            if not hasattr(s, "fixed_assets"):
                s.fixed_assets = []  # type: ignore
            if not hasattr(s, "fixed_asset_depr_runs"):
                s.fixed_asset_depr_runs = []  # type: ignore

    def _base_currency_id(self) -> int:
        base_cur = next(c for c in self.acct.list_currencies() if c["is_base"])
        return int(base_cur["currency_id"])

    # ------------------------------------------------------------------
    # Historical Reads (Always Allowed Even When mod_fixed_assets=False)
    # ------------------------------------------------------------------
    def list_assets(self, status_filter: Optional[str] = None) -> Dict[str, Any]:
        items: List[Dict[str, Any]] = []
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            for a in s.fixed_assets:  # type: ignore
                if status_filter and a.get("status") != status_filter.upper():
                    continue
                items.append(dict(a))
            items.sort(key=lambda x: int(x["asset_id"]), reverse=True)
        else:
            with self.store.connect() as conn:  # type: ignore
                cur = conn.cursor()
                where = "WHERE Status = ?" if status_filter else ""
                params = (status_filter.upper(),) if status_filter else ()
                cur.execute(
                    f"""
                    SELECT AssetId, AssetCode, AssetName, CategoryName, BranchId, CostCenterId,
                           CONVERT(NVARCHAR(10), PurchaseDate, 23),
                           CONVERT(NVARCHAR(10), DepreciationStartDate, 23),
                           AcquisitionCostBase, SalvageValueBase, UsefulLifeMonths, DepreciationMethod,
                           AccumulatedDeprBase, NetBookValueBase, Status,
                           AssetAccountId, AccumDeprAccountId, DeprExpenseAccountId,
                           AcquisitionJournalId, CONVERT(NVARCHAR(10), DisposalDate, 23),
                           DisposalProceedsBase, DisposalJournalId, Notes
                    FROM dbo.FixedAssets
                    {where}
                    ORDER BY AssetId DESC;
                    """,
                    params,
                )
                for r in cur.fetchall():
                    items.append({
                        "asset_id": int(r[0]), "asset_code": str(r[1]), "asset_name": str(r[2]),
                        "category_name": str(r[3]), "branch_id": int(r[4]),
                        "cost_center_id": int(r[5]) if r[5] else None,
                        "purchase_date": str(r[6]), "depreciation_start_date": str(r[7]),
                        "acquisition_cost_base": legacy_exact_number(r[8]), "salvage_value_base": legacy_exact_number(r[9]),
                        "useful_life_months": int(r[10]), "depreciation_method": str(r[11]),
                        "accumulated_depr_base": legacy_exact_number(r[12]), "net_book_value_base": legacy_exact_number(r[13]),
                        "status": str(r[14]), "asset_account_id": int(r[15]),
                        "accum_depr_account_id": int(r[16]), "depr_expense_account_id": int(r[17]),
                        "acquisition_journal_id": int(r[18]) if r[18] else None,
                        "disposal_date": str(r[19]) if r[19] else None,
                        "disposal_proceeds_base": legacy_exact_number(r[20]) if r[20] is not None else None,
                        "disposal_journal_id": int(r[21]) if r[21] else None,
                        "notes": str(r[22] or ""),
                    })

        active_items = [a for a in items if a["status"] != "DISPOSED"]
        tot_cost = quant(sum((decimal_value(a["acquisition_cost_base"]) for a in active_items), Decimal("0")), 4)
        tot_accum = quant(sum((decimal_value(a["accumulated_depr_base"]) for a in active_items), Decimal("0")), 4)
        tot_nbv = quant(sum((decimal_value(a["net_book_value_base"]) for a in active_items), Decimal("0")), 4)
        return {
            "items": items,
            "summary": {
                "total_assets_count": len(items),
                "active_assets_count": sum(1 for a in items if a["status"] == "ACTIVE"),
                "fully_depreciated_count": sum(1 for a in items if a["status"] == "FULLY_DEPRECIATED"),
                "disposed_count": sum(1 for a in items if a["status"] == "DISPOSED"),
                "total_acquisition_cost_base": legacy_exact_number(tot_cost),
                "total_accumulated_depr_base": legacy_exact_number(tot_accum),
                "total_net_book_value_base": legacy_exact_number(tot_nbv),
            },
        }

    def get_asset(self, asset_id: int) -> Dict[str, Any]:
        all_assets = self.list_assets()["items"]
        for a in all_assets:
            if int(a["asset_id"]) == int(asset_id):
                return a
        raise LookupError(f"الأصل الثابت رقم #{asset_id} غير موجود.")

    def list_depreciation_runs(self, asset_id: Optional[int] = None, period_ym: Optional[str] = None) -> List[Dict[str, Any]]:
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            rows = [
                dict(r) for r in s.fixed_asset_depr_runs  # type: ignore
                if (asset_id is None or int(r["asset_id"]) == int(asset_id))
                and (period_ym is None or r["period_ym"] == period_ym)
            ]
            rows.sort(key=lambda x: int(x["run_id"]), reverse=True)
            return rows
        with self.store.connect() as conn:  # type: ignore
            cur = conn.cursor()
            clauses, params = [], []
            if asset_id is not None:
                clauses.append("r.AssetId = ?")
                params.append(int(asset_id))
            if period_ym is not None:
                clauses.append("r.PeriodYm = ?")
                params.append(period_ym)
            where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
            cur.execute(
                f"""
                SELECT r.RunId, r.AssetId, a.AssetCode, a.AssetName, r.PeriodYm,
                       CONVERT(NVARCHAR(10), r.RunDate, 23), r.DeprAmountBase,
                       r.AccumAfterBase, r.NbvAfterBase, r.JournalId
                FROM dbo.FixedAssetDepreciationRuns r
                INNER JOIN dbo.FixedAssets a ON a.AssetId = r.AssetId
                {where}
                ORDER BY r.RunId DESC;
                """,
                tuple(params),
            )
            return [
                {
                    "run_id": int(x[0]), "asset_id": int(x[1]), "asset_code": str(x[2]),
                    "asset_name": str(x[3]), "period_ym": str(x[4]), "run_date": str(x[5]),
                    "depr_amount_base": legacy_exact_number(x[6]), "accum_after_base": legacy_exact_number(x[7]),
                    "nbv_after_base": legacy_exact_number(x[8]), "journal_id": int(x[9]),
                }
                for x in cur.fetchall()
            ]

    # ------------------------------------------------------------------
    # Register Fixed Asset (with Optional Acquisition GL Entry)
    # ------------------------------------------------------------------
    @financial_operation
    def create_asset(self, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        if self.policies is not None:
            self.policies.assert_module_enabled("mod_fixed_assets")

        name = str(data.get("asset_name") or "").strip()[:160]
        if not name:
            raise ValueError("اسم الأصل الثابت مطلوب.")
        category = str(data.get("category_name") or "عام").strip()[:100]
        p_date = validate_iso_date(data.get("purchase_date") or dt.date.today().strftime("%Y-%m-%d"), "تاريخ الشراء")
        d_start = validate_iso_date(data.get("depreciation_start_date") or p_date, "تاريخ بدء الإهلاك")
        if d_start < p_date:
            raise ValueError("تاريخ بدء الإهلاك لا يمكن أن يسبق تاريخ الشراء.")

        cost_d = quant(positive_amount(data.get("acquisition_cost_base")), 4)
        salvage_d = quant(nonnegative_amount(data.get("salvage_value_base", 0) or 0), 4)
        if salvage_d >= cost_d:
            raise ValueError("القيمة التخريدية يجب أن تكون أقل من تكلفة اقتناء الأصل.")

        life_months = int(data.get("useful_life_months") or 0)
        if life_months < 1 or life_months > 1200:
            raise ValueError("العمر الإنتاجي للأصل يجب أن يكون بين 1 و1200 شهر.")

        branches = self.acct.list_branches()
        br_id = int(data.get("branch_id") or (branches[0]["branch_id"] if branches else 1))
        cc_id = int(data["cost_center_id"]) if data.get("cost_center_id") else None

        settings = self.gl.get_settings()
        asset_acc = int(data.get("asset_account_id") or settings.get("FIXED_ASSETS_COST") or 0)
        accum_acc = int(data.get("accum_depr_account_id") or settings.get("ACCUMULATED_DEPRECIATION") or 0)
        exp_acc = int(data.get("depr_expense_account_id") or settings.get("DEPRECIATION_EXPENSE") or 0)
        if not asset_acc or not accum_acc or not exp_acc:
            raise ValueError("حسابات الأصول الثابتة والإهلاك (1201 / 1202 / 5205) غير مهيأة.")

        acq_jv_id: Optional[int] = None
        if bool(data.get("post_acquisition_journal", False)):
            cr_acc = int(data.get("credit_account_id") or 0)
            if cr_acc <= 0:
                raise ValueError("يجب تحديد الحساب الدائن (صندوق/بنك/مورد/رأس مال) عند ترحيل قيد اقتناء الأصل.")
            base_cur_id = self._base_currency_id()
            jv = self.gl.create_journal(
                journal_date=p_date,
                description=f"قيد اقتناء أصل ثابت — {name}",
                lines=[
                    {
                        "account_id": asset_acc, "cost_center_id": cc_id, "currency_id": base_cur_id,
                        "exchange_rate": 1.0, "debit_foreign": legacy_exact_number(cost_d), "credit_foreign": 0.0,
                        "line_notes": f"إثبات تكلفة اقتناء الأصل الثابت: {name}",
                    },
                    {
                        "account_id": cr_acc, "currency_id": base_cur_id,
                        "exchange_rate": 1.0, "debit_foreign": 0.0, "credit_foreign": legacy_exact_number(cost_d),
                        "line_notes": f"سداد / التزام اقتناء الأصل الثابت: {name}",
                    },
                ],
                actor_id=actor_id,
                branch_id=br_id,
                source_module="FIXED_ASSET_ACQ",
                status_val="POSTED",
            )
            acq_jv_id = int(jv["journal_id"])

        notes = str(data.get("notes") or "").strip()[:400]
        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            new_id = max((int(x["asset_id"]) for x in s.fixed_assets), default=0) + 1  # type: ignore
            code = str(data.get("asset_code") or f"FA-{new_id:04d}").strip()[:40]
            if any(x["asset_code"] == code for x in s.fixed_assets):  # type: ignore
                raise ValueError(f"رمز الأصل الثابت ({code}) مستخدم مسبقًا.")
            rec = {
                "asset_id": new_id, "asset_code": code, "asset_name": name, "category_name": category,
                "branch_id": br_id, "cost_center_id": cc_id, "purchase_date": p_date,
                "depreciation_start_date": d_start, "acquisition_cost_base": legacy_exact_number(cost_d),
                "salvage_value_base": legacy_exact_number(salvage_d), "useful_life_months": life_months,
                "depreciation_method": "STRAIGHT_LINE", "accumulated_depr_base": 0.0,
                "net_book_value_base": legacy_exact_number(cost_d), "status": "ACTIVE",
                "asset_account_id": asset_acc, "accum_depr_account_id": accum_acc,
                "depr_expense_account_id": exp_acc, "acquisition_journal_id": acq_jv_id,
                "disposal_date": None, "disposal_proceeds_base": None, "disposal_journal_id": None,
                "notes": notes, "created_by": actor_id, "created_at": now_iso,
            }
            s.fixed_assets.append(rec)  # type: ignore
            self.store.write_audit_log("FixedAssets", new_id, "ADD", f"{code} — {name} بتكلفة {legacy_exact_number(cost_d):,.2f}", actor_id)
            return rec

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ISNULL(MAX(AssetId), 0) + 1 FROM dbo.FixedAssets WITH (UPDLOCK, HOLDLOCK);")
            seq = int(cur.fetchone()[0])
            code = str(data.get("asset_code") or f"FA-{seq:04d}").strip()[:40]
            cur.execute(
                """
                INSERT INTO dbo.FixedAssets
                    (AssetCode, AssetName, CategoryName, BranchId, CostCenterId, PurchaseDate, DepreciationStartDate,
                     AcquisitionCostBase, SalvageValueBase, UsefulLifeMonths, DepreciationMethod,
                     AccumulatedDeprBase, NetBookValueBase, Status,
                     AssetAccountId, AccumDeprAccountId, DeprExpenseAccountId, AcquisitionJournalId, Notes, CreatedBy)
                OUTPUT INSERTED.AssetId
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, N'STRAIGHT_LINE', 0, ?, N'ACTIVE', ?, ?, ?, ?, ?, ?);
                """,
                (
                    code, name, category, br_id, cc_id, p_date, d_start,
                    legacy_exact_number(cost_d), legacy_exact_number(salvage_d), life_months, legacy_exact_number(cost_d),
                    asset_acc, accum_acc, exp_acc, acq_jv_id, notes, actor_id,
                ),
            )
            new_id = int(cur.fetchone()[0])
            conn.commit()
        self.store.write_audit_log("FixedAssets", new_id, "ADD", f"{code} — {name} بتكلفة {legacy_exact_number(cost_d):,.2f}", actor_id)
        return self.get_asset(new_id)

    # ------------------------------------------------------------------
    # Idempotent Monthly Straight-Line Depreciation Run (IAS 16)
    # ------------------------------------------------------------------
    @financial_operation
    def run_monthly_depreciation(
        self,
        period_ym: str,
        actor_id: int,
        run_date: Optional[str] = None,
        asset_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        if self.policies is not None:
            self.policies.assert_module_enabled("mod_fixed_assets")

        period_end = _period_end_date(period_ym)
        r_date = validate_iso_date(run_date or period_end, "تاريخ تشغيل الإهلاك")
        base_cur_id = self._base_currency_id()

        assets = [self.get_asset(asset_id)] if asset_id is not None else self.list_assets(status_filter="ACTIVE")["items"]
        existing_runs = {(int(r["asset_id"]), r["period_ym"]) for r in self.list_depreciation_runs(period_ym=period_ym)}

        posted_runs: List[Dict[str, Any]] = []
        skipped_already_run = 0
        total_depr_posted = Decimal("0.0000")

        for a in assets:
            aid = int(a["asset_id"])
            if a["status"] != "ACTIVE":
                continue
            if str(a["depreciation_start_date"])[:10] > period_end:
                continue
            if (aid, period_ym) in existing_runs:
                skipped_already_run += 1
                continue

            cost_d = quant(decimal_value(a["acquisition_cost_base"]), 4)
            salvage_d = quant(decimal_value(a["salvage_value_base"]), 4)
            accum_d = quant(decimal_value(a["accumulated_depr_base"]), 4)
            nbv_d = quant(decimal_value(a["net_book_value_base"]), 4)
            life_m = int(a["useful_life_months"])

            rem_depr = quant((cost_d - salvage_d) - accum_d, 4)
            if rem_depr <= Decimal("0"):
                continue

            # v19.0.1 Fix 5: Schedule-based period index so the final scheduled month closes any rounding residual cleanly
            start_str = str(a["depreciation_start_date"])[:7]
            sy, sm = int(start_str[:4]), int(start_str[5:7])
            py, pm = int(period_ym[:4]), int(period_ym[5:7])
            month_index = (py - sy) * 12 + (pm - sm) + 1
            if month_index < 1:
                continue

            monthly_d = quant((cost_d - salvage_d) / Decimal(life_m), 4)
            if month_index >= life_m:
                actual_d = rem_depr
            else:
                actual_d = min(monthly_d, rem_depr)
            if actual_d <= Decimal("0"):
                continue

            new_accum = quant(accum_d + actual_d, 4)
            new_nbv = quant(cost_d - new_accum, 4)
            new_status = "FULLY_DEPRECIATED" if new_nbv <= salvage_d else "ACTIVE"

            jv = self.gl.create_journal(
                journal_date=r_date,
                description=f"إهلاك شهري ({period_ym}) — {a['asset_code']} {a['asset_name']}",
                lines=[
                    {
                        "account_id": int(a["depr_expense_account_id"]),
                        "cost_center_id": a.get("cost_center_id"),
                        "currency_id": base_cur_id, "exchange_rate": 1.0,
                        "debit_foreign": legacy_exact_number(actual_d), "credit_foreign": 0.0,
                        "line_notes": f"مصروف إهلاك {period_ym} — {a['asset_name']}",
                    },
                    {
                        "account_id": int(a["accum_depr_account_id"]),
                        "currency_id": base_cur_id, "exchange_rate": 1.0,
                        "debit_foreign": 0.0, "credit_foreign": legacy_exact_number(actual_d),
                        "line_notes": f"مجمع إهلاك {period_ym} — {a['asset_name']}",
                    },
                ],
                actor_id=actor_id,
                branch_id=int(a["branch_id"]),
                source_module="ASSET_DEPR",
                status_val="POSTED",
            )
            jv_id = int(jv["journal_id"])

            if self.is_demo:
                s: DemoDataStore = self.store  # type: ignore
                for rec in s.fixed_assets:  # type: ignore
                    if int(rec["asset_id"]) == aid:
                        rec["accumulated_depr_base"] = legacy_exact_number(new_accum)
                        rec["net_book_value_base"] = legacy_exact_number(new_nbv)
                        rec["status"] = new_status
                        break
                run_id = max((int(x["run_id"]) for x in s.fixed_asset_depr_runs), default=0) + 1  # type: ignore
                run_rec = {
                    "run_id": run_id, "asset_id": aid, "asset_code": a["asset_code"],
                    "asset_name": a["asset_name"], "period_ym": period_ym, "run_date": r_date,
                    "depr_amount_base": legacy_exact_number(actual_d), "accum_after_base": legacy_exact_number(new_accum),
                    "nbv_after_base": legacy_exact_number(new_nbv), "journal_id": jv_id, "created_by": actor_id,
                }
                s.fixed_asset_depr_runs.append(run_rec)  # type: ignore
                posted_runs.append(run_rec)
            else:
                sql_store: SqlServerDataStore = self.store  # type: ignore
                with sql_store._connect() as conn:
                    cur = conn.cursor()
                    cur.execute(
                        """
                        INSERT INTO dbo.FixedAssetDepreciationRuns
                            (AssetId, PeriodYm, RunDate, DeprAmountBase, AccumAfterBase, NbvAfterBase, JournalId, CreatedBy)
                        OUTPUT INSERTED.RunId
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (aid, period_ym, r_date, legacy_exact_number(actual_d), legacy_exact_number(new_accum), legacy_exact_number(new_nbv), jv_id, actor_id),
                    )
                    run_id = int(cur.fetchone()[0])
                    cur.execute(
                        "UPDATE dbo.FixedAssets SET AccumulatedDeprBase=?, NetBookValueBase=?, Status=? WHERE AssetId=?;",
                        (legacy_exact_number(new_accum), legacy_exact_number(new_nbv), new_status, aid),
                    )
                    conn.commit()
                posted_runs.append({
                    "run_id": run_id, "asset_id": aid, "asset_code": a["asset_code"],
                    "asset_name": a["asset_name"], "period_ym": period_ym, "run_date": r_date,
                    "depr_amount_base": legacy_exact_number(actual_d), "accum_after_base": legacy_exact_number(new_accum),
                    "nbv_after_base": legacy_exact_number(new_nbv), "journal_id": jv_id,
                })

            total_depr_posted += actual_d

        if posted_runs:
            self.store.write_audit_log(
                "FixedAssetDepreciationRuns",
                posted_runs[0]["run_id"],
                "POST",
                f"إهلاك الفترة {period_ym}: {len(posted_runs)} أصل بمبلغ {float(total_depr_posted):,.2f}",
                actor_id,
            )

        return {
            "ok": True,
            "period_ym": period_ym,
            "run_date": r_date,
            "posted_count": len(posted_runs),
            "skipped_already_run": skipped_already_run,
            "total_depreciation_base": legacy_exact_number(total_depr_posted),
            "runs": posted_runs,
        }

    # ------------------------------------------------------------------
    # Asset Disposal / Derecognition with Gain or Loss (IAS 16)
    # ------------------------------------------------------------------
    @financial_operation
    def dispose_asset(
        self,
        asset_id: int,
        disposal_date: str,
        proceeds_base: Any,
        actor_id: int,
        debit_account_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        if self.policies is not None:
            self.policies.assert_module_enabled("mod_fixed_assets")

        a = self.get_asset(asset_id)
        if a["status"] == "DISPOSED":
            raise ValueError("الأصل الثابت مستبعد مسبقًا ولا يمكن استبعاده مرة أخرى.")

        d_date = validate_iso_date(disposal_date, "تاريخ الاستبعاد")
        if d_date < str(a["purchase_date"])[:10]:
            raise ValueError("تاريخ الاستبعاد لا يمكن أن يسبق تاريخ الشراء.")

        proc_d = quant(nonnegative_amount(proceeds_base or 0), 4)
        if proc_d > Decimal("0") and not debit_account_id:
            raise ValueError("يجب تحديد حساب التحصيل (صندوق/بنك) عند وجود متحصلات بيع للأصل.")

        cost_d = quant(decimal_value(a["acquisition_cost_base"]), 4)
        accum_d = quant(decimal_value(a["accumulated_depr_base"]), 4)
        nbv_d = quant(decimal_value(a["net_book_value_base"]), 4)
        gain_loss = quant(proc_d - nbv_d, 4)

        settings = self.gl.get_settings()
        gain_acc = int(settings.get("ASSET_DISPOSAL_GAIN") or 0)
        loss_acc = int(settings.get("ASSET_DISPOSAL_LOSS") or 0)
        base_cur_id = self._base_currency_id()

        gl_lines: List[Dict[str, Any]] = []
        if proc_d > Decimal("0"):
            gl_lines.append({
                "account_id": int(debit_account_id), "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": legacy_exact_number(proc_d), "credit_foreign": 0.0,
                "line_notes": f"متحصلات بيع/استبعاد الأصل {a['asset_code']} — {a['asset_name']}",
            })
        if accum_d > Decimal("0"):
            gl_lines.append({
                "account_id": int(a["accum_depr_account_id"]), "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": legacy_exact_number(accum_d), "credit_foreign": 0.0,
                "line_notes": f"إقفال مجمع إهلاك الأصل {a['asset_code']}",
            })
        if gain_loss < Decimal("0"):
            if not loss_acc:
                raise ValueError("حساب خسائر استبعاد الأصول (5206) غير مهيأ.")
            gl_lines.append({
                "account_id": loss_acc, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": legacy_exact_number(abs(gain_loss)), "credit_foreign": 0.0,
                "line_notes": f"خسارة استبعاد الأصل {a['asset_code']}",
            })
        gl_lines.append({
            "account_id": int(a["asset_account_id"]), "currency_id": base_cur_id, "exchange_rate": 1.0,
            "debit_foreign": 0.0, "credit_foreign": legacy_exact_number(cost_d),
            "line_notes": f"إقفال تكلفة الأصل الثابت المستبعد {a['asset_code']}",
        })
        if gain_loss > Decimal("0"):
            if not gain_acc:
                raise ValueError("حساب أرباح استبعاد الأصول (4201) غير مهيأ.")
            gl_lines.append({
                "account_id": gain_acc, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": 0.0, "credit_foreign": legacy_exact_number(gain_loss),
                "line_notes": f"ربح بيع/استبعاد الأصل {a['asset_code']}",
            })

        jv = self.gl.create_journal(
            journal_date=d_date,
            description=f"قيد استبعاد أصل ثابت — {a['asset_code']} {a['asset_name']}",
            lines=gl_lines,
            actor_id=actor_id,
            branch_id=int(a["branch_id"]),
            source_module="ASSET_DISPOSAL",
            status_val="POSTED",
        )
        jv_id = int(jv["journal_id"])

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            for rec in s.fixed_assets:  # type: ignore
                if int(rec["asset_id"]) == int(asset_id):
                    rec["status"] = "DISPOSED"
                    rec["disposal_date"] = d_date
                    rec["disposal_proceeds_base"] = legacy_exact_number(proc_d)
                    rec["disposal_journal_id"] = jv_id
                    break
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    "UPDATE dbo.FixedAssets SET Status=N'DISPOSED', DisposalDate=?, DisposalProceedsBase=?, DisposalJournalId=? WHERE AssetId=?;",
                    (d_date, legacy_exact_number(proc_d), jv_id, int(asset_id)),
                )
                conn.commit()

        self.store.write_audit_log("FixedAssets", int(asset_id), "DISPOSE", f"استبعاد {a['asset_code']} بربح/خسارة {legacy_exact_number(gain_loss):,.2f}", actor_id)
        return {
            "ok": True,
            "asset": self.get_asset(asset_id),
            "gain_or_loss_base": legacy_exact_number(gain_loss),
            "disposal_journal_id": jv_id,
        }

    def list_residual_rounding_assets(self, as_of_ym: Optional[str] = None) -> Dict[str, Any]:
        """Report legacy assets whose scheduled useful life has elapsed yet still carry a residual NBV > salvage.
        Never mutates historical journals silently; returns exact adjustment proposal for audit review.
        """
        ym = as_of_ym or dt.date.today().strftime("%Y-%m")
        _period_end_date(ym)
        py, pm = int(ym[:4]), int(ym[5:7])
        flagged: List[Dict[str, Any]] = []
        for a in self.list_assets()["items"]:
            if a["status"] != "ACTIVE":
                continue
            start_str = str(a["depreciation_start_date"])[:7]
            sy, sm = int(start_str[:4]), int(start_str[5:7])
            elapsed = (py - sy) * 12 + (pm - sm) + 1
            life_m = int(a["useful_life_months"])
            cost_d = quant(decimal_value(a["acquisition_cost_base"]), 4)
            salvage_d = quant(decimal_value(a["salvage_value_base"]), 4)
            accum_d = quant(decimal_value(a["accumulated_depr_base"]), 4)
            residual = quant((cost_d - salvage_d) - accum_d, 4)
            if elapsed >= life_m and residual > Decimal("0"):
                flagged.append({
                    "asset_id": int(a["asset_id"]),
                    "asset_code": a["asset_code"],
                    "asset_name": a["asset_name"],
                    "useful_life_months": life_m,
                    "elapsed_months_as_of": elapsed,
                    "residual_amount_base": legacy_exact_number(residual),
                    "as_of_period_ym": ym,
                    "recommended_action_ar": f"تشغيل قسط تسوية إقفال بمبلغ {legacy_exact_number(residual):.4f} في الفترة {ym} (مدين 5205 / دائن 1202) لإغلاق فرق التقريب وحفظ أثر التدقيق.",
                })
        return {"as_of_period_ym": ym, "count": len(flagged), "items": flagged}
