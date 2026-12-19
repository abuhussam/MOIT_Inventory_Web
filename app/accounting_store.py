"""ERP Phase 1 — Financial Core Service (v13.0) for SQL Server & Demo Mode.

Manages:
  - Branches & Branch-Store mapping (without modifying dbo.Stores)
  - Currencies (user-selectable Base Currency) & historical Exchange Rates
  - Fiscal Years & 12 auto-generated monthly Fiscal Periods (open/close locks)
  - Standard 5-Root Chart of Accounts (hierarchical, cycle-safe, system-protected)
  - Cost Centers (hierarchical, branch-linked, cycle-safe)
"""
from __future__ import annotations
from .amounts import positive_amount, legacy_exact_number
from .posting_transaction import financial_operation, catalog_write, finish_sql_cursor

import calendar
import datetime as dt
from typing import Any, Dict, List, Optional

from .db import DataStore, DemoDataStore, SqlServerDataStore
from .validators import nvarchar, validate_finite_number, validate_iso_date

ROOT_TYPE_AR = {
    "ASSET": "الأصول",
    "LIABILITY": "الخصوم والالتزامات",
    "EQUITY": "حقوق الملكية",
    "REVENUE": "الإيرادات",
    "EXPENSE": "المصروفات والتكاليف",
}
DEFAULT_NATURE_BY_ROOT = {
    "ASSET": "DEBIT",
    "LIABILITY": "CREDIT",
    "EQUITY": "CREDIT",
    "REVENUE": "CREDIT",
    "EXPENSE": "DEBIT",
}
MONTH_NAMES_AR = [
    "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
    "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر",
]


def _default_coa_seed() -> List[Dict[str, Any]]:
    """Standard 5-Root IFRS Chart of Accounts seed matching 006_AccountingCore.sql."""
    rows = [
        (1, "1", "الأصول", None, "ASSET", "DEBIT", False, False, True),
        (2, "2", "الخصوم والالتزامات", None, "LIABILITY", "CREDIT", False, False, True),
        (3, "3", "حقوق الملكية", None, "EQUITY", "CREDIT", False, False, True),
        (4, "4", "الإيرادات", None, "REVENUE", "CREDIT", False, False, True),
        (5, "5", "المصروفات والتكاليف", None, "EXPENSE", "DEBIT", False, False, True),
        (6, "11", "الأصول المتداولة", 1, "ASSET", "DEBIT", False, False, True),
        (7, "12", "الأصول الثابتة", 1, "ASSET", "DEBIT", False, False, True),
        (8, "21", "الخصوم المتداولة", 2, "LIABILITY", "CREDIT", False, False, True),
        (9, "22", "الخصوم طويلة الأجل", 2, "LIABILITY", "CREDIT", False, False, True),
        (10, "31", "رأس المال والاحتياطيات والأرباح", 3, "EQUITY", "CREDIT", False, False, True),
        (11, "41", "إيرادات النشاط الرئيسي", 4, "REVENUE", "CREDIT", False, False, True),
        (12, "42", "إيرادات أخرى وفروق عملة", 4, "REVENUE", "CREDIT", False, False, True),
        (13, "51", "تكلفة المبيعات وفروق المخزون", 5, "EXPENSE", "DEBIT", False, False, True),
        (14, "52", "المصروفات التشغيلية والإدارية", 5, "EXPENSE", "DEBIT", False, False, True),
        (15, "1101", "الصناديق النقدية", 6, "ASSET", "DEBIT", False, False, True),
        (16, "1102", "البنوك والحسابات الجارية", 6, "ASSET", "DEBIT", False, False, True),
        (17, "1103", "حافظة الشيكات تحت التحصيل", 6, "ASSET", "DEBIT", True, False, True),
        (18, "1104", "العملاء (الذمم المدينة)", 6, "ASSET", "DEBIT", True, False, True),
        (19, "1105", "المخزون السلعي", 6, "ASSET", "DEBIT", True, False, True),
        (20, "1106", "سلف وعُهد الموظفين", 6, "ASSET", "DEBIT", True, False, True),
        (21, "1201", "الأصول الثابتة والمعدات", 7, "ASSET", "DEBIT", True, False, True),
        (22, "2101", "الموردون (الذمم الدائنة)", 8, "LIABILITY", "CREDIT", True, False, True),
        (23, "2102", "شيكات صادرة تحت السداد", 8, "LIABILITY", "CREDIT", True, False, True),
        (24, "2103", "مصروفات مستحقة", 8, "LIABILITY", "CREDIT", True, False, True),
        (25, "2104", "ضرائب مستحقة", 8, "LIABILITY", "CREDIT", True, False, True),
        (26, "2105", "رواتب مستحقة الدفع", 8, "LIABILITY", "CREDIT", True, False, True),
        (27, "3101", "رأس المال", 10, "EQUITY", "CREDIT", True, False, True),
        (28, "3102", "الاحتياطيات", 10, "EQUITY", "CREDIT", True, False, True),
        (29, "3103", "الأرباح والخسائر المحتجزة", 10, "EQUITY", "CREDIT", True, False, True),
        (30, "3104", "أرباح وخسائر العام الجاري", 10, "EQUITY", "CREDIT", True, False, True),
        (31, "4101", "إيرادات المبيعات", 11, "REVENUE", "CREDIT", True, True, True),
        (32, "4102", "مردودات ومسموحات المبيعات", 11, "REVENUE", "DEBIT", True, True, True),
        (33, "4103", "خصم مسموح به", 11, "REVENUE", "DEBIT", True, True, True),
        (34, "4201", "إيرادات أخرى متنوعة", 12, "REVENUE", "CREDIT", True, False, True),
        (35, "4202", "أرباح فروق العملة", 12, "REVENUE", "CREDIT", True, False, True),
        (36, "5101", "تكلفة البضاعة المباعة (COGS)", 13, "EXPENSE", "DEBIT", True, True, True),
        (37, "5102", "فروق الجرد السنوي", 13, "EXPENSE", "DEBIT", True, False, True),
        (38, "5201", "الرواتب والأجور", 14, "EXPENSE", "DEBIT", True, True, True),
        (39, "5202", "المصروفات العمومية والخدمات", 14, "EXPENSE", "DEBIT", False, False, True),
        (40, "5203", "مصروفات البيع والتسويق", 14, "EXPENSE", "DEBIT", True, True, True),
        (41, "5204", "خسائر فروق العملة", 14, "EXPENSE", "DEBIT", True, False, True),
        (42, "520201", "الكهرباء والطاقة", 39, "EXPENSE", "DEBIT", True, True, True),
        (43, "520202", "المياه", 39, "EXPENSE", "DEBIT", True, True, True),
        (44, "520203", "الإيجارات", 39, "EXPENSE", "DEBIT", True, True, True),
        (45, "520204", "الصيانة والتشغيل", 39, "EXPENSE", "DEBIT", True, True, True),
        (46, "1107", "ضريبة القيمة المضافة — مدخلات (قابلة للاسترداد)", 6, "ASSET", "DEBIT", True, False, True),
        (47, "210401", "ضريبة القيمة المضافة — مخرجات (المبيعات)", 25, "LIABILITY", "CREDIT", True, False, True),
        (48, "1202", "مجمع إهلاك الأصول الثابتة", 7, "ASSET", "CREDIT", True, False, True),
        (49, "5205", "مصروف إهلاك الأصول الثابتة", 14, "EXPENSE", "DEBIT", True, False, True),
        (50, "5206", "خسائر استبعاد أصول ثابتة", 14, "EXPENSE", "DEBIT", True, False, True),
    ]
    return [
        {
            "account_id": aid,
            "account_code": code,
            "account_name": name,
            "parent_account_id": pid,
            "root_type": rtype,
            "account_nature": nature,
            "is_posting": is_post,
            "currency_id": None,
            "require_cost_center": req_cc,
            "is_system": is_sys,
            "is_active": True,
        }
        for (aid, code, name, pid, rtype, nature, is_post, req_cc, is_sys) in rows
    ]


class AccountingCoreService:
    """Unified ERP Phase 1 Financial Core Service (SQL Server & Demo Mode)."""

    def __init__(self, store: DataStore):
        self.store = store
        self.is_demo = isinstance(store, DemoDataStore)
        if self.is_demo:
            self._init_demo_accounting()

    def _init_demo_accounting(self) -> None:
        s: DemoDataStore = self.store  # type: ignore
        if hasattr(s, "_acct_p1_ready"):
            return
        s._acct_p1_ready = True  # type: ignore
        s.branches = [  # type: ignore
            {"branch_id": 1, "branch_code": "BR-01", "branch_name": "الفرع الرئيسي", "address": "", "phone": "", "is_main": True, "is_active": True},
        ]
        s.branch_stores = [(1, 1), (1, 2), (1, 3), (1, 4)]  # type: ignore
        s.currencies = [  # type: ignore
            {"currency_id": 1, "currency_code": "YER", "currency_name": "الريال اليمني", "symbol": "ر.ي", "decimal_places": 2, "is_base": True, "is_active": True, "min_rate": None, "max_rate": None, "max_deviation_pct": None},
            {"currency_id": 2, "currency_code": "SAR", "currency_name": "الريال السعودي", "symbol": "ر.س", "decimal_places": 2, "is_base": False, "is_active": True, "min_rate": 100.0, "max_rate": 2500.0, "max_deviation_pct": 25.0},
            {"currency_id": 3, "currency_code": "USD", "currency_name": "الدولار الأمريكي", "symbol": "$", "decimal_places": 2, "is_base": False, "is_active": True, "min_rate": 400.0, "max_rate": 6000.0, "max_deviation_pct": 25.0},
        ]
        today = dt.date.today().isoformat()
        now_ts = f"{today} 00:00:00"
        s.exchange_rates = [  # type: ignore
            {"rate_id": 1, "currency_id": 2, "rate_date": today, "effective_at": now_ts, "exchange_rate": 425.0, "buy_rate": 424.0, "sell_rate": 426.0, "rate_source": "MANUAL", "notes": "سعر صرف مرجعي", "created_by": 1},
            {"rate_id": 2, "currency_id": 3, "rate_date": today, "effective_at": now_ts, "exchange_rate": 1600.0, "buy_rate": 1595.0, "sell_rate": 1605.0, "rate_source": "MANUAL", "notes": "سعر صرف مرجعي", "created_by": 1},
        ]
        yr = dt.date.today().year
        s.fiscal_years = [  # type: ignore
            {"fiscal_year_id": 1, "year_code": f"FY-{yr}", "year_name": f"السنة المالية {yr}", "start_date": f"{yr}-01-01", "end_date": f"{yr}-12-31", "is_closed": False},
        ]
        s.fiscal_periods = []  # type: ignore
        for m in range(1, 13):
            last_day = calendar.monthrange(yr, m)[1]
            s.fiscal_periods.append({  # type: ignore
                "period_id": m,
                "fiscal_year_id": 1,
                "period_no": m,
                "period_name": f"{MONTH_NAMES_AR[m - 1]} {yr}",
                "start_date": f"{yr}-{m:02d}-01",
                "end_date": f"{yr}-{m:02d}-{last_day:02d}",
                "is_closed": False,
                "period_status": "OPEN",
                "status_reason": "",
            })
        s.posting_window = {"allowed_backdate_days": None, "allowed_future_days": None}  # type: ignore
        s.chart_of_accounts = _default_coa_seed()  # type: ignore
        s.cost_centers = [  # type: ignore
            {"cost_center_id": 1, "center_code": "CC-01", "center_name": "الإدارة العامة", "parent_center_id": None, "branch_id": 1, "is_active": True},
            {"cost_center_id": 2, "center_code": "CC-02", "center_name": "المبيعات والتسويق", "parent_center_id": None, "branch_id": 1, "is_active": True},
            {"cost_center_id": 3, "center_code": "CC-03", "center_name": "المستودعات واللوجستيات", "parent_center_id": None, "branch_id": 1, "is_active": True},
        ]

    # ---------------- TREE PATH HELPER ----------------
    @staticmethod
    def _build_path(rows: List[Dict[str, Any]], id_k: str, name_k: str, parent_k: str, target_id: int, *, by_id=None) -> str:
        if by_id is None:
            by_id = {int(r[id_k]): r for r in rows}
        parts: List[str] = []
        cur = by_id.get(target_id)
        seen = set()
        while cur and int(cur[id_k]) not in seen:
            seen.add(int(cur[id_k]))
            parts.append(str(cur[name_k]))
            pid = cur.get(parent_k)
            cur = by_id.get(int(pid)) if pid is not None else None
        return " / ".join(reversed(parts))

    @staticmethod
    def _would_cycle(rows: List[Dict[str, Any]], id_k: str, parent_k: str, node_id: int, new_parent_id: Optional[int]) -> bool:
        if new_parent_id is None:
            return False
        if int(new_parent_id) == int(node_id):
            return True
        by_id = {int(r[id_k]): r for r in rows}
        cur = by_id.get(int(new_parent_id))
        seen = set()
        while cur and int(cur[id_k]) not in seen:
            cid = int(cur[id_k])
            if cid == int(node_id):
                return True
            seen.add(cid)
            pid = cur.get(parent_k)
            cur = by_id.get(int(pid)) if pid is not None else None
        return False

    # ==========================================================
    # 1. BRANCHES & STORE MAPPING
    # ==========================================================
    def list_branches(self) -> List[Dict[str, Any]]:
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            out = []
            for b in s.branches:  # type: ignore
                bid = int(b["branch_id"])
                sids = [sid for (x_bid, sid) in s.branch_stores if x_bid == bid]  # type: ignore
                out.append({**b, "store_ids": sids, "stores_count": len(sids)})
            return out

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT BranchId, BranchCode, BranchName, ISNULL(Address, N''), ISNULL(Phone, N''), IsMain, IsActive FROM dbo.Branches ORDER BY IsMain DESC, BranchCode;")
            branches = [
                {
                    "branch_id": int(r[0]), "branch_code": str(r[1]), "branch_name": str(r[2]),
                    "address": str(r[3]), "phone": str(r[4]), "is_main": bool(r[5]), "is_active": bool(r[6]),
                    "store_ids": [], "stores_count": 0,
                }
                for r in cur.fetchall()
            ]
            by_id = {b["branch_id"]: b for b in branches}
            cur.execute("SELECT BranchId, StoreId FROM dbo.BranchStores;")
            for r in cur.fetchall():
                b = by_id.get(int(r[0]))
                if b:
                    b["store_ids"].append(int(r[1]))
                    b["stores_count"] = len(b["store_ids"])
            return branches

    @catalog_write
    def save_branch(self, data: Dict[str, Any], actor_id: int, branch_id: Optional[int] = None) -> Dict[str, Any]:
        code = nvarchar(str(data.get("branch_code") or "").strip().upper(), 30)
        name = nvarchar(str(data.get("branch_name") or "").strip(), 150)
        if not name:
            raise ValueError("اسم الفرع إلزامي.")
        address = nvarchar(str(data.get("address") or "").strip(), 250)
        phone = nvarchar(str(data.get("phone") or "").strip(), 50)
        is_main = bool(data.get("is_main", False))
        is_active = bool(data.get("is_active", True))
        store_ids = [int(x) for x in (data.get("store_ids") or [])]

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            if branch_id is None:
                new_id = max((int(b["branch_id"]) for b in s.branches), default=0) + 1  # type: ignore
                if not code:
                    code = f"BR-{new_id:02d}"
                if any(b["branch_code"].lower() == code.lower() for b in s.branches):  # type: ignore
                    raise ValueError(f"كود الفرع ({code}) مستخدم مسبقاً.")
                if is_main:
                    for b in s.branches:  # type: ignore
                        b["is_main"] = False
                rec = {"branch_id": new_id, "branch_code": code, "branch_name": name, "address": address, "phone": phone, "is_main": is_main, "is_active": is_active}
                s.branches.append(rec)  # type: ignore
                if "store_ids" in data:
                    s.branch_stores = [p for p in s.branch_stores if p[0] != new_id] + [(new_id, sid) for sid in set(store_ids)]  # type: ignore
                self.store.write_audit_log("Branches", new_id, "ADD", f"إضافة فرع: {name} ({code})", actor_id)
                return {**rec, "store_ids": list(set(store_ids))}
            rec = next((b for b in s.branches if int(b["branch_id"]) == int(branch_id)), None)  # type: ignore
            if not rec:
                raise KeyError("الفرع غير موجود.")
            if code and any(b["branch_code"].lower() == code.lower() and int(b["branch_id"]) != int(branch_id) for b in s.branches):  # type: ignore
                raise ValueError(f"كود الفرع ({code}) مستخدم لفرع آخر.")
            if is_main:
                for b in s.branches:  # type: ignore
                    b["is_main"] = False
            if code:
                rec["branch_code"] = code
            rec["branch_name"] = name
            rec["address"] = address
            rec["phone"] = phone
            rec["is_main"] = is_main
            rec["is_active"] = is_active
            if "store_ids" in data:
                s.branch_stores = [p for p in s.branch_stores if p[0] != int(branch_id)] + [(int(branch_id), sid) for sid in set(store_ids)]  # type: ignore
            self.store.write_audit_log("Branches", int(branch_id), "EDIT", f"تعديل فرع: {name}", actor_id)
            return {**rec, "store_ids": [sid for (bid, sid) in s.branch_stores if bid == int(branch_id)]}  # type: ignore

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if branch_id is None:
                if not code:
                    cur.execute("SELECT ISNULL(MAX(BranchId), 0) + 1 FROM dbo.Branches WITH (UPDLOCK, HOLDLOCK);")
                    code = f"BR-{int(cur.fetchone()[0]):02d}"
                if is_main:
                    cur.execute("UPDATE dbo.Branches SET IsMain = 0;")
                cur.execute(
                    "INSERT INTO dbo.Branches (BranchCode, BranchName, Address, Phone, IsMain, IsActive) OUTPUT INSERTED.BranchId VALUES (?, ?, ?, ?, ?, ?);",
                    (code, name, address, phone, 1 if is_main else 0, 1 if is_active else 0),
                )
                new_id = int(cur.fetchone()[0])
                for sid in set(store_ids):
                    cur.execute("INSERT INTO dbo.BranchStores (BranchId, StoreId) VALUES (?, ?);", (new_id, sid))
                finish_sql_cursor(cur)
                self.store.write_audit_log("Branches", new_id, "ADD", f"إضافة فرع: {name} ({code})", actor_id)
                return {"branch_id": new_id, "branch_code": code, "branch_name": name, "store_ids": list(set(store_ids))}
            if is_main:
                cur.execute("UPDATE dbo.Branches SET IsMain = 0 WHERE BranchId <> ?;", (int(branch_id),))
            cur.execute(
                "UPDATE dbo.Branches SET BranchCode = CASE WHEN ? <> N'' THEN ? ELSE BranchCode END, BranchName=?, Address=?, Phone=?, IsMain=?, IsActive=? WHERE BranchId=?;",
                (code, code, name, address, phone, 1 if is_main else 0, 1 if is_active else 0, int(branch_id)),
            )
            if cur.rowcount == 0:
                raise KeyError("الفرع غير موجود.")
            if "store_ids" in data:
                cur.execute("DELETE FROM dbo.BranchStores WHERE BranchId = ?;", (int(branch_id),))
                for sid in set(store_ids):
                    cur.execute("INSERT INTO dbo.BranchStores (BranchId, StoreId) VALUES (?, ?);", (int(branch_id), sid))
            finish_sql_cursor(cur)
            self.store.write_audit_log("Branches", int(branch_id), "EDIT", f"تعديل فرع: {name}", actor_id)
            return {"branch_id": int(branch_id), "branch_name": name, "store_ids": list(set(store_ids))}

    # ==========================================================
    # 2. CURRENCIES & INTRADAY MINUTE-LEVEL EXCHANGE RATES (v18.0 P1)
    # ==========================================================
    @staticmethod
    def _normalize_effective_at(rdate: str, effective_at: Optional[str] = None) -> str:
        """Normalize an ISO timestamp (YYYY-MM-DD HH:MM:SS) for minute/second precision."""
        raw = str(effective_at or "").strip().replace("T", " ")
        if raw:
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
                try:
                    parsed = dt.datetime.strptime(raw[:19], fmt)
                    if fmt == "%Y-%m-%d":
                        parsed = parsed.replace(hour=23, minute=59, second=59)
                    return parsed.strftime("%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue
            raise ValueError("صيغة توقيت سعر الصرف غير صالحة (المطلوب YYYY-MM-DD HH:MM:SS).")
        today = dt.date.today().isoformat()
        if rdate == today:
            return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return f"{rdate} 23:59:59"

    @staticmethod
    def _parse_optional_bounds(data: Dict[str, Any]) -> Dict[str, Optional[float]]:
        def _opt_pos(key: str, label: str) -> Optional[float]:
            val = data.get(key)
            if val is None or str(val).strip() == "":
                return None
            num = float(validate_finite_number(val, label, strictly_positive=True) or 0.0)
            return round(num, 6)

        min_r = _opt_pos("min_rate", "الحد الأدنى لسعر الصرف")
        max_r = _opt_pos("max_rate", "الحد الأعلى لسعر الصرف")
        dev_pct = _opt_pos("max_deviation_pct", "نسبة التغير القصوى المسموحة (%)")
        if min_r is not None and max_r is not None and max_r < min_r:
            raise ValueError("الحد الأعلى لسعر الصرف يجب أن يكون أكبر من أو يساوي الحد الأدنى.")
        if dev_pct is not None and dev_pct > 100.0:
            raise ValueError("نسبة التغير القصوى المسموحة يجب أن تكون بين 0.01% و 100%.")
        return {"min_rate": min_r, "max_rate": max_r, "max_deviation_pct": dev_pct}

    @staticmethod
    def _validate_rate_guard(
        currency_code: str,
        rate_val: float,
        min_rate: Optional[float],
        max_rate: Optional[float],
        max_deviation_pct: Optional[float],
        previous_rate: Optional[float],
        force_override: bool = False,
    ) -> None:
        """Enforce currency Min/Max bounds & deviation ceiling unless explicitly overridden."""
        if force_override:
            return
        if min_rate is not None and rate_val < float(min_rate):
            raise ValueError(
                f"سعر الصرف المُدخل ({rate_val:,.4f}) لعملة {currency_code} أقل من الحد الأدنى المسموح ({float(min_rate):,.4f})."
            )
        if max_rate is not None and rate_val > float(max_rate):
            raise ValueError(
                f"سعر الصرف المُدخل ({rate_val:,.4f}) لعملة {currency_code} أعلى من الحد الأقصى المسموح ({float(max_rate):,.4f})."
            )
        if max_deviation_pct is not None and previous_rate and float(previous_rate) > 0:
            prev = float(previous_rate)
            diff_pct = abs(rate_val - prev) / prev * 100.0
            if diff_pct > float(max_deviation_pct):
                raise ValueError(
                    f"تغير سعر صرف {currency_code} بنسبة {diff_pct:.2f}% يتجاوز الحد الأقصى المسموح ({float(max_deviation_pct):.2f}%) مقارنة بآخر سعر ({prev:,.4f})."
                )

    def list_currencies(self) -> List[Dict[str, Any]]:
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            latest_by_cur: Dict[int, Dict[str, Any]] = {}
            for r in sorted(
                s.exchange_rates,  # type: ignore
                key=lambda x: (str(x.get("effective_at") or f"{x['rate_date']} 00:00:00"), int(x["rate_id"])),
            ):
                latest_by_cur[int(r["currency_id"])] = r
            out: List[Dict[str, Any]] = []
            for c in s.currencies:  # type: ignore
                cid = int(c["currency_id"])
                lr = latest_by_cur.get(cid)
                is_base = bool(c["is_base"])
                mid = 1.0 if is_base else float(lr["exchange_rate"]) if lr else 1.0
                buy = 1.0 if is_base else float(lr.get("buy_rate") or mid) if lr else mid
                sell = 1.0 if is_base else float(lr.get("sell_rate") or mid) if lr else mid
                eff_at = "" if is_base else str(lr.get("effective_at") or f"{lr['rate_date']} 00:00:00") if lr else ""
                out.append(
                    {
                        **c,
                        "min_rate": c.get("min_rate"),
                        "max_rate": c.get("max_rate"),
                        "max_deviation_pct": c.get("max_deviation_pct"),
                        "latest_rate": mid,
                        "latest_buy_rate": buy,
                        "latest_sell_rate": sell,
                        "latest_effective_at": eff_at,
                        "latest_rate_source": "" if is_base else str(lr.get("rate_source") or "MANUAL") if lr else "",
                    }
                )
            return out

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT C.CurrencyId, C.CurrencyCode, C.CurrencyName, C.Symbol, C.DecimalPlaces, C.IsBase, C.IsActive,
                       C.MinRate, C.MaxRate, C.MaxDeviationPct,
                       ISNULL(LR.ExchangeRate, 1.0),
                       ISNULL(LR.BuyRate, ISNULL(LR.ExchangeRate, 1.0)),
                       ISNULL(LR.SellRate, ISNULL(LR.ExchangeRate, 1.0)),
                       ISNULL(CONVERT(NVARCHAR(19), LR.EffectiveAt, 120), N''),
                       ISNULL(LR.RateSource, N'')
                FROM dbo.Currencies C
                OUTER APPLY (
                    SELECT TOP 1 ER.ExchangeRate, ER.BuyRate, ER.SellRate, ER.EffectiveAt, ER.RateSource
                    FROM dbo.ExchangeRates ER
                    WHERE ER.CurrencyId = C.CurrencyId
                    ORDER BY ER.EffectiveAt DESC, ER.RateId DESC
                ) LR
                ORDER BY C.IsBase DESC, C.CurrencyCode;
                """
            )
            return [
                {
                    "currency_id": int(r[0]),
                    "currency_code": str(r[1]),
                    "currency_name": str(r[2]),
                    "symbol": str(r[3]),
                    "decimal_places": int(r[4]),
                    "is_base": bool(r[5]),
                    "is_active": bool(r[6]),
                    "min_rate": float(r[7]) if r[7] is not None else None,
                    "max_rate": float(r[8]) if r[8] is not None else None,
                    "max_deviation_pct": float(r[9]) if r[9] is not None else None,
                    "latest_rate": 1.0 if bool(r[5]) else float(r[10]),
                    "latest_buy_rate": 1.0 if bool(r[5]) else float(r[11]),
                    "latest_sell_rate": 1.0 if bool(r[5]) else float(r[12]),
                    "latest_effective_at": "" if bool(r[5]) else str(r[13]),
                    "latest_rate_source": "" if bool(r[5]) else str(r[14]),
                }
                for r in cur.fetchall()
            ]

    @catalog_write
    def save_currency(self, data: Dict[str, Any], actor_id: int, currency_id: Optional[int] = None) -> Dict[str, Any]:
        code = nvarchar(str(data.get("currency_code") or "").strip().upper(), 12)
        name = nvarchar(str(data.get("currency_name") or "").strip(), 100)
        symbol = nvarchar(str(data.get("symbol") or "").strip(), 16)
        dec = int(data.get("decimal_places", 2))
        is_active = bool(data.get("is_active", True))
        if not code or len(code) > 12:
            raise ValueError("رمز العملة إلزامي (حتى 12 حرفاً، مثل YER أو SAR أو USD).")
        if not name:
            raise ValueError("اسم العملة إلزامي.")
        if dec < 0 or dec > 4:
            raise ValueError("عدد الخانات العشرية يجب أن يكون بين 0 و4.")
        bounds = self._parse_optional_bounds(data)

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            if currency_id is None:
                if any(c["currency_code"].lower() == code.lower() for c in s.currencies):  # type: ignore
                    raise ValueError(f"رمز العملة ({code}) موجود مسبقاً.")
                new_id = max((int(c["currency_id"]) for c in s.currencies), default=0) + 1  # type: ignore
                rec = {
                    "currency_id": new_id,
                    "currency_code": code,
                    "currency_name": name,
                    "symbol": symbol,
                    "decimal_places": dec,
                    "is_base": False,
                    "is_active": is_active,
                    **bounds,
                }
                s.currencies.append(rec)  # type: ignore
                self.store.write_audit_log("Currencies", new_id, "ADD", f"إضافة عملة: {name} ({code})", actor_id)
                return rec
            rec = next((c for c in s.currencies if int(c["currency_id"]) == int(currency_id)), None)  # type: ignore
            if not rec:
                raise KeyError("العملة غير موجودة.")
            if rec["is_base"] and not is_active:
                raise ValueError("لا يمكن تعطيل العملة الأساسية (المحلية) للنظام.")
            rec["currency_code"] = code
            rec["currency_name"] = name
            rec["symbol"] = symbol
            rec["decimal_places"] = dec
            rec["is_active"] = is_active
            if "min_rate" in data:
                rec["min_rate"] = bounds["min_rate"]
            if "max_rate" in data:
                rec["max_rate"] = bounds["max_rate"]
            if "max_deviation_pct" in data:
                rec["max_deviation_pct"] = bounds["max_deviation_pct"]
            self.store.write_audit_log("Currencies", int(currency_id), "EDIT", f"تعديل عملة: {name} ({code})", actor_id)
            return rec

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if currency_id is None:
                cur.execute(
                    """
                    INSERT INTO dbo.Currencies (CurrencyCode, CurrencyName, Symbol, DecimalPlaces, IsBase, IsActive, MinRate, MaxRate, MaxDeviationPct)
                    OUTPUT INSERTED.CurrencyId
                    VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?);
                    """,
                    (code, name, symbol, dec, 1 if is_active else 0, bounds["min_rate"], bounds["max_rate"], bounds["max_deviation_pct"]),
                )
                new_id = int(cur.fetchone()[0])
                finish_sql_cursor(cur)
                self.store.write_audit_log("Currencies", new_id, "ADD", f"إضافة عملة: {name} ({code})", actor_id)
                return {"currency_id": new_id, "currency_code": code, "currency_name": name, **bounds}
            cur.execute("SELECT IsBase FROM dbo.Currencies WHERE CurrencyId = ?;", (int(currency_id),))
            row = cur.fetchone()
            if not row:
                raise KeyError("العملة غير موجودة.")
            if bool(row[0]) and not is_active:
                raise ValueError("لا يمكن تعطيل العملة الأساسية (المحلية) للنظام.")
            cur.execute(
                """
                UPDATE dbo.Currencies
                SET CurrencyCode=?, CurrencyName=?, Symbol=?, DecimalPlaces=?, IsActive=?,
                    MinRate=?, MaxRate=?, MaxDeviationPct=?
                WHERE CurrencyId=?;
                """,
                (code, name, symbol, dec, 1 if is_active else 0, bounds["min_rate"], bounds["max_rate"], bounds["max_deviation_pct"], int(currency_id)),
            )
            finish_sql_cursor(cur)
            self.store.write_audit_log("Currencies", int(currency_id), "EDIT", f"تعديل عملة: {name} ({code})", actor_id)
            return {"currency_id": int(currency_id), "currency_code": code, "currency_name": name, **bounds}

    @financial_operation
    def set_base_currency(self, currency_id: int, actor_id: int) -> Dict[str, Any]:
        """Allow user to freely choose Base Currency (locks once posted journals exist in Phase 2)."""
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            if getattr(s, "journal_headers", []):
                raise ValueError("لا يمكن تغيير العملة الأساسية بعد ترحيل قيود محاسبية في النظام.")
            target = next((c for c in s.currencies if int(c["currency_id"]) == int(currency_id)), None)  # type: ignore
            if not target:
                raise KeyError("العملة غير موجودة.")
            for c in s.currencies:  # type: ignore
                c["is_base"] = int(c["currency_id"]) == int(currency_id)
                c.update(min_rate=None, max_rate=None, max_deviation_pct=None)
            target["is_active"] = True
            self.store.write_audit_log("Currencies", int(currency_id), "EDIT", f"تعيين العملة الأساسية: {target['currency_code']}", actor_id)
            return target

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT CurrencyCode FROM dbo.Currencies WHERE CurrencyId = ?;", (int(currency_id),))
            r = cur.fetchone()
            if not r:
                raise KeyError("العملة غير موجودة.")
            cur.execute("SELECT TOP 1 JournalId FROM dbo.JournalHeaders")
            if cur.fetchone():
                raise ValueError("لا يمكن تغيير العملة الأساسية بعد ترحيل قيود محاسبية في النظام.")
            cur.execute("UPDATE dbo.Currencies SET IsBase = 0, MinRate=NULL, MaxRate=NULL, MaxDeviationPct=NULL;")
            cur.execute("UPDATE dbo.Currencies SET IsBase = 1, IsActive = 1, MinRate=NULL, MaxRate=NULL, MaxDeviationPct=NULL WHERE CurrencyId = ?;", (int(currency_id),))
            conn.commit()
            self.store.write_audit_log("Currencies", int(currency_id), "EDIT", f"تعيين العملة الأساسية: {r[0]}", actor_id)
            return {"currency_id": int(currency_id), "currency_code": str(r[0]), "is_base": True}

    def list_exchange_rates(self, currency_id: Optional[int] = None) -> List[Dict[str, Any]]:
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            cmap = {int(c["currency_id"]): c for c in s.currencies}  # type: ignore
            rows = [r for r in s.exchange_rates if currency_id is None or int(r["currency_id"]) == int(currency_id)]  # type: ignore
            rows.sort(
                key=lambda x: (str(x.get("effective_at") or f"{x['rate_date']} 00:00:00"), int(x["rate_id"])),
                reverse=True,
            )
            return [
                {
                    **r,
                    "effective_at": str(r.get("effective_at") or f"{r['rate_date']} 00:00:00"),
                    "buy_rate": float(r.get("buy_rate") or r["exchange_rate"]),
                    "sell_rate": float(r.get("sell_rate") or r["exchange_rate"]),
                    "rate_source": str(r.get("rate_source") or "MANUAL"),
                    "currency_code": cmap.get(int(r["currency_id"]), {}).get("currency_code", ""),
                    "currency_name": cmap.get(int(r["currency_id"]), {}).get("currency_name", ""),
                }
                for r in rows
            ]

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT ER.RateId, ER.CurrencyId, C.CurrencyCode, C.CurrencyName,
                       CONVERT(NVARCHAR(10), ER.RateDate, 23),
                       CONVERT(NVARCHAR(19), ER.EffectiveAt, 120),
                       ER.ExchangeRate,
                       ISNULL(ER.BuyRate, ER.ExchangeRate),
                       ISNULL(ER.SellRate, ER.ExchangeRate),
                       ISNULL(ER.RateSource, N'MANUAL'),
                       ISNULL(ER.Notes, N'')
                FROM dbo.ExchangeRates ER
                INNER JOIN dbo.Currencies C ON C.CurrencyId = ER.CurrencyId
                WHERE (? IS NULL OR ER.CurrencyId = ?)
                ORDER BY ER.EffectiveAt DESC, ER.RateId DESC;
                """,
                (currency_id, currency_id),
            )
            return [
                {
                    "rate_id": int(r[0]),
                    "currency_id": int(r[1]),
                    "currency_code": str(r[2]),
                    "currency_name": str(r[3]),
                    "rate_date": str(r[4]),
                    "effective_at": str(r[5]),
                    "exchange_rate": float(r[6]),
                    "buy_rate": float(r[7]),
                    "sell_rate": float(r[8]),
                    "rate_source": str(r[9]),
                    "notes": str(r[10]),
                }
                for r in cur.fetchall()
            ]

    @catalog_write
    def add_exchange_rate(
        self,
        currency_id: int,
        rate_date: str,
        exchange_rate: float,
        notes: str,
        actor_id: int,
        effective_at: Optional[str] = None,
        buy_rate: Optional[float] = None,
        sell_rate: Optional[float] = None,
        rate_source: str = "MANUAL",
        force_override: bool = False,
    ) -> Dict[str, Any]:
        """Append-only intraday exchange rate entry with Min/Max/Deviation safety guard."""
        rdate = validate_iso_date(rate_date, "تاريخ سعر الصرف", required=True)
        rate_val = positive_amount(exchange_rate, 6)
        buy_val = (
            positive_amount(buy_rate, 6)
            if buy_rate is not None and str(buy_rate).strip() != ""
            else rate_val
        )
        sell_val = (
            positive_amount(sell_rate, 6)
            if sell_rate is not None and str(sell_rate).strip() != ""
            else rate_val
        )
        eff_ts = self._normalize_effective_at(rdate, effective_at)
        src_clean = nvarchar(str(rate_source or "MANUAL").upper(), 40) or "MANUAL"
        if force_override:
            src_clean = "OVERRIDE"
        clean_notes = nvarchar(notes or "", 250)

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            cur_obj = next((c for c in s.currencies if int(c["currency_id"]) == int(currency_id)), None)  # type: ignore
            if not cur_obj:
                raise KeyError("العملة غير موجودة.")
            if cur_obj["is_base"]:
                raise ValueError("سعر صرف العملة الأساسية ثابت دائماً بقيمة 1.")
            prev_rates = self.list_exchange_rates(currency_id)
            prev_val = float(prev_rates[0]["exchange_rate"]) if prev_rates else None
            self._validate_rate_guard(
                str(cur_obj["currency_code"]),
                rate_val,
                cur_obj.get("min_rate"),
                cur_obj.get("max_rate"),
                cur_obj.get("max_deviation_pct"),
                prev_val,
                force_override=force_override,
            )
            new_id = max((int(r["rate_id"]) for r in s.exchange_rates), default=0) + 1  # type: ignore
            rec = {
                "rate_id": new_id,
                "currency_id": int(currency_id),
                "currency_code": str(cur_obj["currency_code"]),
                "currency_name": str(cur_obj["currency_name"]),
                "rate_date": rdate,
                "effective_at": eff_ts,
                "exchange_rate": rate_val,
                "buy_rate": buy_val,
                "sell_rate": sell_val,
                "rate_source": src_clean,
                "notes": clean_notes,
                "created_by": actor_id,
            }
            s.exchange_rates.append(rec)  # type: ignore
            self.store.write_audit_log(
                "ExchangeRates",
                new_id,
                "ADD",
                f"تسجيل سعر صرف {cur_obj['currency_code']} = {rate_val} (شراء {buy_val} / بيع {sell_val}) [{src_clean}] توقيت {eff_ts}",
                actor_id,
            )
            return rec

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT CurrencyCode, CurrencyName, IsBase, MinRate, MaxRate, MaxDeviationPct FROM dbo.Currencies WHERE CurrencyId = ?;",
                (int(currency_id),),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError("العملة غير موجودة.")
            if bool(row[2]):
                raise ValueError("سعر صرف العملة الأساسية ثابت دائماً بقيمة 1.")
            cur.execute(
                "SELECT TOP 1 ExchangeRate FROM dbo.ExchangeRates WHERE CurrencyId = ? ORDER BY EffectiveAt DESC, RateId DESC;",
                (int(currency_id),),
            )
            prow = cur.fetchone()
            prev_val = float(prow[0]) if prow else None
            self._validate_rate_guard(
                str(row[0]),
                rate_val,
                float(row[3]) if row[3] is not None else None,
                float(row[4]) if row[4] is not None else None,
                float(row[5]) if row[5] is not None else None,
                prev_val,
                force_override=force_override,
            )
            cur.execute(
                """
                INSERT INTO dbo.ExchangeRates (CurrencyId, RateDate, EffectiveAt, ExchangeRate, BuyRate, SellRate, RateSource, Notes, CreatedBy)
                OUTPUT INSERTED.RateId
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (int(currency_id), rdate, eff_ts, rate_val, buy_val, sell_val, src_clean, clean_notes, actor_id),
            )
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
            self.store.write_audit_log(
                "ExchangeRates",
                new_id,
                "ADD",
                f"تسجيل سعر صرف {row[0]} = {rate_val} (شراء {buy_val} / بيع {sell_val}) [{src_clean}] توقيت {eff_ts}",
                actor_id,
            )
            return {
                "rate_id": new_id,
                "currency_id": int(currency_id),
                "currency_code": str(row[0]),
                "currency_name": str(row[1]),
                "rate_date": rdate,
                "effective_at": eff_ts,
                "exchange_rate": rate_val,
                "buy_rate": buy_val,
                "sell_rate": sell_val,
                "rate_source": src_clean,
                "notes": clean_notes,
            }

    def quick_update_exchange_rate(
        self,
        currency_id: int,
        exchange_rate: float,
        actor_id: int,
        buy_rate: Optional[float] = None,
        sell_rate: Optional[float] = None,
        notes: str = "",
        rate_source: str = "QUICK_TICKER",
        force_override: bool = False,
    ) -> Dict[str, Any]:
        """Instant 3-second intraday rate update from Topbar Live FX Ticker or inline invoice."""
        now = dt.datetime.now()
        return self.add_exchange_rate(
            currency_id=currency_id,
            rate_date=now.date().isoformat(),
            exchange_rate=exchange_rate,
            notes=notes or "تحديث صرف لحظي",
            actor_id=actor_id,
            effective_at=now.strftime("%Y-%m-%d %H:%M:%S"),
            buy_rate=buy_rate,
            sell_rate=sell_rate,
            rate_source=rate_source,
            force_override=force_override,
        )

    def get_live_fx_ticker(self) -> Dict[str, Any]:
        """Return base currency and active foreign currencies with latest minute-level rates."""
        curs = self.list_currencies()
        base = next((c for c in curs if c["is_base"]), None)
        foreign = [c for c in curs if not c["is_base"] and c.get("is_active", True)]
        return {
            "base_currency": base,
            "rates": foreign,
            "server_time": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    def get_effective_rate(
        self,
        currency_id: int,
        on_date: str,
        at_datetime: Optional[str] = None,
        rate_type: str = "MID",
    ) -> float:
        """Resolve exact effective exchange rate by minute/second timestamp (or end of date)."""
        rdate = validate_iso_date(on_date, "التاريخ")
        cutoff = self._normalize_effective_at(rdate, at_datetime)
        if cutoff[:10] != rdate:
            raise ValueError("وقت السعر لا يطابق تاريخ المستند.")
        rtype = str(rate_type or "MID").strip().upper()
        curs = self.list_currencies()
        c = next((x for x in curs if int(x["currency_id"]) == int(currency_id)), None)
        if not c:
            raise KeyError("العملة غير موجودة.")
        if c["is_base"]:
            return 1.0
        if rtype not in ("MID", "BUY", "SELL"):
            raise ValueError("نوع سعر الصرف غير صالح.")
        if not self.is_demo:
            with self.store._connect() as conn:
                cur = conn.cursor()
                cur.execute("""SELECT TOP 1 ExchangeRate, ISNULL(BuyRate,ExchangeRate), ISNULL(SellRate,ExchangeRate)
                    FROM dbo.ExchangeRates WHERE CurrencyId=? AND EffectiveAt<=?
                    ORDER BY EffectiveAt DESC, RateId DESC""", (currency_id, cutoff))
                row = cur.fetchone()
                if row:
                    return legacy_exact_number(row[{"MID":0,"BUY":1,"SELL":2}[rtype]], 6)
            raise ValueError("لا يوجد سعر صرف معتمد في تاريخ ووقت المستند.")
        rates = [
            r for r in self.list_exchange_rates(currency_id)
            if str(r.get("effective_at") or f"{r['rate_date']} 00:00:00") <= cutoff
        ]
        if rates:
            top = rates[0]
            if rtype == "BUY":
                return float(top.get("buy_rate") or top["exchange_rate"])
            if rtype == "SELL":
                return float(top.get("sell_rate") or top["exchange_rate"])
            return float(top["exchange_rate"])
        raise ValueError("لا يوجد سعر صرف معتمد في تاريخ ووقت المستند.")

    # ==========================================================
    # 3. FISCAL YEARS & 12 MONTHLY PERIODS
    # ==========================================================
    def list_fiscal_years(self) -> List[Dict[str, Any]]:
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            out = []
            for fy in sorted(s.fiscal_years, key=lambda x: x["start_date"], reverse=True):  # type: ignore
                fid = int(fy["fiscal_year_id"])
                periods = sorted(
                    [
                        {
                            **p,
                            "period_status": str(p.get("period_status") or ("HARD_CLOSE" if p.get("is_closed") else "OPEN")),
                            "status_reason": str(p.get("status_reason") or ""),
                        }
                        for p in s.fiscal_periods if int(p["fiscal_year_id"]) == fid  # type: ignore
                    ],
                    key=lambda x: int(x["period_no"]),
                )
                out.append({**fy, "periods": periods})
            return out

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT FiscalYearId, YearCode, YearName, CONVERT(NVARCHAR(10), StartDate, 23), CONVERT(NVARCHAR(10), EndDate, 23), IsClosed FROM dbo.FiscalYears ORDER BY StartDate DESC;"
            )
            years = [
                {
                    "fiscal_year_id": int(r[0]), "year_code": str(r[1]), "year_name": str(r[2]),
                    "start_date": str(r[3]), "end_date": str(r[4]), "is_closed": bool(r[5]), "periods": [],
                }
                for r in cur.fetchall()
            ]
            by_id = {y["fiscal_year_id"]: y for y in years}
            cur.execute(
                "SELECT PeriodId, FiscalYearId, PeriodNo, PeriodName, CONVERT(NVARCHAR(10), StartDate, 23), CONVERT(NVARCHAR(10), EndDate, 23), IsClosed, ISNULL(PeriodStatus, CASE WHEN IsClosed = 1 THEN N'HARD_CLOSE' ELSE N'OPEN' END), ISNULL(StatusReason, N'') FROM dbo.FiscalPeriods ORDER BY FiscalYearId, PeriodNo;"
            )
            for r in cur.fetchall():
                y = by_id.get(int(r[1]))
                if y:
                    pstat = str(r[7] or ("HARD_CLOSE" if bool(r[6]) else "OPEN")).upper()
                    y["periods"].append({
                        "period_id": int(r[0]), "fiscal_year_id": int(r[1]), "period_no": int(r[2]),
                        "period_name": str(r[3]), "start_date": str(r[4]), "end_date": str(r[5]),
                        "is_closed": bool(r[6]) or pstat in ("SOFT_CLOSE", "HARD_CLOSE"),
                        "period_status": pstat,
                        "status_reason": str(r[8] or ""),
                    })
            return years

    @catalog_write
    def create_fiscal_year(self, year_code: str, year_name: str, start_date: str, end_date: str, actor_id: int) -> Dict[str, Any]:
        ycode = nvarchar(str(year_code or "").strip().upper(), 20)
        yname = nvarchar(year_name, 100)
        sdate = validate_iso_date(start_date, "تاريخ البداية", required=True)
        edate = validate_iso_date(end_date, "تاريخ النهاية", required=True)
        if not ycode or not yname:
            raise ValueError("كود واسم السنة المالية إلزاميان.")
        if edate < sdate:
            raise ValueError("تاريخ نهاية السنة المالية يجب أن يكون بعد تاريخ البداية.")

        existing = self.list_fiscal_years()
        for ex in existing:
            if ex["year_code"].lower() == ycode.lower():
                raise ValueError(f"كود السنة المالية ({ycode}) مستخدم مسبقاً.")
            if not (edate < ex["start_date"] or sdate > ex["end_date"]):
                raise ValueError(f"تواريخ السنة المالية تتداخل مع السنة القائمة ({ex['year_name']}).")

        # Generate 12 monthly periods starting from start_date's month
        sd = dt.date.fromisoformat(sdate)
        ed = dt.date.fromisoformat(edate)
        periods_spec: List[Dict[str, Any]] = []
        cur_y, cur_m = sd.year, sd.month
        for pno in range(1, 13):
            p_start = dt.date(cur_y, cur_m, 1) if pno > 1 else sd
            last_day = calendar.monthrange(cur_y, cur_m)[1]
            p_end = dt.date(cur_y, cur_m, last_day)
            if pno == 12 or p_end > ed:
                p_end = ed
            if p_end < p_start:
                raise ValueError("المدى المحدد لا يغطي الفترات المالية الاثنتي عشرة.")
            periods_spec.append({
                "period_no": pno,
                "period_name": f"{MONTH_NAMES_AR[cur_m - 1]} {cur_y}",
                "start_date": p_start.isoformat(),
                "end_date": p_end.isoformat(),
            })
            cur_m += 1
            if cur_m > 12:
                cur_m = 1
                cur_y += 1

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            new_id = max((int(y["fiscal_year_id"]) for y in s.fiscal_years), default=0) + 1  # type: ignore
            fy = {"fiscal_year_id": new_id, "year_code": ycode, "year_name": yname, "start_date": sdate, "end_date": edate, "is_closed": False}
            s.fiscal_years.append(fy)  # type: ignore
            next_pid = max((int(p["period_id"]) for p in s.fiscal_periods), default=0) + 1  # type: ignore
            created_periods = []
            for idx, ps in enumerate(periods_spec):
                pr = {"period_id": next_pid + idx, "fiscal_year_id": new_id, **ps, "is_closed": False}
                s.fiscal_periods.append(pr)  # type: ignore
                created_periods.append(pr)
            self.store.write_audit_log("FiscalYears", new_id, "ADD", f"إنشاء سنة مالية: {yname} ({ycode}) مع 12 فترة", actor_id)
            return {**fy, "periods": created_periods}

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO dbo.FiscalYears (YearCode, YearName, StartDate, EndDate, IsClosed) OUTPUT INSERTED.FiscalYearId VALUES (?, ?, ?, ?, 0);",
                (ycode, yname, sdate, edate),
            )
            new_id = int(cur.fetchone()[0])
            for ps in periods_spec:
                cur.execute(
                    "INSERT INTO dbo.FiscalPeriods (FiscalYearId, PeriodNo, PeriodName, StartDate, EndDate, IsClosed) VALUES (?, ?, ?, ?, ?, 0);",
                    (new_id, ps["period_no"], ps["period_name"], ps["start_date"], ps["end_date"]),
                )
            finish_sql_cursor(cur)
            self.store.write_audit_log("FiscalYears", new_id, "ADD", f"إنشاء سنة مالية: {yname} ({ycode}) مع 12 فترة", actor_id)
            return next(y for y in self.list_fiscal_years() if y["fiscal_year_id"] == new_id)

    @financial_operation
    def set_period_status(self, period_id: int, period_status: str, actor_id: int, reason: str = "") -> Dict[str, Any]:
        """COSO 3-State Fiscal Period Governance: OPEN | SOFT_CLOSE | HARD_CLOSE (irreversible)."""
        st = str(period_status or "").strip().upper()
        if st not in ("OPEN", "SOFT_CLOSE", "HARD_CLOSE"):
            raise ValueError("حالة الفترة المحاسبية يجب أن تكون OPEN أو SOFT_CLOSE أو HARD_CLOSE.")
        clean_reason = nvarchar(reason or "", 250)
        is_closed_flag = st in ("SOFT_CLOSE", "HARD_CLOSE")
        st_ar = {"OPEN": "مفتوحة (OPEN)", "SOFT_CLOSE": "إغلاق مؤقت (SOFT_CLOSE)", "HARD_CLOSE": "إغلاق نهائي (HARD_CLOSE)"}[st]

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            pr = next((p for p in s.fiscal_periods if int(p["period_id"]) == int(period_id)), None)  # type: ignore
            if not pr:
                raise KeyError("الفترة المحاسبية غير موجودة.")
            fy = next((y for y in s.fiscal_years if int(y["fiscal_year_id"]) == int(pr["fiscal_year_id"])), None)  # type: ignore
            cur_st = str(pr.get("period_status") or ("HARD_CLOSE" if pr.get("is_closed") else "OPEN")).upper()
            if fy and fy["is_closed"] and st != "HARD_CLOSE":
                raise ValueError("لا يمكن فتح فترة شهرية داخل سنة مالية مقفلة.")
            if cur_st == "HARD_CLOSE" and st != "HARD_CLOSE":
                raise ValueError("لا يمكن إعادة فتح فترة بعد الإغلاق النهائي (HARD_CLOSE)؛ استخدم الإغلاق المؤقت (SOFT_CLOSE) للتسويات المراجعة.")
            pr["period_status"] = st
            pr["is_closed"] = is_closed_flag
            pr["status_reason"] = clean_reason
            self.store.write_audit_log("FiscalPeriods", int(period_id), "EDIT", f"تغيير حالة الفترة ({pr['period_name']}) إلى {st_ar} {clean_reason}".strip(), actor_id)
            return dict(pr)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT P.PeriodName, Y.IsClosed, ISNULL(P.PeriodStatus, CASE WHEN P.IsClosed = 1 THEN N'HARD_CLOSE' ELSE N'OPEN' END) FROM dbo.FiscalPeriods P INNER JOIN dbo.FiscalYears Y ON Y.FiscalYearId = P.FiscalYearId WHERE P.PeriodId = ?;",
                (int(period_id),),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError("الفترة المحاسبية غير موجودة.")
            cur_st = str(row[2] or "OPEN").upper()
            if bool(row[1]) and st != "HARD_CLOSE":
                raise ValueError("لا يمكن فتح فترة شهرية داخل سنة مالية مقفلة.")
            if cur_st == "HARD_CLOSE" and st != "HARD_CLOSE":
                raise ValueError("لا يمكن إعادة فتح فترة بعد الإغلاق النهائي (HARD_CLOSE)؛ استخدم الإغلاق المؤقت (SOFT_CLOSE) للتسويات المراجعة.")
            cur.execute(
                "UPDATE dbo.FiscalPeriods SET IsClosed = ?, PeriodStatus = ?, StatusReason = ? WHERE PeriodId = ?;",
                (1 if is_closed_flag else 0, st, clean_reason, int(period_id)),
            )
            conn.commit()
            self.store.write_audit_log("FiscalPeriods", int(period_id), "EDIT", f"تغيير حالة الفترة ({row[0]}) إلى {st_ar} {clean_reason}".strip(), actor_id)
            return {
                "period_id": int(period_id), "period_name": str(row[0]),
                "is_closed": is_closed_flag, "period_status": st, "status_reason": clean_reason,
            }

    def toggle_period_closed(self, period_id: int, is_closed: bool, actor_id: int) -> Dict[str, Any]:
        """Backward-compatible toggle mapping closed=True to SOFT_CLOSE and closed=False to OPEN."""
        return self.set_period_status(period_id, "SOFT_CLOSE" if is_closed else "OPEN", actor_id)

    def get_posting_window(self) -> Dict[str, Optional[int]]:
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            pw = getattr(s, "posting_window", None) or {"allowed_backdate_days": None, "allowed_future_days": None}
            return {"allowed_backdate_days": pw.get("allowed_backdate_days"), "allowed_future_days": pw.get("allowed_future_days")}
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT AllowedBackdateDays, AllowedFutureDays FROM dbo.PostingWindowSettings WHERE SettingId = 1;")
            row = cur.fetchone()
            if not row:
                return {"allowed_backdate_days": None, "allowed_future_days": None}
            return {
                "allowed_backdate_days": int(row[0]) if row[0] is not None else None,
                "allowed_future_days": int(row[1]) if row[1] is not None else None,
            }

    @catalog_write
    def save_posting_window(
        self,
        allowed_backdate_days: Optional[int],
        allowed_future_days: Optional[int],
        actor_id: int,
    ) -> Dict[str, Optional[int]]:
        def _clean_days(v: Optional[int], label: str) -> Optional[int]:
            if v is None or str(v).strip() == "":
                return None
            iv = int(v)
            if iv < 0 or iv > 3650:
                raise ValueError(f"{label} يجب أن يكون بين 0 و 3650 يوماً.")
            return iv

        bd = _clean_days(allowed_backdate_days, "أيام الترحيل للخلف")
        fd = _clean_days(allowed_future_days, "أيام الترحيل للأمام")
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            s.posting_window = {"allowed_backdate_days": bd, "allowed_future_days": fd}  # type: ignore
            self.store.write_audit_log("PostingWindowSettings", 1, "EDIT", f"تحديث نافذة الترحيل: للخلف={bd} / للأمام={fd}", actor_id)
            return dict(s.posting_window)  # type: ignore

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                IF EXISTS (SELECT 1 FROM dbo.PostingWindowSettings WHERE SettingId = 1)
                    UPDATE dbo.PostingWindowSettings SET AllowedBackdateDays = ?, AllowedFutureDays = ?, UpdatedBy = ?, UpdatedAt = SYSDATETIME() WHERE SettingId = 1;
                ELSE
                    INSERT INTO dbo.PostingWindowSettings (SettingId, AllowedBackdateDays, AllowedFutureDays, UpdatedBy) VALUES (1, ?, ?, ?);
                """,
                (bd, fd, actor_id, bd, fd, actor_id),
            )
            finish_sql_cursor(cur)
        self.store.write_audit_log("PostingWindowSettings", 1, "EDIT", f"تحديث نافذة الترحيل: للخلف={bd} / للأمام={fd}", actor_id)
        return {"allowed_backdate_days": bd, "allowed_future_days": fd}

    # ==========================================================
    # 4. STANDARD 5-ROOT CHART OF ACCOUNTS
    # ==========================================================
    def list_accounts(self, search: str = "", root_type: str = "", include_inactive: bool = True) -> List[Dict[str, Any]]:
        if self.is_demo:
            rows = [dict(r) for r in self.store.chart_of_accounts]  # type: ignore
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT AccountId, AccountCode, AccountName, ParentAccountId, RootType, AccountNature,
                           IsPosting, CurrencyId, RequireCostCenter, IsSystem, IsActive, IsMonetary
                    FROM dbo.ChartOfAccounts
                    ORDER BY AccountCode;
                    """
                )
                rows = [
                    {
                        "account_id": int(r[0]), "account_code": str(r[1]), "account_name": str(r[2]),
                        "parent_account_id": int(r[3]) if r[3] is not None else None,
                        "root_type": str(r[4]), "account_nature": str(r[5]), "is_posting": bool(r[6]),
                        "currency_id": int(r[7]) if r[7] is not None else None,
                        "require_cost_center": bool(r[8]), "is_system": bool(r[9]), "is_active": bool(r[10]), "is_monetary": bool(r[11]),
                    }
                    for r in cur.fetchall()
                ]

        parent_ids = {int(r["parent_account_id"]) for r in rows if r.get("parent_account_id") is not None}
        q = (search or "").strip().lower()
        rt = (root_type or "").strip().upper()
        out = []
        by_id = {int(r["account_id"]): r for r in rows}
        for r in rows:
            if not include_inactive and not r["is_active"]:
                continue
            if rt and r["root_type"] != rt:
                continue
            r.setdefault("is_monetary", r["root_type"] in ("ASSET","LIABILITY") and not r["account_code"].startswith(("1105","12","13")))
            path = self._build_path(rows, "account_id", "account_name", "parent_account_id", int(r["account_id"]), by_id=by_id)
            if q and q not in r["account_code"].lower() and q not in r["account_name"].lower() and q not in path.lower():
                continue
            out.append({
                **r,
                "account_path": path,
                "root_type_ar": ROOT_TYPE_AR.get(r["root_type"], r["root_type"]),
                "is_leaf": int(r["account_id"]) not in parent_ids,
            })
        out.sort(key=lambda x: x["account_code"])
        return out

    @catalog_write
    def create_account(self, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        code = str(data.get("account_code") or "").strip()
        name = nvarchar(str(data.get("account_name") or "").strip(), 200)
        parent_id = data.get("parent_account_id")
        parent_id = int(parent_id) if parent_id not in (None, "", 0) else None
        is_posting = bool(data.get("is_posting", True))
        req_cc = bool(data.get("require_cost_center", False))
        currency_id = data.get("currency_id")
        currency_id = int(currency_id) if currency_id not in (None, "", 0) else None

        if not name:
            raise ValueError("اسم الحساب إلزامي.")

        all_accts = self.list_accounts(include_inactive=True)
        parent = next((a for a in all_accts if int(a["account_id"]) == parent_id), None) if parent_id else None
        if currency_id and not any(int(c["currency_id"]) == currency_id and c["is_active"] for c in self.list_currencies()):
            raise ValueError("عملة الحساب غير موجودة أو موقوفة.")
        if parent_id and (not parent or not parent["is_active"]):
            raise ValueError("الحساب الأب غير موجود.")

        root_type = str(data.get("root_type") or (parent["root_type"] if parent else "")).strip().upper()
        if root_type not in ROOT_TYPE_AR:
            raise ValueError("المجموعة الرئيسية غير صالحة (ASSET/LIABILITY/EQUITY/REVENUE/EXPENSE).")
        nature = str(data.get("account_nature") or DEFAULT_NATURE_BY_ROOT[root_type]).strip().upper()
        if nature not in ("DEBIT", "CREDIT"):
            raise ValueError("طبيعة الحساب يجب أن تكون DEBIT أو CREDIT.")

        if not code:
            if parent:
                siblings = [a for a in all_accts if a.get("parent_account_id") == parent_id]
                code = f"{parent['account_code']}{len(siblings) + 1:02d}"
            else:
                code = str(len(all_accts) + 1)

        code = nvarchar(code, 40)
        monetary = data.get("is_monetary")
        if monetary is None:
            monetary = root_type in ("ASSET","LIABILITY") and not code.startswith(("1105","12","13"))
        if any(a["account_code"].lower() == code.lower() for a in all_accts):
            raise ValueError(f"كود الحساب ({code}) مستخدم مسبقاً.")

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            new_id = max((int(a["account_id"]) for a in s.chart_of_accounts), default=0) + 1  # type: ignore
            if parent_id is not None:
                p_rec = next(a for a in s.chart_of_accounts if int(a["account_id"]) == parent_id)  # type: ignore
                p_rec["is_posting"] = False
            rec = {
                "account_id": new_id, "account_code": code, "account_name": name,
                "parent_account_id": parent_id, "root_type": root_type, "account_nature": nature,
                "is_posting": is_posting, "currency_id": currency_id, "require_cost_center": req_cc,
                "is_system": False, "is_active": True, "is_monetary": monetary,
            }
            s.chart_of_accounts.append(rec)  # type: ignore
            self.store.write_audit_log("ChartOfAccounts", new_id, "ADD", f"إضافة حساب: {code} - {name}", actor_id)
            return rec

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if parent_id is not None:
                cur.execute("UPDATE dbo.ChartOfAccounts SET IsPosting = 0 WHERE AccountId = ?;", (parent_id,))
            cur.execute(
                """
                INSERT INTO dbo.ChartOfAccounts
                (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, CurrencyId, RequireCostCenter, IsSystem, IsActive, IsMonetary)
                OUTPUT INSERTED.AccountId
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?);
                """,
                (code, name, parent_id, root_type, nature, 1 if is_posting else 0, currency_id, 1 if req_cc else 0, int(monetary)),
            )
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
            self.store.write_audit_log("ChartOfAccounts", new_id, "ADD", f"إضافة حساب: {code} - {name}", actor_id)
            return {"account_id": new_id, "account_code": code, "account_name": name}

    @catalog_write
    def update_account(self, account_id: int, data: Dict[str, Any], actor_id: int) -> None:
        all_accts = self.list_accounts(include_inactive=True)
        existing = next((a for a in all_accts if int(a["account_id"]) == int(account_id)), None)
        if not existing:
            raise KeyError("الحساب غير موجود.")

        name = nvarchar(str(data.get("account_name") or existing["account_name"]).strip(), 200)
        if not name:
            raise ValueError("اسم الحساب إلزامي.")
        parent_id = data.get("parent_account_id", existing["parent_account_id"])
        parent_id = int(parent_id) if parent_id not in (None, "", 0) else None
        if parent_id and parent_id != existing["parent_account_id"] and not any(
                int(a["account_id"]) == parent_id and a["is_active"] for a in all_accts):
            raise ValueError("الحساب الأب غير موجود أو موقوف.")
        if self._would_cycle(all_accts, "account_id", "parent_account_id", int(account_id), parent_id):
            raise ValueError("لا يمكن ربط الحساب بنفسه أو بأحد أبنائه (دورة شجرية ممنوعة).")

        is_posting = bool(data.get("is_posting", existing["is_posting"]))
        if is_posting and not existing["is_leaf"]:
            raise ValueError("لا يمكن جعل حساب تجميعي له أبناء قابلاً للترحيل المباشر.")
        req_cc = bool(data.get("require_cost_center", existing["require_cost_center"]))
        is_active = bool(data.get("is_active", existing["is_active"]))
        monetary = existing["is_monetary"] if data.get("is_monetary") is None else bool(data["is_monetary"])
        if existing["is_system"] and not is_active:
            raise ValueError("لا يمكن تعطيل حساب نظامي أساسي.")

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            rec = next(a for a in s.chart_of_accounts if int(a["account_id"]) == int(account_id))  # type: ignore
            rec["account_name"] = name
            rec["parent_account_id"] = parent_id
            rec["is_posting"] = is_posting
            rec["is_monetary"] = monetary
            rec["require_cost_center"] = req_cc
            rec["is_active"] = is_active
            if parent_id is not None:
                p_rec = next((a for a in s.chart_of_accounts if int(a["account_id"]) == parent_id), None)  # type: ignore
                if p_rec:
                    p_rec["is_posting"] = False
            self.store.write_audit_log("ChartOfAccounts", int(account_id), "EDIT", f"تعديل حساب: {rec['account_code']} - {name}", actor_id)
            return

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if parent_id is not None:
                cur.execute("UPDATE dbo.ChartOfAccounts SET IsPosting = 0 WHERE AccountId = ?;", (parent_id,))
            cur.execute(
                "UPDATE dbo.ChartOfAccounts SET AccountName=?, ParentAccountId=?, IsPosting=?, RequireCostCenter=?, IsActive=?, IsMonetary=? WHERE AccountId=?;",
                (name, parent_id, 1 if is_posting else 0, 1 if req_cc else 0, 1 if is_active else 0, int(monetary), int(account_id)),
            )
            finish_sql_cursor(cur)
            self.store.write_audit_log("ChartOfAccounts", int(account_id), "EDIT", f"تعديل حساب: {existing['account_code']} - {name}", actor_id)

    @catalog_write
    def delete_account(self, account_id: int, actor_id: int) -> None:
        all_accts = self.list_accounts(include_inactive=True)
        existing = next((a for a in all_accts if int(a["account_id"]) == int(account_id)), None)
        if not existing:
            raise KeyError("الحساب غير موجود.")
        if existing["is_system"]:
            raise ValueError("لا يمكن حذف حساب نظامي أساسي من الشجرة القياسية.")
        if not existing["is_leaf"]:
            raise ValueError("لا يمكن حذف حساب يحتوي على حسابات فرعية تحته.")

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            s.chart_of_accounts = [a for a in s.chart_of_accounts if int(a["account_id"]) != int(account_id)]  # type: ignore
            self.store.write_audit_log("ChartOfAccounts", int(account_id), "DELETE", f"حذف حساب: {existing['account_code']} - {existing['account_name']}", actor_id)
            return

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM dbo.ChartOfAccounts WHERE AccountId = ?;", (int(account_id),))
            finish_sql_cursor(cur)
            self.store.write_audit_log("ChartOfAccounts", int(account_id), "DELETE", f"حذف حساب: {existing['account_code']}", actor_id)

    # ==========================================================
    # 5. COST CENTERS
    # ==========================================================
    def list_cost_centers(self, search: str = "", include_inactive: bool = True) -> List[Dict[str, Any]]:
        branches_map = {b["branch_id"]: b["branch_name"] for b in self.list_branches()}
        if self.is_demo:
            rows = [dict(r) for r in self.store.cost_centers]  # type: ignore
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute("SELECT CostCenterId, CenterCode, CenterName, ParentCenterId, BranchId, IsActive FROM dbo.CostCenters ORDER BY CenterCode;")
                rows = [
                    {
                        "cost_center_id": int(r[0]), "center_code": str(r[1]), "center_name": str(r[2]),
                        "parent_center_id": int(r[3]) if r[3] is not None else None,
                        "branch_id": int(r[4]) if r[4] is not None else None,
                        "is_active": bool(r[5]),
                    }
                    for r in cur.fetchall()
                ]
        parent_ids = {int(r["parent_center_id"]) for r in rows if r.get("parent_center_id") is not None}
        q = (search or "").strip().lower()
        out = []
        by_id = {int(r["cost_center_id"]): r for r in rows}
        for r in rows:
            if not include_inactive and not r["is_active"]:
                continue
            path = self._build_path(rows, "cost_center_id", "center_name", "parent_center_id", int(r["cost_center_id"]), by_id=by_id)
            if q and q not in r["center_code"].lower() and q not in r["center_name"].lower() and q not in path.lower():
                continue
            out.append({
                **r,
                "center_path": path,
                "branch_name": branches_map.get(r["branch_id"], "—") if r.get("branch_id") else "عام (كل الفروع)",
                "is_leaf": int(r["cost_center_id"]) not in parent_ids,
            })
        return out

    @catalog_write
    def save_cost_center(self, data: Dict[str, Any], actor_id: int, cost_center_id: Optional[int] = None) -> Dict[str, Any]:
        code = nvarchar(str(data.get("center_code") or "").strip().upper(), 40)
        name = nvarchar(str(data.get("center_name") or "").strip(), 150)
        if not name:
            raise ValueError("اسم مركز التكلفة إلزامي.")
        parent_id = data.get("parent_center_id")
        parent_id = int(parent_id) if parent_id not in (None, "", 0) else None
        branch_id = data.get("branch_id")
        branch_id = int(branch_id) if branch_id not in (None, "", 0) else None
        is_active = bool(data.get("is_active", True))

        all_cc = self.list_cost_centers(include_inactive=True)
        current = next((c for c in all_cc if c["cost_center_id"] == cost_center_id), {})
        if code and any(c["center_code"].casefold() == code.casefold()
                        and c["cost_center_id"] != cost_center_id for c in all_cc):
            raise ValueError("كود مركز التكلفة مستخدم مسبقاً.")
        if parent_id and parent_id != current.get("parent_center_id") and not any(
                c["cost_center_id"] == parent_id and c["is_active"] for c in all_cc):
            raise ValueError("المركز الأب غير موجود أو موقوف.")
        if branch_id and branch_id != current.get("branch_id") and not any(
                b["branch_id"] == branch_id and b["is_active"] for b in self.list_branches()):
            raise ValueError("الفرع غير موجود أو موقوف.")
        if cost_center_id is not None and self._would_cycle(all_cc, "cost_center_id", "parent_center_id", int(cost_center_id), parent_id):
            raise ValueError("لا يمكن ربط مركز التكلفة بنفسه أو بأحد فروعه (دورة شجرية ممنوعة).")

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            if cost_center_id is None:
                new_id = max((int(c["cost_center_id"]) for c in s.cost_centers), default=0) + 1  # type: ignore
                if not code:
                    code = f"CC-{new_id:02d}"
                if any(c["center_code"].lower() == code.lower() for c in s.cost_centers):  # type: ignore
                    raise ValueError(f"كود مركز التكلفة ({code}) مستخدم مسبقاً.")
                rec = {"cost_center_id": new_id, "center_code": code, "center_name": name, "parent_center_id": parent_id, "branch_id": branch_id, "is_active": is_active}
                s.cost_centers.append(rec)  # type: ignore
                self.store.write_audit_log("CostCenters", new_id, "ADD", f"إضافة مركز تكلفة: {code} - {name}", actor_id)
                return rec
            rec = next((c for c in s.cost_centers if int(c["cost_center_id"]) == int(cost_center_id)), None)  # type: ignore
            if not rec:
                raise KeyError("مركز التكلفة غير موجود.")
            if code:
                rec["center_code"] = code
            rec["center_name"] = name
            rec["parent_center_id"] = parent_id
            rec["branch_id"] = branch_id
            rec["is_active"] = is_active
            self.store.write_audit_log("CostCenters", int(cost_center_id), "EDIT", f"تعديل مركز تكلفة: {name}", actor_id)
            return rec

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if cost_center_id is None:
                if not code:
                    cur.execute("SELECT ISNULL(MAX(CostCenterId), 0) + 1 FROM dbo.CostCenters WITH (UPDLOCK, HOLDLOCK);")
                    code = f"CC-{int(cur.fetchone()[0]):02d}"
                cur.execute(
                    "INSERT INTO dbo.CostCenters (CenterCode, CenterName, ParentCenterId, BranchId, IsActive) OUTPUT INSERTED.CostCenterId VALUES (?, ?, ?, ?, ?);",
                    (code, name, parent_id, branch_id, 1 if is_active else 0),
                )
                new_id = int(cur.fetchone()[0])
                finish_sql_cursor(cur)
                self.store.write_audit_log("CostCenters", new_id, "ADD", f"إضافة مركز تكلفة: {code} - {name}", actor_id)
                return {"cost_center_id": new_id, "center_code": code, "center_name": name}
            cur.execute(
                "UPDATE dbo.CostCenters SET CenterCode = CASE WHEN ? <> N'' THEN ? ELSE CenterCode END, CenterName=?, ParentCenterId=?, BranchId=?, IsActive=? WHERE CostCenterId=?;",
                (code, code, name, parent_id, branch_id, 1 if is_active else 0, int(cost_center_id)),
            )
            if cur.rowcount == 0:
                raise KeyError("مركز التكلفة غير موجود.")
            finish_sql_cursor(cur)
            self.store.write_audit_log("CostCenters", int(cost_center_id), "EDIT", f"تعديل مركز تكلفة: {name}", actor_id)
            return {"cost_center_id": int(cost_center_id), "center_name": name}

    @catalog_write
    def delete_cost_center(self, cost_center_id: int, actor_id: int) -> None:
        all_cc = self.list_cost_centers(include_inactive=True)
        existing = next((c for c in all_cc if int(c["cost_center_id"]) == int(cost_center_id)), None)
        if not existing:
            raise KeyError("مركز التكلفة غير موجود.")
        if not existing["is_leaf"]:
            raise ValueError("لا يمكن حذف مركز تكلفة يحتوي على مراكز فرعية تحته.")
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            s.cost_centers = [c for c in s.cost_centers if int(c["cost_center_id"]) != int(cost_center_id)]  # type: ignore
            self.store.write_audit_log("CostCenters", int(cost_center_id), "DELETE", f"حذف مركز تكلفة: {existing['center_code']}", actor_id)
            return
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM dbo.CostCenters WHERE CostCenterId = ?;", (int(cost_center_id),))
            finish_sql_cursor(cur)
            self.store.write_audit_log("CostCenters", int(cost_center_id), "DELETE", f"حذف مركز تكلفة: {existing['center_code']}", actor_id)
