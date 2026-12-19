"""Phase 3 Operations Service: Transactions Engine, Attachments & Annual Inventory.

Supports both live SQL Server Stored Procedures (via pyodbc + T-SQL TVP batch)
and full transactional DemoDataStore for instant preview and automated testing.
"""
from __future__ import annotations
from .posting_transaction import financial_operation, catalog_write, finish_sql_cursor, atomic_write
from .record_scope import movement_allowed, movement_predicate
from . import inventory_lot_live as lots
from .amounts import decimal_value, quant, legacy_exact_number, exact_stock_input, stock_quantity, add_amount, subtract_amount, product
from decimal import Decimal

import base64
import datetime as dt
import mimetypes
from typing import Any, Dict, List, Optional, Tuple

from .db import DataStore, DemoDataStore, SqlServerDataStore
from .validators import nvarchar, validate_finite_number, validate_iso_date
from .unit_utils import format_unit_breakdown
from .master_store import MasterDataService

TYPE_AR = {"IN": "قبض", "OUT": "صرف", "TRANSFER": "تحويل"}
STATUS_AR = {
    "DRAFT": "مسودة",
    "IN_PROGRESS": "قيد الجرد",
    "IN_REVIEW": "قيد المراجعة",
    "APPROVED": "معتمد ومغلق",
    "CLOSED": "مغلق",
    "CANCELLED": "ملغي",
}


class OperationsService:
    def __init__(self, store: DataStore, master: MasterDataService):
        self.store = store
        self.master = master
        self.is_demo = isinstance(store, DemoDataStore)
        self._gl_svc: Any = None
        self._purchasing_svc: Any = None
        self._posting_svc: Any = None
        self._tx_journal_map: Dict[int, int] = {}
        if self.is_demo:
            self._init_demo_ops_data()

    def attach_accounting_engine(self, gl_svc: Any = None, purchasing_svc: Any = None, posting_svc: Any = None) -> None:
        """Links Phase 9 PostingResolver, GeneralLedgerService & PurchasingService (WAC) for GL auto-posting."""
        self._gl_svc = gl_svc
        self._purchasing_svc = purchasing_svc
        self._posting_svc = posting_svc

    def _resolve_cc_if_required(self, account_id: int) -> Optional[int]:
        if not self._gl_svc:
            return None
        try:
            accts = self._gl_svc.acct.list_accounts(include_inactive=True)
            acc = next((a for a in accts if int(a["account_id"]) == int(account_id)), None)
            if acc and acc.get("require_cost_center"):
                ccs = [c for c in self._gl_svc.acct.list_cost_centers() if c.get("is_active", True)]
                if ccs:
                    return int(ccs[0]["cost_center_id"])
        except Exception:
            pass
        return None

    def _post_internal_issue_journal(
        self,
        trans_id: int,
        trans_no: str,
        store_id: int,
        trans_date: str,
        built_lines: List[Dict[str, Any]],
        actor_id: int,
    ) -> Optional[Dict[str, Any]]:
        if not (self._posting_svc and self._gl_svc and self._purchasing_svc):
            return None
        probe = self._posting_svc.resolve_inventory_and_cogs_accounts(category_id=None, store_id=int(store_id))
        if not probe.get("auto_post_internal_issue"):
            return None

        items_map = {int(i["item_id"]): i for i in self.master.list_items(include_inactive=True)}
        dr_by_acc: Dict[int, float] = {}
        cr_by_acc: Dict[int, float] = {}
        for ln in built_lines:
            iid = int(ln["item_id"])
            bq = float(ln.get("base_quantity") or ln.get("quantity") or 0.0)
            cost_info = self._purchasing_svc.get_item_cost(iid)
            wac = float(cost_info.get("avg_cost_base") or 0.0)
            val = round(bq * wac, 2)
            if val <= 0:
                continue
            it = items_map.get(iid, {})
            cat_id = it.get("category_id")
            res = self._posting_svc.resolve_inventory_and_cogs_accounts(category_id=cat_id, store_id=int(store_id))
            exp_acc = res.get("internal_issue_expense", {}).get("account_id")
            inv_acc = res.get("inventory", {}).get("account_id")
            if not exp_acc or not inv_acc:
                continue
            dr_by_acc[int(exp_acc)] = round(dr_by_acc.get(int(exp_acc), 0.0) + val, 2)
            cr_by_acc[int(inv_acc)] = round(cr_by_acc.get(int(inv_acc), 0.0) + val, 2)

        if not dr_by_acc or not cr_by_acc:
            return None

        j_lines: List[Dict[str, Any]] = []
        for aid, amt in dr_by_acc.items():
            j_lines.append({
                "account_id": aid,
                "cost_center_id": self._resolve_cc_if_required(aid),
                "debit_foreign": amt,
                "credit_foreign": 0.0,
                "line_notes": f"مصروف صرف مخزني داخلي — {trans_no}",
            })
        for aid, amt in cr_by_acc.items():
            j_lines.append({
                "account_id": aid,
                "cost_center_id": self._resolve_cc_if_required(aid),
                "debit_foreign": 0.0,
                "credit_foreign": amt,
                "line_notes": f"تخفيض المخزون بصرف داخلي — {trans_no}",
            })

        jv = self._gl_svc.create_journal(
            journal_date=trans_date,
            description=f"قيد صرف مخزني داخلي آلي — سند {trans_no}",
            lines=j_lines,
            actor_id=actor_id,
            source_module="INTERNAL_ISSUE",
            source_ref_id=int(trans_id),
            status_val="POSTED",
        )
        self._tx_journal_map[int(trans_id)] = int(jv["journal_id"])
        return jv

    def _post_inventory_variance_journal(
        self,
        inventory_id: int,
        inventory_no: str,
        store_id: int,
        inv_date: str,
        surplus_lines: List[Dict[str, Any]],
        shortage_lines: List[Dict[str, Any]],
        actor_id: int,
    ) -> Optional[Dict[str, Any]]:
        if not (self._posting_svc and self._gl_svc and self._purchasing_svc):
            return None
        items_map = {int(i["item_id"]): i for i in self.master.list_items(include_inactive=True)}
        dr_by_acc: Dict[int, Decimal] = {}
        cr_by_acc: Dict[int, Decimal] = {}

        # The stock movement and its valuation belong to one posting transaction.
        # Legacy unvalued stock stays unvalued; never invent a cost for it.
        for lines, sign in ((shortage_lines, -1), (surplus_lines, 1)):
            for ln in lines:
                iid = int(ln["item_id"])
                qty = quant(ln["quantity"], 3)
                if qty <= 0:
                    continue
                cost = self._purchasing_svc.get_item_cost(iid)
                old_qty = quant(cost["total_qty_on_hand"])
                old_value = quant(cost["carrying_value_base"])
                wac = quant(cost["avg_cost_base"], 6)
                if not old_qty and not old_value and not wac:
                    continue
                delta = qty * sign
                if old_qty + delta < 0:
                    raise ValueError("كمية الجرد تتجاوز رصيد المخزون المقيم؛ يلزم تسوية الرصيد الافتتاحي أولاً.")
                val = old_value if sign < 0 and qty == old_qty else quant(qty * wac)
                if val < 0 or (sign < 0 and val > old_value):
                    raise ValueError("تسوية الجرد غير مطابقة لقيمة المخزون.")
                res = self._posting_svc.resolve_inventory_and_cogs_accounts(category_id=items_map.get(iid, {}).get("category_id"), store_id=int(store_id))
                inv_acc = res.get("inventory", {}).get("account_id")
                var_acc = res.get("variance", {}).get("account_id")
                if val and (not inv_acc or not var_acc):
                    raise ValueError("لم يتم تهيئة حسابات تسوية الجرد.")
                self._purchasing_svc._update_item_wac(iid, legacy_exact_number(delta), legacy_exact_number(val * sign), cost["last_purchase_cost_base"])
                if val:
                    dr, cr = (var_acc, inv_acc) if sign < 0 else (inv_acc, var_acc)
                    dr_by_acc[int(dr)] = quant(dr_by_acc.get(int(dr), Decimal(0)) + val)
                    cr_by_acc[int(cr)] = quant(cr_by_acc.get(int(cr), Decimal(0)) + val)

        if not dr_by_acc or not cr_by_acc:
            return None

        j_lines: List[Dict[str, Any]] = []
        for aid, amt in dr_by_acc.items():
            j_lines.append({
                "account_id": aid,
                "cost_center_id": self._resolve_cc_if_required(aid),
                "debit_foreign": amt,
                "credit_foreign": 0.0,
                "line_notes": f"تسوية فروقات الجرد السنوي — {inventory_no}",
            })
        for aid, amt in cr_by_acc.items():
            j_lines.append({
                "account_id": aid,
                "cost_center_id": self._resolve_cc_if_required(aid),
                "debit_foreign": 0.0,
                "credit_foreign": amt,
                "line_notes": f"تسوية فروقات الجرد السنوي — {inventory_no}",
            })

        # Attribute the variance to the mapped operational branch. Legacy stores
        # without a mapping retain the existing default-main behavior.
        branches = [b for b in self._gl_svc.acct.list_branches() if b.get("is_active", True) and int(store_id) in b.get("store_ids", [])]
        if len(branches) > 1:
            raise ValueError("المخزن مرتبط بأكثر من فرع؛ حدد تبعيته قبل تسوية الجرد.")
        branch_id = branches[0]["branch_id"] if branches else None
        return self._gl_svc.create_journal(
            journal_date=inv_date,
            branch_id=branch_id,
            description=f"قيد تسوية فروقات الجرد السنوي — جلسة {inventory_no}",
            lines=j_lines,
            actor_id=actor_id,
            source_module="INVENTORY_VARIANCE",
            source_ref_id=int(inventory_id),
            status_val="POSTED",
        )

    def _init_demo_ops_data(self) -> None:
        s: DemoDataStore = self.store  # type: ignore
        if hasattr(s, "_ops_ready"):
            return
        s._ops_ready = True  # type: ignore
        today = dt.date.today().isoformat()

        # Live stock balances: (store_id, item_id) -> float base quantity
        s.stock_balances: Dict[Tuple[int, int], float] = {  # type: ignore
            (2, 1): 120.0,  # الزيوت والمحروقات / زيت ديزل
            (2, 2): 85.0,   # الزيوت والمحروقات / زيت بترول
            (3, 3): 250.0,  # القرطاسية / ورق A4
            (3, 4): 40.0,   # القرطاسية / حبر 85A
            (6, 3): 60.0,   # مخزن لوازم المنصورة / ورق A4
        }

        s.transactions: List[Dict[str, Any]] = [  # type: ignore
            {
                "trans_id": 1,
                "trans_no": "IN-2026-0001",
                "trans_type": "IN",
                "from_store_id": None,
                "to_store_id": 2,
                "trans_date": today,
                "ordered_by": "لجنة المشتريات المركزية",
                "director_id": 1,
                "directed_entity_id": 1,
                "driver_id": None,
                "sector_id": 1,
                "vehicle_id": None,
                "is_oil_change": False,
                "current_meter": None,
                "next_oil_change_meter": None,
                "notes": "توريد دفعة زيوت فصلية للمخزن الرئيسي",
                "is_cancelled": False,
                "cancel_reason": "",
                "created_by": 1,
                "created_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "lines": [
                    {"line_id": 1, "item_id": 1, "unit_id": 2, "quantity": 10.0, "conversion_factor": 4.0, "base_quantity": 40.0},
                    {"line_id": 2, "item_id": 2, "unit_id": 1, "quantity": 25.0, "conversion_factor": 1.0, "base_quantity": 25.0},
                ],
            },
            {
                "trans_id": 2,
                "trans_no": "OUT-2026-0002",
                "trans_type": "OUT",
                "from_store_id": 2,
                "to_store_id": None,
                "trans_date": today,
                "ordered_by": "إدارة الحركة والنقل",
                "director_id": 2,
                "directed_entity_id": 1,
                "driver_id": 1,
                "sector_id": 2,
                "vehicle_id": 1,
                "is_oil_change": True,
                "current_meter": 45200.0,
                "next_oil_change_meter": 50200.0,
                "notes": "صرف زيت لتغيير دوري للمركبة VEH-01",
                "is_cancelled": False,
                "cancel_reason": "",
                "created_by": 2,
                "created_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "lines": [
                    {"line_id": 3, "item_id": 1, "unit_id": 1, "quantity": 6.0, "conversion_factor": 1.0, "base_quantity": 6.0},
                ],
            },
        ]
        s.transaction_attachments: List[Dict[str, Any]] = []  # type: ignore
        s.annual_sessions: List[Dict[str, Any]] = []  # type: ignore
        s.annual_lines: List[Dict[str, Any]] = []  # type: ignore

    # ---------------- HELPERS ----------------
    def _demo_conversion_factor(self, item_id: int, unit_id: int) -> float:
        for iu in self.store.item_units:  # type: ignore
            if iu["item_id"] == item_id and iu["unit_id"] == unit_id:
                return float(iu["conversion_factor"])
        return 1.0

    def get_stock_balance(self, store_id: int, item_id: int) -> float:
        if self.is_demo:
            return legacy_exact_number(self.store.stock_balances.get((int(store_id), int(item_id)), 0.0), 3)  # type: ignore
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ISNULL(Quantity, 0) FROM dbo.StockBalances WHERE StoreId = ? AND ItemId = ?;", (store_id, item_id))
            row = cur.fetchone()
            finish_sql_cursor(cur)
            return legacy_exact_number(row[0], 3) if row else 0.0

    def get_ops_lookups(self) -> Dict[str, Any]:
        stores = [s for s in self.master.list_stores(include_inactive=False) if s.get("is_leaf")]
        items = self.master.list_items(include_inactive=False)
        units = self.master.list_units(include_inactive=False)
        units_map = {u["unit_id"]: u["unit_name"] for u in units}
        item_units_map: Dict[str, List[Dict[str, Any]]] = {}
        units_by_item = self.master.list_item_units_bulk([it["item_id"] for it in items])
        for it in items:
            iid = it["item_id"]
            ius = units_by_item.get(iid, [])
            if not ius:
                ius = [{
                    "item_unit_id": 0, "item_id": iid, "unit_id": it["unit_id"],
                    "unit_name": units_map.get(it["unit_id"], it.get("unit_name", "")),
                    "conversion_factor": 1.0, "is_default": True, "is_active": True,
                }]
            item_units_map[str(iid)] = [u for u in ius if u.get("is_active", True)]
        return {
            "operational_stores": stores,
            "items": items,
            "units": units,
            "item_units_map": item_units_map,
            "directors": self.master.list_lookup("directors"),
            "entities": self.master.list_lookup("entities"),
            "drivers": self.master.list_lookup("drivers"),
            "sectors": self.master.list_lookup("sectors"),
            "vehicles": self.master.list_vehicles(),
        }

    # ---------------- TRANSACTIONS ----------------
    def list_transactions(
        self,
        trans_type: str = "",
        store_id: Optional[int] = None,
        search: str = "",
        include_cancelled: bool = True,
        limit: int = 100,
        allowed_stores=None,
    ) -> List[Dict[str, Any]]:
        if self.is_demo:
            stores_map = {s["store_id"]: s["store_path"] for s in self.master.list_stores()}
            users_map = {u["user_id"]: u["full_name"] for u in self.store.users.values()}  # type: ignore
            q = search.strip().lower()
            out = []
            for t in reversed(self.store.transactions):  # type: ignore
                if not movement_allowed(allowed_stores,t['from_store_id'],t['to_store_id']):
                    continue
                if not include_cancelled and t["is_cancelled"]:
                    continue
                if trans_type and t["trans_type"] != trans_type.upper():
                    continue
                if store_id and t["from_store_id"] != store_id and t["to_store_id"] != store_id:
                    continue
                if q and q not in t["trans_no"].lower() and q not in (t.get("ordered_by") or "").lower() and q not in (t.get("notes") or "").lower():
                    continue
                att_count = sum(1 for a in self.store.transaction_attachments if a["trans_id"] == t["trans_id"])  # type: ignore
                out.append({
                    "trans_id": t["trans_id"],
                    "trans_no": t["trans_no"],
                    "trans_type": t["trans_type"],
                    "trans_type_ar": TYPE_AR.get(t["trans_type"], t["trans_type"]),
                    "trans_date": t["trans_date"],
                    "from_store_id": t["from_store_id"],
                    "to_store_id": t["to_store_id"],
                    "from_store": stores_map.get(t["from_store_id"], "") if t["from_store_id"] else "",
                    "to_store": stores_map.get(t["to_store_id"], "") if t["to_store_id"] else "",
                    "ordered_by": t.get("ordered_by") or "",
                    "is_oil_change": bool(t.get("is_oil_change")),
                    "is_cancelled": bool(t.get("is_cancelled")),
                    "lines_count": len(t.get("lines") or []),
                    "attachments_count": att_count,
                    "user_name": users_map.get(t["created_by"], ""),
                })
            return out[:limit]

        sql_store: SqlServerDataStore = self.store  # type: ignore
        q = search.strip()
        tt = trans_type.strip().upper()
        sql = """
        SELECT TOP (?)
            T.TransId, T.TransNo, T.TransType, CONVERT(NVARCHAR(10), T.TransDate, 120),
            T.FromStoreId, T.ToStoreId, ISNULL(FS.StorePath, N''), ISNULL(TS.StorePath, N''),
            ISNULL(T.OrderedBy, N''), ISNULL(T.IsOilChange, 0), ISNULL(T.IsCancelled, 0),
            (SELECT COUNT(1) FROM dbo.TransactionLines L WHERE L.TransId = T.TransId),
            (SELECT COUNT(1) FROM dbo.TransactionAttachments A WHERE A.TransId = T.TransId),
            ISNULL(U.FullName, N'')
        FROM dbo.Transactions T
        LEFT JOIN dbo.vw_StorePaths FS ON FS.StoreId = T.FromStoreId
        LEFT JOIN dbo.vw_StorePaths TS ON TS.StoreId = T.ToStoreId
        LEFT JOIN dbo.Users U ON U.UserId = T.CreatedBy
        WHERE (? = 1 OR ISNULL(T.IsCancelled, 0) = 0)
          AND (? = N'' OR T.TransType = ?)
          AND (? IS NULL OR T.FromStoreId = ? OR T.ToStoreId = ?)
          AND (? = N'' OR T.TransNo LIKE N'%' + ? + N'%' OR ISNULL(T.OrderedBy, N'') LIKE N'%' + ? + N'%')
        {scope}
        ORDER BY T.TransDate DESC, T.TransId DESC;
        """
        predicate,scope_args=movement_predicate(allowed_stores)
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(sql.format(scope=predicate), (limit, 1 if include_cancelled else 0, tt, tt, store_id, store_id, store_id, q, q, q,*scope_args))
            return [
                {
                    "trans_id": int(r[0]), "trans_no": str(r[1]), "trans_type": str(r[2]),
                    "trans_type_ar": TYPE_AR.get(str(r[2]), str(r[2])), "trans_date": str(r[3]),
                    "from_store_id": int(r[4]) if r[4] else None, "to_store_id": int(r[5]) if r[5] else None,
                    "from_store": str(r[6]), "to_store": str(r[7]), "ordered_by": str(r[8]),
                    "is_oil_change": bool(r[9]), "is_cancelled": bool(r[10]),
                    "lines_count": int(r[11] or 0), "attachments_count": int(r[12] or 0), "user_name": str(r[13]),
                }
                for r in cur.fetchall()
            ]


    def list_transactions_paged(
        self,
        trans_type: str = "",
        store_id: Optional[int] = None,
        search: str = "",
        include_cancelled: bool = True,
        oil_only: bool = False,
        cancelled_only: bool = False,
        page: int = 1,
        page_size: int = 25,
        allowed_stores=None,
    ) -> Dict[str, Any]:
        import math
        page = max(1, int(page))
        page_size = max(1, min(500, int(page_size)))
        if self.is_demo:
            all_rows = self.list_transactions(
                trans_type=trans_type, store_id=store_id, search=search,
                include_cancelled=(True if cancelled_only else include_cancelled), limit=100000, allowed_stores=allowed_stores,
            )
            if oil_only:
                all_rows = [r for r in all_rows if r.get("is_oil_change")]
            if cancelled_only:
                all_rows = [r for r in all_rows if r.get("is_cancelled")]
            total = len(all_rows)
            total_pages = max(1, math.ceil(total / page_size))
            cur_p = min(page, total_pages)
            start = (cur_p - 1) * page_size
            return {
                "items": all_rows[start : start + page_size],
                "total_count": total,
                "page": cur_p,
                "page_size": page_size,
                "total_pages": total_pages,
            }

        sql_store: SqlServerDataStore = self.store  # type: ignore
        tt = trans_type.strip().upper()
        q = search.strip()
        inc_c = 1 if (include_cancelled or cancelled_only) else 0
        oil_f = 1 if oil_only else 0
        can_f = 1 if cancelled_only else 0
        where_sql = """
            WHERE (? = 1 OR ISNULL(T.IsCancelled, 0) = 0)
              AND (? = 0 OR ISNULL(T.IsCancelled, 0) = 1)
              AND (? = 0 OR ISNULL(T.IsOilChange, 0) = 1)
              AND (? = N'' OR T.TransType = ?)
              AND (? IS NULL OR T.FromStoreId = ? OR T.ToStoreId = ?)
              AND (? = N'' OR T.TransNo LIKE N'%' + ? + N'%' OR ISNULL(T.OrderedBy, N'') LIKE N'%' + ? + N'%' OR ISNULL(T.Notes, N'') LIKE N'%' + ? + N'%')
        """
        predicate,scope_args=movement_predicate(allowed_stores)
        where_sql+=predicate
        params = (inc_c, can_f, oil_f, tt, tt, store_id, store_id, store_id, q, q, q, q,*scope_args)
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(f"SELECT COUNT(1) FROM dbo.Transactions T {where_sql};", params)
            total = int(cur.fetchone()[0] or 0)
            total_pages = max(1, math.ceil(total / page_size))
            cur_p = min(page, total_pages)
            offset = (cur_p - 1) * page_size
            sql = f"""
            SELECT
                T.TransId, T.TransNo, T.TransType, CONVERT(NVARCHAR(10), T.TransDate, 120),
                T.FromStoreId, ISNULL(FS.StorePath, N''), T.ToStoreId, ISNULL(TS.StorePath, N''),
                ISNULL(T.OrderedBy, N''), ISNULL(U.FullName, N''), ISNULL(T.IsCancelled, 0),
                ISNULL(T.IsOilChange, 0), ISNULL(T.Notes, N''),
                (SELECT COUNT(1) FROM dbo.TransactionLines L WHERE L.TransId = T.TransId),
                (SELECT COUNT(1) FROM dbo.TransactionAttachments A WHERE A.TransId = T.TransId)
            FROM dbo.Transactions T
            LEFT JOIN dbo.vw_StorePaths FS ON FS.StoreId = T.FromStoreId
            LEFT JOIN dbo.vw_StorePaths TS ON TS.StoreId = T.ToStoreId
            LEFT JOIN dbo.Users U ON U.UserId = T.CreatedBy
            {where_sql}
            ORDER BY T.TransId DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY;
            """
            cur.execute(sql, (*params, offset, page_size))
            items = [
                {
                    "trans_id": int(r[0]), "trans_no": str(r[1]), "trans_type": str(r[2]),
                    "trans_type_ar": TYPE_AR.get(str(r[2]), str(r[2])), "trans_date": str(r[3]),
                    "from_store_id": r[4], "from_store": str(r[5]), "to_store_id": r[6], "to_store": str(r[7]),
                    "ordered_by": str(r[8]), "user_name": str(r[9]), "is_cancelled": bool(r[10]),
                    "is_oil_change": bool(r[11]), "notes": str(r[12]),
                    "lines_count": int(r[13] or 0), "attachments_count": int(r[14] or 0),
                }
                for r in cur.fetchall()
            ]
        return {
            "items": items,
            "total_count": total,
            "page": cur_p,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    def get_transaction_detail(self, trans_id: int, allowed_stores=None, *, include_link_ids=False) -> Dict[str, Any]:
        if self.is_demo:
            t = next((x for x in self.store.transactions if x["trans_id"] == trans_id), None)  # type: ignore
            if not t or not movement_allowed(allowed_stores,t['from_store_id'],t['to_store_id']):
                raise KeyError("السند غير موجود.")
            stores_map = {s["store_id"]: s["store_path"] for s in self.master.list_stores()}
            items_map = {i["item_id"]: i for i in self.store.items}  # type: ignore
            units_map = {u["unit_id"]: u["unit_name"] for u in self.store.units}  # type: ignore
            users_map = {u["user_id"]: u["full_name"] for u in self.store.users.values()}  # type: ignore
            veh_map = {v["vehicle_id"]: v["unique_no"] for v in self.store.vehicles}  # type: ignore

            enriched_lines = []
            for ln in t["lines"]:
                it = items_map.get(ln["item_id"], {})
                enriched_lines.append({
                    **ln,
                    "item_code": it.get("item_code", ""),
                    "item_name": it.get("item_name", ""),
                    "unit_name": units_map.get(ln["unit_id"], ""),
                })
            atts = [
                {
                    "attachment_id": a["attachment_id"],
                    "file_name": a["file_name"],
                    "file_extension": a["file_extension"],
                    "size_bytes": len(a["file_data"]),
                    "uploaded_at": a["uploaded_at"],
                }
                for a in self.store.transaction_attachments if a["trans_id"] == trans_id  # type: ignore
            ]
            return {
                **t,
                "trans_type_ar": TYPE_AR.get(t["trans_type"], t["trans_type"]),
                "from_store": stores_map.get(t["from_store_id"], "") if t["from_store_id"] else "",
                "to_store": stores_map.get(t["to_store_id"], "") if t["to_store_id"] else "",
                "vehicle_unique_no": veh_map.get(t.get("vehicle_id"), "") if t.get("vehicle_id") else "",
                "user_name": users_map.get(t["created_by"], ""),
                "lines": enriched_lines,
                "attachments": atts,
            }

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            predicate,scope_args=movement_predicate(allowed_stores)
            # Hold the authorized header until detail/attachment metadata reads finish.
            lock_hint=' WITH (HOLDLOCK)' if allowed_stores is not None else ''
            cur.execute(
                f"""
                SELECT T.TransId, T.TransNo, T.TransType, T.FromStoreId, T.ToStoreId,
                       CONVERT(NVARCHAR(10), T.TransDate, 120), ISNULL(T.OrderedBy, N''), ISNULL(T.Notes, N''),
                       ISNULL(T.IsOilChange, 0), ISNULL(T.IsCancelled, 0), ISNULL(T.CancelReason, N''),
                       ISNULL(FS.StorePath, N''), ISNULL(TS.StorePath, N''), ISNULL(U.FullName, N''),
                       ISNULL(V.UniqueNo, N''), T.CurrentMeter, T.NextMeter,
                       T.DirectorId, T.DirectedEntityId, T.DriverId, T.SectorId, T.VehicleId
                FROM dbo.Transactions T{lock_hint}
                LEFT JOIN dbo.vw_StorePaths FS ON FS.StoreId = T.FromStoreId
                LEFT JOIN dbo.vw_StorePaths TS ON TS.StoreId = T.ToStoreId
                LEFT JOIN dbo.Users U ON U.UserId = T.CreatedBy
                LEFT JOIN dbo.Vehicles V ON V.VehicleId = T.VehicleId
                WHERE T.TransId = ?{predicate};
                """,
                (trans_id,*scope_args),
            )
            r = cur.fetchone()
            if not r:
                raise KeyError("السند غير موجود.")
            cur.execute(
                """
                SELECT L.LineId, L.ItemId, I.ItemCode, I.ItemName, L.UnitId, U.UnitName,
                       L.Quantity, L.ConversionFactor, L.BaseQuantity
                FROM dbo.TransactionLines L
                INNER JOIN dbo.Items I ON I.ItemId = L.ItemId
                INNER JOIN dbo.Units U ON U.UnitId = L.UnitId
                WHERE L.TransId = ?
                ORDER BY L.LineId;
                """,
                (trans_id,),
            )
            lines = [
                {
                    "line_id": int(x[0]), "item_id": int(x[1]), "item_code": str(x[2]), "item_name": str(x[3]),
                    "unit_id": int(x[4]), "unit_name": str(x[5]), "quantity": float(x[6]),
                    "conversion_factor": float(x[7]), "base_quantity": float(x[8]),
                }
                for x in cur.fetchall()
            ]
            cur.execute(
                "SELECT AttachmentId, FileName, FileExtension, DATALENGTH(FileData), CONVERT(NVARCHAR(19), UploadedAt, 120) FROM dbo.TransactionAttachments WHERE TransId = ? ORDER BY AttachmentId;",
                (trans_id,),
            )
            atts = [
                {"attachment_id": int(x[0]), "file_name": str(x[1]), "file_extension": str(x[2]), "size_bytes": int(x[3] or 0), "uploaded_at": str(x[4])}
                for x in cur.fetchall()
            ]
            return {
                "trans_id": int(r[0]), "trans_no": str(r[1]), "trans_type": str(r[2]),
                "trans_type_ar": TYPE_AR.get(str(r[2]), str(r[2])),
                "from_store_id": int(r[3]) if r[3] else None, "to_store_id": int(r[4]) if r[4] else None,
                "trans_date": str(r[5]), "ordered_by": str(r[6]), "notes": str(r[7]),
                "is_oil_change": bool(r[8]), "is_cancelled": bool(r[9]), "cancel_reason": str(r[10]),
                "from_store": str(r[11]), "to_store": str(r[12]), "user_name": str(r[13]),
                "vehicle_unique_no": str(r[14] or ""), "current_meter": float(r[15]) if r[15] is not None else None, "next_oil_change_meter": float(r[16]) if r[16] is not None else None,
                "lines": lines, "attachments": atts,
                **(dict(zip(("director_id", "directed_entity_id", "driver_id", "sector_id", "vehicle_id"), r[17:22])) if include_link_ids else {}),
            }

    def _validate_operational_store(self, store_id: int, label: str = "المخزن") -> None:
        if self.is_demo:
            st = next((s for s in self.store.stores if s["store_id"] == int(store_id)), None)  # type: ignore
            if not st:
                raise ValueError(f"{label} المحدد غير موجود.")
            if not st.get("is_active", True):
                raise ValueError(f"لا يمكن تنفيذ العملية على {label} موقوف.")
            has_child = any(s.get("parent_store_id") == int(store_id) for s in self.store.stores)  # type: ignore
            if has_child:
                raise ValueError(f"{label} المحدد مخزن تجميعي (أب) ولا يُسمح بإدخال حركات عليه؛ يرجى اختيار مخزن تشغيلي طرفي.")
            return
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT IsActive, (SELECT COUNT(1) FROM dbo.Stores C WHERE C.ParentStoreId = S.StoreId) FROM dbo.Stores S WHERE S.StoreId = ?;",
                (int(store_id),),
            )
            row = cur.fetchone()
            if not row:
                raise ValueError(f"{label} المحدد غير موجود.")
            if not bool(row[0]):
                raise ValueError(f"لا يمكن تنفيذ العملية على {label} موقوف.")
            if int(row[1]) > 0:
                raise ValueError(f"{label} المحدد مخزن تجميعي (أب) ولا يُسمح بإدخال حركات عليه؛ يرجى اختيار مخزن تشغيلي طرفي.")

    def _validate_lines_referential_integrity(self, lines: List[Dict[str, Any]]) -> None:
        if self.is_demo:
            items_by_id = {int(i["item_id"]): i for i in self.store.items}  # type: ignore
            units_ids = {int(u["unit_id"]) for u in self.store.units if u.get("is_active", True)}  # type: ignore
            links = {(int(x["item_id"]),int(x["unit_id"])): x.get("is_active",True)
                     for x in self.store.item_units}
            for ln in lines:
                iid = int(ln["item_id"])
                uid = int(ln["unit_id"])
                it = items_by_id.get(iid)
                if not it:
                    raise ValueError(f"الصنف رقم {iid} غير موجود في دليل الأصناف.")
                if not it.get("is_active", True):
                    raise ValueError(f"الصنف ({it['item_name']}) موقوف ولا يمكن استخدامه في حركات جديدة.")
                if not links.get((iid,uid),it.get("unit_id")==uid):
                    raise ValueError("الوحدة غير مرتبطة بالصنف برابط نشط.")
                if uid not in units_ids:
                    raise ValueError(f"وحدة القياس رقم {uid} غير موجودة.")
            return
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            # Bounded set reads under the existing transaction/isolation.
            # Retain original line-order validation and error semantics.
            item_ids = sorted({int(ln["item_id"]) for ln in lines})
            unit_ids = sorted({int(ln["unit_id"]) for ln in lines})
            items, units, links = {}, set(), set()
            try:
                for start in range(0, len(item_ids), 500):
                    ids = item_ids[start:start + 500]
                    marks = ",".join("?" for _ in ids)
                    cur.execute(f"""SELECT I.ItemId, I.ItemName, I.IsActive, U.UnitId
                        FROM dbo.Items I LEFT JOIN dbo.ItemUnits U ON U.ItemId=I.ItemId AND U.IsActive=1
                        WHERE I.ItemId IN ({marks});""", tuple(ids))
                    for row in cur.fetchall():
                        items[int(row[0])] = (row[1], bool(row[2]))
                        if row[3] is not None:
                            links.add((int(row[0]),int(row[3])))
                for start in range(0, len(unit_ids), 500):
                    ids = unit_ids[start:start + 500]
                    marks = ",".join("?" for _ in ids)
                    cur.execute(f"SELECT UnitId FROM dbo.Units WHERE IsActive=1 AND UnitId IN ({marks});", tuple(ids))
                    units.update(int(row[0]) for row in cur.fetchall())
            finally:
                cur.close()
            for ln in lines:
                iid = int(ln["item_id"])
                uid = int(ln["unit_id"])
                irow = items.get(iid)
                if not irow:
                    raise ValueError(f"الصنف رقم {iid} غير موجود في دليل الأصناف.")
                if not irow[1]:
                    raise ValueError(f"الصنف ({irow[0]}) موقوف ولا يمكن استخدامه في حركات جديدة.")
                if uid not in units:
                    raise ValueError(f"وحدة القياس رقم {uid} غير موجودة.")
                if (iid, uid) not in links:
                    raise ValueError("الوحدة غير مرتبطة بالصنف برابط نشط.")

    @financial_operation
    def save_transaction(self, payload: Dict[str, Any], actor_id: int, conn: Any = None) -> Dict[str, Any]:
        tt = str(payload.get("trans_type") or "").strip().upper()
        if tt not in ("IN", "OUT", "TRANSFER"):
            raise ValueError("نوع الحركة يجب أن يكون IN أو OUT أو TRANSFER.")
        from_id = payload.get("from_store_id")
        to_id = payload.get("to_store_id")
        if tt == "IN" and not to_id:
            raise ValueError("يجب تحديد المخزن المستلم في حركة القبض.")
        if tt == "OUT" and not from_id:
            raise ValueError("يجب تحديد المخزن الصارف في حركة الصرف.")
        if tt == "TRANSFER":
            if not from_id or not to_id:
                raise ValueError("يجب تحديد مخزن المصدر والمخزن الوجهة في حركة التحويل.")
            if int(from_id) == int(to_id):
                raise ValueError("لا يمكن التحويل إلى نفس المخزن.")

        if payload.get("trans_date"):
            payload = dict(payload)
            payload["trans_date"] = validate_iso_date(payload.get("trans_date"), "تاريخ الحركة", required=True)
        if payload.get("current_meter") is not None:
            validate_finite_number(payload.get("current_meter"), "قراءة العداد الحالية", min_val=0)
        if payload.get("next_oil_change_meter") is not None:
            validate_finite_number(payload.get("next_oil_change_meter"), "قراءة العداد القادمة", min_val=0)
        lines = payload.get("lines") or []
        if not lines:
            raise ValueError("يجب إضافة صنف واحد على الأقل داخل الحركة.")
        for _ln in lines:
            stock_quantity(_ln.get("quantity"))
        if from_id:
            self._validate_operational_store(int(from_id), "مخزن المصدر")
        if to_id:
            self._validate_operational_store(int(to_id), "المخزن المستلم")
        self._validate_lines_referential_integrity(lines)
        for ln in lines:
            if float(ln.get("quantity", 0)) <= 0:
                raise ValueError("الكمية يجب أن تكون أكبر من صفر في جميع السطور.")

        if payload.get("is_oil_change"):
            cm = payload.get("current_meter")
            nm = payload.get("next_oil_change_meter")
            if cm is not None and nm is not None and float(nm) <= float(cm):
                raise ValueError("قراءة عداد الاستحقاق القادم يجب أن تكون أكبر من قراءة العداد الحالية.")

        trans_date = str(payload.get("trans_date") or dt.date.today().isoformat())

        if self.is_demo:
            # Verify sufficient balance for OUT / TRANSFER
            if tt in ("OUT", "TRANSFER"):
                needed: Dict[int, float] = {}
                for ln in lines:
                    iid = int(ln["item_id"])
                    cf = self._demo_conversion_factor(iid, int(ln["unit_id"]))
                    needed[iid] = add_amount(needed.get(iid, 0.0), product(stock_quantity(ln["quantity"]), cf, 3), 3)
                for iid, req_qty in needed.items():
                    avail = self.get_stock_balance(int(from_id), iid)
                    if avail < req_qty:
                        raise ValueError(f"الرصيد المتاح غير كافٍ للصنف رقم {iid} (المتاح: {avail}، المطلوب: {req_qty}).")

            new_id = max((x["trans_id"] for x in self.store.transactions), default=0) + 1  # type: ignore
            prefix = "TRF" if tt == "TRANSFER" else tt
            year = trans_date[:4]
            trans_no = f"{prefix}-{year}-{new_id:04d}"

            built_lines = []
            for idx, ln in enumerate(lines, start=1):
                iid = int(ln["item_id"])
                uid = int(ln["unit_id"])
                qty = stock_quantity(ln["quantity"])
                cf = self._demo_conversion_factor(iid, uid)
                bq = product(qty, cf, 3)
                built_lines.append({"line_id": new_id * 100 + idx, "item_id": iid, "unit_id": uid, "quantity": qty, "conversion_factor": cf, "base_quantity": bq})

                if tt in ("OUT", "TRANSFER"):
                    k = (int(from_id), iid)
                    self.store.stock_balances[k] = subtract_amount(self.store.stock_balances.get(k, 0.0), bq, 3)  # type: ignore
                if tt in ("IN", "TRANSFER"):
                    k = (int(to_id), iid)
                    self.store.stock_balances[k] = add_amount(self.store.stock_balances.get(k, 0.0), bq, 3)  # type: ignore

            rec = {
                "trans_id": new_id,
                "trans_no": trans_no,
                "trans_type": tt,
                "from_store_id": int(from_id) if from_id else None,
                "to_store_id": int(to_id) if to_id else None,
                "trans_date": trans_date,
                "ordered_by": str(payload.get("ordered_by") or "").strip(),
                "director_id": payload.get("director_id"),
                "directed_entity_id": payload.get("directed_entity_id"),
                "driver_id": payload.get("driver_id"),
                "sector_id": payload.get("sector_id"),
                "vehicle_id": payload.get("vehicle_id"),
                "is_oil_change": bool(payload.get("is_oil_change", False)),
                "current_meter": payload.get("current_meter"),
                "next_oil_change_meter": payload.get("next_oil_change_meter"),
                "notes": str(payload.get("notes") or "").strip(),
                "is_cancelled": False,
                "cancel_reason": "",
                "created_by": actor_id,
                "created_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "lines": built_lines,
            }
            self.store.transactions.append(rec)  # type: ignore
            self.store.write_audit_log("Transactions", new_id, "ADD", f"حفظ حركة رقم {trans_no} - النوع {tt}", actor_id)
            jv = None
            if tt == "OUT" and from_id and not payload.get("_skip_gl_autopost"):
                jv = self._post_internal_issue_journal(new_id, trans_no, int(from_id), trans_date, built_lines, actor_id)
            detail = self.get_transaction_detail(new_id)
            if jv:
                detail["gl_journal_id"] = jv["journal_id"]
                detail["gl_journal_no"] = jv["journal_no"]
            return detail

        # Live SQL Server execution via T-SQL TVP batch invoking dbo.usp_SaveInventoryTransaction
        sql_store: SqlServerDataStore = self.store  # type: ignore
        owns_conn = conn is None
        active_conn = sql_store._connect() if owns_conn else conn
        try:
            cur = active_conn.cursor()
            line_inserts = []
            params: List[Any] = []
            for ln in lines:
                line_inserts.append("INSERT INTO @Lines (ItemId, UnitId, Quantity) VALUES (?, ?, ?);")
                params.extend([int(ln["item_id"]), int(ln["unit_id"]), quant(stock_quantity(ln["quantity"]), 3)])

            tsql = f"""
            SET NOCOUNT ON;
            DECLARE @OutTransId INT = 0;
            DECLARE @Lines dbo.TransactionLineTVP;
            DECLARE @Attachments dbo.TransactionAttachmentTVP;
            {' '.join(line_inserts)}
            EXEC dbo.usp_SaveInventoryTransaction
                @TransId = @OutTransId OUTPUT,
                @TransNo = NULL,
                @TransType = ?,
                @FromStoreId = ?,
                @ToStoreId = ?,
                @TransDate = ?,
                @OrderedBy = ?,
                @DirectorId = ?,
                @DirectedEntityId = ?,
                @DriverId = ?,
                @SectorId = ?,
                @VehicleId = ?,
                @IsOilChange = ?,
                @CurrentMeter = ?,
                @NextMeter = ?,
                @Notes = ?,
                @UserId = ?,
                @Lines = @Lines,
                @Attachments = @Attachments,
                @AttachmentMode = 0;
            SELECT @OutTransId;
            """
            params.extend([
                tt,
                int(from_id) if from_id else None,
                int(to_id) if to_id else None,
                trans_date,
                payload.get("ordered_by") or None,
                int(payload["director_id"]) if payload.get("director_id") else None,
                int(payload["directed_entity_id"]) if payload.get("directed_entity_id") else None,
                int(payload["driver_id"]) if payload.get("driver_id") else None,
                int(payload["sector_id"]) if payload.get("sector_id") else None,
                int(payload["vehicle_id"]) if payload.get("vehicle_id") else None,
                1 if payload.get("is_oil_change") else 0,
                float(payload["current_meter"]) if payload.get("current_meter") is not None else None,
                float(payload["next_oil_change_meter"]) if payload.get("next_oil_change_meter") is not None else None,
                payload.get("notes") or None,
                actor_id,
            ])
            tracked=lots.preflight(active_conn,tt,from_id,to_id,lines,payload,trans_date)
            with lots.permit(active_conn,tracked):
                cur.execute(tsql, params)
                row = cur.fetchone()
                finish_sql_cursor(cur)
                if row is None or int(row[0]) <= 0:
                    raise RuntimeError("لم يرجع محرك المخزون معرف الحركة المحفوظة.")
                new_id = int(row[0])
                lots.post_movement(active_conn,new_id,tt,from_id,to_id,tracked,payload)
            self.store.write_audit_log("Transactions", new_id, "ADD", f"حفظ حركة رقم {new_id} - النوع {tt}", actor_id, conn=active_conn)
            if owns_conn:
                active_conn.commit()
        except Exception:
            if owns_conn:
                active_conn.rollback()
            raise
        finally:
            if owns_conn:
                active_conn.close()
        if not owns_conn:
            return {"trans_id": new_id, "trans_no": f"{tt}-{new_id}", "trans_type": tt}
        detail = self.get_transaction_detail(new_id)
        if tt == "OUT" and from_id and not payload.get("_skip_gl_autopost"):
            jv = self._post_internal_issue_journal(new_id, detail.get("trans_no", f"OUT-{new_id}"), int(from_id), trans_date, detail.get("lines") or [], actor_id)
            if jv:
                detail["gl_journal_id"] = jv["journal_id"]
                detail["gl_journal_no"] = jv["journal_no"]
        return detail


    @financial_operation
    def update_transaction(self, trans_id: int, payload: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        if not self.is_demo:
            with self.store._connect() as guard:
                if lots.existing_scopes(guard,trans_id) or lots.scopes_for(guard,payload.get("from_store_id"),payload.get("to_store_id"),payload.get("lines") or []):
                    raise ValueError("لا يمكن تعديل حركة تشغيلات مباشرة؛ استخدم الإلغاء الموثق وإعادة الإنشاء.")
        tt = str(payload.get("trans_type") or "").strip().upper()
        if tt not in ("IN", "OUT", "TRANSFER"):
            raise ValueError("نوع الحركة يجب أن يكون IN أو OUT أو TRANSFER.")
        from_id = payload.get("from_store_id")
        to_id = payload.get("to_store_id")
        if tt == "IN" and not to_id:
            raise ValueError("يجب تحديد المخزن المستلم في حركة القبض.")
        if tt == "OUT" and not from_id:
            raise ValueError("يجب تحديد المخزن الصارف في حركة الصرف.")
        if tt == "TRANSFER":
            if not from_id or not to_id:
                raise ValueError("يجب تحديد مخزن المصدر والمخزن الوجهة في حركة التحويل.")
            if int(from_id) == int(to_id):
                raise ValueError("لا يمكن التحويل إلى نفس المخزن.")
        if payload.get("trans_date"):
            payload = dict(payload)
            payload["trans_date"] = validate_iso_date(payload.get("trans_date"), "تاريخ الحركة", required=True)
        if payload.get("current_meter") is not None:
            validate_finite_number(payload.get("current_meter"), "قراءة العداد الحالية", min_val=0)
        if payload.get("next_oil_change_meter") is not None:
            validate_finite_number(payload.get("next_oil_change_meter"), "قراءة العداد القادمة", min_val=0)
        lines = payload.get("lines") or []
        if not lines:
            raise ValueError("يجب إضافة صنف واحد على الأقل داخل الحركة.")
        for _ln in lines:
            stock_quantity(_ln.get("quantity"))
        if from_id:
            self._validate_operational_store(int(from_id), "مخزن المصدر")
        if to_id:
            self._validate_operational_store(int(to_id), "المخزن المستلم")
        self._validate_lines_referential_integrity(lines)
        for ln in lines:
            if float(ln.get("quantity", 0)) <= 0:
                raise ValueError("الكمية يجب أن تكون أكبر من صفر في جميع السطور.")
        if payload.get("is_oil_change"):
            cm = payload.get("current_meter")
            nm = payload.get("next_oil_change_meter")
            if cm is not None and nm is not None and float(nm) <= float(cm):
                raise ValueError("قراءة عداد الاستحقاق القادم يجب أن تكون أكبر من قراءة العداد الحالية.")
        trans_date = str(payload.get("trans_date") or dt.date.today().isoformat())

        if self.is_demo:
            t = next((x for x in self.store.transactions if x["trans_id"] == trans_id), None)  # type: ignore
            if not t:
                raise KeyError("السند غير موجود.")
            if t["is_cancelled"]:
                raise ValueError("لا يمكن تعديل سند ملغى.")
            # Compute simulated balances after reversing old lines to strictly prevent negative balance
            sim = dict(self.store.stock_balances)  # type: ignore
            for old_ln in t["lines"]:
                iid, bq = old_ln["item_id"], old_ln["base_quantity"]
                if t["trans_type"] in ("OUT", "TRANSFER") and t["from_store_id"]:
                    sim[(t["from_store_id"], iid)] = add_amount(sim.get((t["from_store_id"], iid), 0.0), bq, 3)
                if t["trans_type"] in ("IN", "TRANSFER") and t["to_store_id"]:
                    sim[(t["to_store_id"], iid)] = subtract_amount(sim.get((t["to_store_id"], iid), 0.0), bq, 3)

            built_lines = []
            for idx, ln in enumerate(lines, start=1):
                iid, uid, qty = int(ln["item_id"]), int(ln["unit_id"]), stock_quantity(ln["quantity"])
                cf = self._demo_conversion_factor(iid, uid)
                bq = product(qty, cf, 3)
                built_lines.append({"line_id": trans_id * 100 + idx, "item_id": iid, "unit_id": uid, "quantity": qty, "conversion_factor": cf, "base_quantity": bq})
                if tt in ("OUT", "TRANSFER"):
                    avail = sim.get((int(from_id), iid), 0.0)
                    if avail < bq:
                        raise ValueError(f"الرصيد المتاح غير كافٍ للصنف رقم {iid} بعد التعديل (المتاح: {avail}، المطلوب: {bq}).")
                    sim[(int(from_id), iid)] = subtract_amount(avail, bq, 3)
                if tt in ("IN", "TRANSFER"):
                    sim[(int(to_id), iid)] = add_amount(sim.get((int(to_id), iid), 0.0), bq, 3)

            # Commit atomic balances & updated header/lines
            self.store.stock_balances = sim  # type: ignore
            t.update({
                "trans_type": tt,
                "from_store_id": int(from_id) if from_id else None,
                "to_store_id": int(to_id) if to_id else None,
                "trans_date": trans_date,
                "ordered_by": str(payload.get("ordered_by") or "").strip(),
                "director_id": payload.get("director_id"),
                "directed_entity_id": payload.get("directed_entity_id"),
                "driver_id": payload.get("driver_id"),
                "sector_id": payload.get("sector_id"),
                "vehicle_id": payload.get("vehicle_id"),
                "is_oil_change": bool(payload.get("is_oil_change", False)),
                "current_meter": payload.get("current_meter"),
                "next_oil_change_meter": payload.get("next_oil_change_meter"),
                "notes": str(payload.get("notes") or "").strip(),
                "lines": built_lines,
            })
            self.store.write_audit_log("Transactions", trans_id, "EDIT", f"تعديل حركة رقم {t['trans_no']}", actor_id)
            return self.get_transaction_detail(trans_id)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            line_inserts = []
            params: List[Any] = []
            for ln in lines:
                line_inserts.append("INSERT INTO @Lines (ItemId, UnitId, Quantity) VALUES (?, ?, ?);")
                params.extend([int(ln["item_id"]), int(ln["unit_id"]), quant(stock_quantity(ln["quantity"]), 3)])
            tsql = f"""
            SET NOCOUNT ON;
            DECLARE @OutTransId INT = ?;
            DECLARE @Lines dbo.TransactionLineTVP;
            DECLARE @Attachments dbo.TransactionAttachmentTVP;
            {' '.join(line_inserts)}
            EXEC dbo.usp_SaveInventoryTransaction
                @TransId = @OutTransId OUTPUT,
                @TransNo = NULL,
                @TransType = ?,
                @FromStoreId = ?,
                @ToStoreId = ?,
                @TransDate = ?,
                @OrderedBy = ?,
                @DirectorId = ?,
                @DirectedEntityId = ?,
                @DriverId = ?,
                @SectorId = ?,
                @VehicleId = ?,
                @IsOilChange = ?,
                @CurrentMeter = ?,
                @NextMeter = ?,
                @Notes = ?,
                @UserId = ?,
                @Lines = @Lines,
                @Attachments = @Attachments,
                @AttachmentMode = 0;
            SELECT @OutTransId;
            """
            all_params = [trans_id] + params + [
                tt,
                int(from_id) if from_id else None,
                int(to_id) if to_id else None,
                trans_date,
                payload.get("ordered_by") or None,
                int(payload["director_id"]) if payload.get("director_id") else None,
                int(payload["directed_entity_id"]) if payload.get("directed_entity_id") else None,
                int(payload["driver_id"]) if payload.get("driver_id") else None,
                int(payload["sector_id"]) if payload.get("sector_id") else None,
                int(payload["vehicle_id"]) if payload.get("vehicle_id") else None,
                1 if payload.get("is_oil_change") else 0,
                float(payload["current_meter"]) if payload.get("current_meter") is not None else None,
                float(payload["next_oil_change_meter"]) if payload.get("next_oil_change_meter") is not None else None,
                payload.get("notes") or None,
                actor_id,
            ]
            cur.execute(tsql, all_params)
            row = cur.fetchone()
            finish_sql_cursor(cur)
            if row is None or int(row[0]) != trans_id:
                raise RuntimeError("تعذر تأكيد معرف الحركة المعدلة.")
            conn.commit()
        self.store.write_audit_log("Transactions", trans_id, "EDIT", f"تعديل حركة رقم {trans_id}", actor_id)
        return self.get_transaction_detail(trans_id)

    def get_transaction_nav(self, trans_id: int) -> Dict[str, Optional[int]]:
        if self.is_demo:
            ids = sorted(x["trans_id"] for x in self.store.transactions)  # type: ignore
            if not ids:
                return {"first_id": None, "prev_id": None, "next_id": None, "last_id": None}
            prev_ids = [i for i in ids if i < trans_id]
            next_ids = [i for i in ids if i > trans_id]
            return {
                "first_id": ids[0],
                "prev_id": prev_ids[-1] if prev_ids else None,
                "next_id": next_ids[0] if next_ids else None,
                "last_id": ids[-1],
            }
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT MIN(TransId), MAX(TransId) FROM dbo.Transactions;")
            r1 = cur.fetchone()
            cur.execute("SELECT MAX(TransId) FROM dbo.Transactions WHERE TransId < ?;", (trans_id,))
            prev_id = cur.fetchone()[0]
            cur.execute("SELECT MIN(TransId) FROM dbo.Transactions WHERE TransId > ?;", (trans_id,))
            next_id = cur.fetchone()[0]
            return {
                "first_id": int(r1[0]) if r1 and r1[0] else None,
                "prev_id": int(prev_id) if prev_id else None,
                "next_id": int(next_id) if next_id else None,
                "last_id": int(r1[1]) if r1 and r1[1] else None,
            }

    @financial_operation
    def cancel_transaction(self, trans_id: int, reason: str, actor_id: int, *, _lot_document_cancel: bool=False) -> None:
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValueError("سبب الإلغاء مطلوب.")
        if self.is_demo:
            t = next((x for x in self.store.transactions if x["trans_id"] == trans_id), None)  # type: ignore
            if not t:
                raise KeyError("السند غير موجود.")
            if t["is_cancelled"]:
                raise ValueError("السند ملغى بالفعل.")
            # Guard: reversing IN or TRANSFER must never produce negative stock in to_store_id
            if t["trans_type"] in ("IN", "TRANSFER") and t["to_store_id"]:
                needed_rev = {}
                for ln in t["lines"]:
                    needed_rev[ln["item_id"]] = needed_rev.get(ln["item_id"], 0.0) + float(ln["base_quantity"])
                for iid, rev_qty in needed_rev.items():
                    cur_bal = self.get_stock_balance(int(t["to_store_id"]), iid)
                    if cur_bal < rev_qty:
                        raise ValueError(f"لا يمكن إلغاء السند لأن عكس الرصيد سيؤدي إلى رصيد سالب للصنف رقم {iid} (المتاح: {cur_bal}، المطلوب عكسه: {rev_qty}).")
            # Reverse stock balances atomically
            for ln in t["lines"]:
                iid = ln["item_id"]
                bq = ln["base_quantity"]
                if t["trans_type"] in ("OUT", "TRANSFER") and t["from_store_id"]:
                    k = (t["from_store_id"], iid)
                    self.store.stock_balances[k] = add_amount(self.store.stock_balances.get(k, 0.0), bq, 3)  # type: ignore
                if t["trans_type"] in ("IN", "TRANSFER") and t["to_store_id"]:
                    k = (t["to_store_id"], iid)
                    self.store.stock_balances[k] = subtract_amount(self.store.stock_balances.get(k, 0.0), bq, 3)  # type: ignore
            t["is_cancelled"] = True
            t["cancel_reason"] = clean_reason
            self.store.write_audit_log("Transactions", trans_id, "CANCEL", f"إلغاء حركة رقم {t['trans_no']}: {clean_reason}", actor_id)
            linked_jid = self._tx_journal_map.get(int(trans_id))
            if linked_jid and self._gl_svc:
                try:
                    self._gl_svc.reverse_journal(
                        linked_jid,
                        reverse_date=t.get("trans_date") or dt.date.today().isoformat(),
                        reason=f"عكس آلي لإلغاء سند صرف داخلي ({t['trans_no']}): {clean_reason}",
                        actor_id=actor_id,
                    )
                except Exception:
                    pass
            return

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            tracked=lots.cancel_preflight(conn,trans_id,_lot_document_cancel)
            with lots.permit(conn,tracked):
                cur = conn.cursor()
                cur.execute("EXEC dbo.usp_CancelInventoryTransaction @TransId=?, @CancelReason=?, @UserId=?;", (trans_id, clean_reason, actor_id))
                finish_sql_cursor(cur)
                lots.cancel_movement(conn,trans_id,tracked,actor_id)
            conn.commit()
        self.store.write_audit_log("Transactions", trans_id, "CANCEL", f"إلغاء حركة رقم {trans_id}: {clean_reason}", actor_id)

    @catalog_write
    def add_attachment(self, trans_id: int, file_name: str, file_bytes: bytes, actor_id: int) -> Dict[str, Any]:
        if not file_bytes:
            raise ValueError("الملف فارغ.")
        if len(file_bytes) > 25 * 1024 * 1024:
            raise ValueError("حجم الملف يتجاوز الحد الأقصى المسموح به (25 ميجابايت).")
        file_name = file_name.replace("\\", "/").rsplit("/", 1)[-1].strip() or "attachment.bin"
        file_name = nvarchar(file_name, 260)
        ext = ("." + file_name.rsplit(".", 1)[-1].lower()) if "." in file_name else ".bin"
        ext = nvarchar(ext, 20)
        if self.is_demo:
            tx = next((t for t in self.store.transactions if t["trans_id"] == trans_id), None)  # type: ignore
            if not tx:
                raise KeyError("السند المخزني غير موجود.")
            if tx.get("is_cancelled"):
                raise ValueError("لا يمكن إضافة مرفق لسند ملغى.")
            new_id = max((a["attachment_id"] for a in self.store.transaction_attachments), default=0) + 1  # type: ignore
            rec = {
                "attachment_id": new_id,
                "trans_id": trans_id,
                "file_name": file_name,
                "file_extension": ext,
                "file_data": file_bytes,
                "uploaded_by": actor_id,
                "uploaded_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            self.store.transaction_attachments.append(rec)  # type: ignore
            self.store.write_audit_log("TransactionAttachments", new_id, "ADD", f"إرفاق ملف {file_name} للسند {trans_id}", actor_id)
            return {"attachment_id": new_id, "file_name": file_name, "file_extension": ext, "size_bytes": len(file_bytes)}

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT IsCancelled FROM dbo.Transactions WHERE TransId = ?;", (trans_id,))
            tx_row = cur.fetchone()
            if not tx_row:
                raise KeyError("السند المخزني غير موجود.")
            if bool(tx_row[0]):
                raise ValueError("لا يمكن إضافة مرفق لسند ملغى.")
            cur.execute(
                "INSERT INTO dbo.TransactionAttachments (TransId, FileName, FileExtension, FileData, UploadedBy) OUTPUT INSERTED.AttachmentId VALUES (?, ?, ?, ?, ?);",
                (trans_id, file_name, ext, file_bytes, actor_id),
            )
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
        self.store.write_audit_log("TransactionAttachments", new_id, "ADD", f"إرفاق ملف {file_name} للسند {trans_id}", actor_id)
        return {"attachment_id": new_id, "file_name": file_name, "file_extension": ext, "size_bytes": len(file_bytes)}

    def get_attachment_content(self, attachment_id: int, allowed_stores=None) -> Tuple[str, str, bytes]:
        if self.is_demo:
            a = next((x for x in self.store.transaction_attachments if x["attachment_id"] == attachment_id), None)  # type: ignore
            if not a:
                raise KeyError("المرفق غير موجود.")
            if allowed_stores is not None:
                parent=next((t for t in self.store.transactions if t["trans_id"]==a["trans_id"]),None)
                if not parent or not movement_allowed(allowed_stores,parent["from_store_id"],parent["to_store_id"]):
                    raise KeyError("المرفق غير موجود.")
            mime = mimetypes.guess_type(a["file_name"])[0] or "application/octet-stream"
            return a["file_name"], mime, a["file_data"]

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            predicate,scope_args=movement_predicate(allowed_stores)
            if allowed_stores is None:
                cur.execute("SELECT FileName, FileData FROM dbo.TransactionAttachments WHERE AttachmentId = ?;", (attachment_id,))
            else:
                cur.execute("SELECT A.FileName,A.FileData FROM dbo.TransactionAttachments A JOIN dbo.Transactions T ON T.TransId=A.TransId WHERE A.AttachmentId=?"+predicate+";",(attachment_id,*scope_args))
            row = cur.fetchone()
            if not row:
                raise KeyError("المرفق غير موجود.")
            fname = str(row[0])
            mime = mimetypes.guess_type(fname)[0] or "application/octet-stream"
            return fname, mime, bytes(row[1])

    # ---------------- ANNUAL INVENTORY ----------------
    def list_annual_sessions(self) -> List[Dict[str, Any]]:
        if self.is_demo:
            stores_map = {s["store_id"]: s["store_path"] for s in self.master.list_stores()}
            out = []
            for ses in reversed(self.store.annual_sessions):  # type: ignore
                lines = [l for l in self.store.annual_lines if l["inventory_id"] == ses["inventory_id"]]  # type: ignore
                out.append({
                    **ses,
                    "store_path": stores_map.get(ses["store_id"], ""),
                    "status_ar": STATUS_AR.get(ses["status"], ses["status"]),
                    "lines_count": len(lines),
                    "counted_count": sum(1 for l in lines if l["counted_quantity"] is not None),
                })
            return out

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT A.InventoryId, A.InventoryNo, A.InventoryYear, A.StoreId, ISNULL(S.StorePath, N''),
                       CONVERT(NVARCHAR(10), A.InventoryDate, 120), A.Status, ISNULL(A.Notes, N''),
                       A.AdjustmentInTransId, A.AdjustmentOutTransId,
                       (SELECT COUNT(1) FROM dbo.AnnualInventoryLines L WHERE L.InventoryId = A.InventoryId)
                FROM dbo.AnnualInventorySessions A
                LEFT JOIN dbo.vw_StorePaths S ON S.StoreId = A.StoreId
                ORDER BY A.InventoryId DESC;
                """
            )
            return [
                {
                    "inventory_id": int(r[0]), "inventory_no": str(r[1]), "inventory_year": int(r[2]),
                    "store_id": int(r[3]), "store_path": str(r[4]), "inventory_date": str(r[5]),
                    "status": str(r[6]), "status_ar": STATUS_AR.get(str(r[6]), str(r[6])),
                    "notes": str(r[7]), "adjustment_in_trans_id": r[8], "adjustment_out_trans_id": r[9],
                    "lines_count": int(r[10] or 0),
                }
                for r in cur.fetchall()
            ]

    @atomic_write
    def create_annual_session(self, inventory_year: int, store_id: int, inventory_date: str, notes: str, actor_id: int) -> Dict[str, Any]:
        inventory_date = validate_iso_date(inventory_date, "تاريخ الجرد", required=True) or ""
        self._validate_operational_store(int(store_id), "مخزن الجرد")
        if self.is_demo:
            new_id = max((x["inventory_id"] for x in self.store.annual_sessions), default=0) + 1  # type: ignore
            inv_no = f"INV-{inventory_year}-{new_id:04d}"
            ses = {
                "inventory_id": new_id,
                "inventory_no": inv_no,
                "inventory_year": int(inventory_year),
                "store_id": int(store_id),
                "inventory_date": inventory_date,
                "status": "IN_PROGRESS",
                "notes": notes.strip(),
                "adjustment_in_trans_id": None,
                "adjustment_out_trans_id": None,
                "created_by": actor_id,
            }
            self.store.annual_sessions.append(ses)  # type: ignore

            # Populate lines from current store balances
            next_lid = max((x["inventory_line_id"] for x in self.store.annual_lines), default=0) + 1  # type: ignore
            for it in self.store.items:  # type: ignore
                sys_qty = self.get_stock_balance(int(store_id), it["item_id"])
                if sys_qty > 0:
                    self.store.annual_lines.append({  # type: ignore
                        "inventory_line_id": next_lid,
                        "inventory_id": new_id,
                        "item_id": it["item_id"],
                        "unit_id": it["unit_id"],
                        "system_quantity": sys_qty,
                        "counted_quantity": None,
                        "notes": "",
                    })
                    next_lid += 1
            self.store.write_audit_log("AnnualInventorySessions", new_id, "ADD", f"بدء جلسة جرد سنوي {inv_no}", actor_id)
            return self.get_annual_session_detail(new_id)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                DECLARE @OutId INT = 0;
                EXEC dbo.usp_AnnualInventory_Create
                    @InventoryId = @OutId OUTPUT,
                    @InventoryYear = ?, @StoreId = ?, @InventoryDate = ?, @Notes = ?, @UserId = ?;
                SELECT @OutId;
                """,
                (inventory_year, store_id, inventory_date, notes or None, actor_id),
            )
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
        return self.get_annual_session_detail(new_id)

    def get_annual_session_detail(self, inventory_id: int) -> Dict[str, Any]:
        if self.is_demo:
            ses = next((x for x in self.store.annual_sessions if x["inventory_id"] == inventory_id), None)  # type: ignore
            if not ses:
                raise KeyError("جلسة الجرد غير موجودة.")
            stores_map = {s["store_id"]: s["store_path"] for s in self.master.list_stores()}
            items_map = {i["item_id"]: i for i in self.store.items}  # type: ignore
            units_map = {u["unit_id"]: u["unit_name"] for u in self.store.units}  # type: ignore
            lines = []
            surplus_count = shortage_count = matched_count = 0
            for ln in self.store.annual_lines:  # type: ignore
                if ln["inventory_id"] != inventory_id:
                    continue
                it = items_map.get(ln["item_id"], {})
                diff = None if ln["counted_quantity"] is None else round(ln["counted_quantity"] - ln["system_quantity"], 3)
                if diff is not None:
                    if diff > 0:
                        surplus_count += 1
                    elif diff < 0:
                        shortage_count += 1
                    else:
                        matched_count += 1
                i_units = [
                    {
                        "unit_id": int(iu["unit_id"]),
                        "unit_name": units_map.get(iu["unit_id"], ""),
                        "conversion_factor": float(iu.get("conversion_factor", 1.0)),
                        "is_default": bool(iu.get("is_default", False)),
                    }
                    for iu in self.store.item_units  # type: ignore
                    if iu["item_id"] == ln["item_id"] and iu.get("is_active", True)
                ]
                uname = units_map.get(ln["unit_id"], "")
                if not i_units and uname:
                    i_units = [{"unit_id": int(ln["unit_id"]), "unit_name": uname, "conversion_factor": 1.0, "is_default": True}]
                lines.append({
                    **ln,
                    "item_code": it.get("item_code", ""),
                    "item_name": it.get("item_name", ""),
                    "unit_name": uname,
                    "variance": diff,
                    "units": i_units,
                    "system_breakdown": format_unit_breakdown(ln["system_quantity"], i_units, uname),
                    "counted_breakdown": None if ln["counted_quantity"] is None else format_unit_breakdown(ln["counted_quantity"], i_units, uname),
                })
            return {
                **ses,
                "store_path": stores_map.get(ses["store_id"], ""),
                "status_ar": STATUS_AR.get(ses["status"], ses["status"]),
                "summary": {
                    "total_lines": len(lines),
                    "matched": matched_count,
                    "surplus": surplus_count,
                    "shortage": shortage_count,
                },
                "lines": lines,
            }

        sql_store: SqlServerDataStore = self.store  # type: ignore
        sessions = self.list_annual_sessions()
        ses = next((x for x in sessions if x["inventory_id"] == inventory_id), None)
        if not ses:
            raise KeyError("جلسة الجرد غير موجودة.")
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT L.InventoryLineId, L.InventoryId, L.ItemId, I.ItemCode, I.ItemName,
                       L.SystemQuantity, L.CountedQuantity, ISNULL(L.Notes, N'')
                FROM dbo.AnnualInventoryLines L
                INNER JOIN dbo.Items I ON I.ItemId = L.ItemId
                WHERE L.InventoryId = ?
                ORDER BY I.ItemCode;
                """,
                (inventory_id,),
            )
            lines = []
            surplus = shortage = matched = 0
            for r in cur.fetchall():
                sys_q = float(r[5] or 0)
                cnt_q = float(r[6]) if r[6] is not None else None
                diff = None if cnt_q is None else round(cnt_q - sys_q, 3)
                if diff is not None:
                    if diff > 0:
                        surplus += 1
                    elif diff < 0:
                        shortage += 1
                    else:
                        matched += 1
                i_units = self.master.list_item_units(int(r[2]))
                lines.append({
                    "inventory_line_id": int(r[0]), "inventory_id": int(r[1]), "item_id": int(r[2]),
                    "item_code": str(r[3]), "item_name": str(r[4]), "system_quantity": sys_q,
                    "counted_quantity": cnt_q, "variance": diff, "notes": str(r[7]),
                    "units": i_units,
                    "system_breakdown": format_unit_breakdown(sys_q, i_units),
                    "counted_breakdown": None if cnt_q is None else format_unit_breakdown(cnt_q, i_units),
                })
        return {**ses, "summary": {"total_lines": len(lines), "matched": matched, "surplus": surplus, "shortage": shortage}, "lines": lines}

    @atomic_write
    def save_annual_line(self, inventory_line_id: int, counted_quantity: float, notes: str, actor_id: int) -> None:
        notes = nvarchar(notes, 500)
        counted_quantity = exact_stock_input(counted_quantity, nonnegative=True)
        if self.is_demo:
            ln = next((x for x in self.store.annual_lines if x["inventory_line_id"] == inventory_line_id), None)  # type: ignore
            if not ln:
                raise KeyError("سطر الجرد غير موجود.")
            session = next((s for s in self.store.annual_sessions if s["inventory_id"] == ln["inventory_id"]), None)
            if not session or session["status"] in ("APPROVED", "CLOSED", "CANCELLED"):
                raise ValueError("لا يمكن تعديل جرد مغلق أو ملغى.")
            ln["counted_quantity"] = float(counted_quantity)
            ln["notes"] = notes.strip()
            return
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("EXEC dbo.usp_AnnualInventory_SaveLine @InventoryLineId=?, @CountedQuantity=?, @Notes=?, @UserId=?;", (inventory_line_id, counted_quantity, notes or None, actor_id))
            finish_sql_cursor(cur)

    @financial_operation
    def transition_annual_session(self, inventory_id: int, action: str, notes: str, actor_id: int, *, lot_counts=None, lot_evidence=None) -> Dict[str, Any]:
        if lot_counts and (self.is_demo or action!="approve"):
            raise ValueError("تسوية التشغيلات متاحة فقط عند اعتماد جرد SQL.")
        if self.is_demo:
            ses = next((x for x in self.store.annual_sessions if x["inventory_id"] == inventory_id), None)  # type: ignore
            if not ses:
                raise KeyError("جلسة الجرد غير موجودة.")
            if action == "review":
                if ses["status"] not in ("DRAFT", "IN_PROGRESS"):
                    raise ValueError("لا يمكن إرسال الجلسة للمراجعة في حالتها الحالية.")
                ses["status"] = "IN_REVIEW"
                self.store.write_audit_log("AnnualInventorySessions", inventory_id, "REVIEW", f"إرسال جرد {ses['inventory_no']} للمراجعة", actor_id)
            elif action == "approve":
                if ses["status"] not in ("IN_PROGRESS", "IN_REVIEW"):
                    raise ValueError("لا يمكن اعتماد الجلسة في حالتها الحالية.")
                lines = [l for l in self.store.annual_lines if l["inventory_id"] == inventory_id and l["counted_quantity"] is not None]  # type: ignore
                surplus_lines = [{"item_id": l["item_id"], "unit_id": l["unit_id"], "quantity": round(l["counted_quantity"] - l["system_quantity"], 3)} for l in lines if l["counted_quantity"] > l["system_quantity"]]
                shortage_lines = [{"item_id": l["item_id"], "unit_id": l["unit_id"], "quantity": round(l["system_quantity"] - l["counted_quantity"], 3)} for l in lines if l["counted_quantity"] < l["system_quantity"]]
                if surplus_lines:
                    adj_in = self.save_transaction({"trans_type": "IN", "to_store_id": ses["store_id"], "trans_date": ses["inventory_date"], "ordered_by": f"تسوية زيادة جرد {ses['inventory_no']}", "notes": notes, "_skip_gl_autopost": True, "lines": surplus_lines}, actor_id)
                    ses["adjustment_in_trans_id"] = adj_in["trans_id"]
                if shortage_lines:
                    adj_out = self.save_transaction({"trans_type": "OUT", "from_store_id": ses["store_id"], "trans_date": ses["inventory_date"], "ordered_by": f"تسوية عجز جرد {ses['inventory_no']}", "notes": notes, "_skip_gl_autopost": True, "lines": shortage_lines}, actor_id)
                    ses["adjustment_out_trans_id"] = adj_out["trans_id"]
                if surplus_lines or shortage_lines:
                    v_jv = self._post_inventory_variance_journal(
                        inventory_id, ses["inventory_no"], int(ses["store_id"]), ses["inventory_date"], surplus_lines, shortage_lines, actor_id
                    )
                    if v_jv:
                        ses["variance_journal_id"] = v_jv["journal_id"]
                        ses["variance_journal_no"] = v_jv["journal_no"]
                ses["status"] = "APPROVED"
                self.store.write_audit_log("AnnualInventorySessions", inventory_id, "APPROVE", f"اعتماد وإغلاق جرد {ses['inventory_no']}", actor_id)
            elif action == "cancel":
                if ses["status"] == "APPROVED":
                    raise ValueError("لا يمكن إلغاء جلسة جرد معتمدة ومغلقة.")
                ses["status"] = "CANCELLED"
                self.store.write_audit_log("AnnualInventorySessions", inventory_id, "CANCEL", f"إلغاء جرد {ses['inventory_no']}: {notes}", actor_id)
            else:
                raise ValueError("إجراء غير معروف.")
            return self.get_annual_session_detail(inventory_id)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        variance = None
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if action == "review":
                cur.execute("EXEC dbo.usp_AnnualInventory_SendToReview @InventoryId=?, @UserId=?;", (inventory_id, actor_id))
                finish_sql_cursor(cur)
            elif action == "approve":
                # The legacy procedure computes deltas from the current stock under
                # the outer SERIALIZABLE posting transaction, not from stale counts.
                finish_sql_cursor(cur)
                tracked,allocations=lots.prepare_annual(conn,inventory_id,lot_counts,lot_evidence)
                with lots.permit(conn,tracked):
                    cur=conn.cursor()
                    cur.execute("EXEC dbo.usp_AnnualInventory_ApproveAndClose @InventoryId=?, @UserId=?, @CloseNotes=?;", (inventory_id, actor_id, notes or None))
                    finish_sql_cursor(cur)
                    lots.apply_annual(conn,inventory_id,tracked,allocations,lot_evidence,actor_id)
                if tracked:
                    self.store.write_audit_log("AnnualInventory",inventory_id,"APPROVE",f"Lot count evidence: {lot_evidence}; tracked scopes={len(tracked)}",actor_id,conn=conn)
                cur = conn.cursor()
                cur.execute("SELECT InventoryNo, StoreId, CONVERT(nvarchar(10),InventoryDate,23) FROM dbo.AnnualInventorySessions WHERE InventoryId=?", (inventory_id,))
                header = cur.fetchone()
                finish_sql_cursor(cur)
                if not header:
                    raise KeyError("جلسة الجرد غير موجودة.")
                cur = conn.cursor()
                cur.execute("SELECT ItemId, UnitId, AdjustmentQuantity FROM dbo.AnnualInventoryLines WHERE InventoryId=? AND AdjustmentQuantity<>0", (inventory_id,))
                changes = cur.fetchall()
                finish_sql_cursor(cur)
                surplus = [{"item_id": int(i), "unit_id": int(u), "quantity": float(q)} for i,u,q in changes if q>0]
                shortage = [{"item_id": int(i), "unit_id": int(u), "quantity": float(-q)} for i,u,q in changes if q<0]
                variance = self._post_inventory_variance_journal(inventory_id, str(header[0]), int(header[1]), str(header[2]), surplus, shortage, actor_id)
            elif action == "cancel":
                cur.execute("EXEC dbo.usp_AnnualInventory_Cancel @InventoryId=?, @CancelReason=?, @UserId=?;", (inventory_id, notes or "إلغاء من الويب", actor_id))
                finish_sql_cursor(cur)
            else:
                raise ValueError("إجراء غير معروف.")
            conn.commit()
        detail = self.get_annual_session_detail(inventory_id)
        if variance:
            detail["variance_journal_id"] = variance["journal_id"]
            detail["variance_journal_no"] = variance["journal_no"]
        return detail

    # ------------------------------------------------------------------ #
    # v11.0 MOBILE BARCODE LOOKUP & ATOMIC SCAN-INCREMENT INVENTORY
    # ------------------------------------------------------------------ #
    def get_item_by_code(self, code: str, store_id: Optional[int] = None) -> Dict[str, Any]:
        norm = (code or "").strip()
        if not norm:
            raise ValueError("يرجى إدخال أو مسح كود الصنف.")
        norm_upper = norm.upper()
        if self.is_demo:
            matches = [i for i in self.store.items if str(i.get("item_code", "")).strip().upper() == norm_upper]  # type: ignore
            if len(matches) > 1:
                raise ValueError("كود الصنف غير فريد؛ يرجى تصحيح دليل الأصناف قبل استخدامه.")
            it = matches[0] if matches else None
            if not it:
                raise KeyError(f"لم يتم العثور على صنف بالكود: {norm}")
            if not it.get("is_active", True):
                raise ValueError(f"الصنف ({it['item_name']}) موقوف حالياً ولا يمكن استخدامه.")
            u_map = {u["unit_id"]: u["unit_name"] for u in self.store.units}  # type: ignore
            units = [
                {
                    "unit_id": iu["unit_id"],
                    "unit_name": u_map.get(iu["unit_id"], ""),
                    "conversion_factor": float(iu.get("conversion_factor", 1.0)),
                    "is_default": bool(iu.get("is_default", False)),
                }
                for iu in self.store.item_units if iu["item_id"] == it["item_id"]  # type: ignore
            ]
            if not units:
                units = [{"unit_id": it["unit_id"], "unit_name": u_map.get(it["unit_id"], ""), "conversion_factor": 1.0, "is_default": True}]
            bal = self.get_stock_balance(int(store_id), int(it["item_id"])) if store_id else None
            return {
                "item_id": int(it["item_id"]),
                "item_code": str(it["item_code"]),
                "item_name": str(it["item_name"]),
                "unit_id": int(it["unit_id"]),
                "unit_name": u_map.get(it["unit_id"], ""),
                "is_active": True,
                "units": units,
                "balance": bal,
            }

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT TOP (2) I.ItemId, I.ItemCode, I.ItemName, I.UnitId, ISNULL(U.UnitName, N''), I.IsActive
                FROM dbo.Items I
                LEFT JOIN dbo.Units U ON U.UnitId = I.UnitId
                WHERE UPPER(LTRIM(RTRIM(I.ItemCode))) = UPPER(?)
                """,
                (norm,),
            )
            matches = cur.fetchall()
            if len(matches) > 1:
                raise ValueError("كود الصنف غير فريد؛ يرجى تصحيح دليل الأصناف قبل استخدامه.")
            r = matches[0] if matches else None
            if not r:
                raise KeyError(f"لم يتم العثور على صنف بالكود: {norm}")
            if not bool(r[5]):
                raise ValueError(f"الصنف ({r[2]}) موقوف حالياً ولا يمكن استخدامه.")
            item_id = int(r[0])
            cur.execute(
                """
                SELECT IU.UnitId, U.UnitName, IU.ConversionFactor, IU.IsDefault
                FROM dbo.ItemUnits IU
                INNER JOIN dbo.Units U ON U.UnitId = IU.UnitId
                WHERE IU.ItemId = ?
                ORDER BY IU.IsDefault DESC, IU.ConversionFactor ASC
                """,
                (item_id,),
            )
            units = [
                {"unit_id": int(ur[0]), "unit_name": str(ur[1]), "conversion_factor": float(ur[2]), "is_default": bool(ur[3])}
                for ur in cur.fetchall()
            ]
            if not units:
                units = [{"unit_id": int(r[3]), "unit_name": str(r[4]), "conversion_factor": 1.0, "is_default": True}]
            bal = self.get_stock_balance(int(store_id), item_id) if store_id else None
            return {
                "item_id": item_id,
                "item_code": str(r[1]),
                "item_name": str(r[2]),
                "unit_id": int(r[3]),
                "unit_name": str(r[4]),
                "is_active": True,
                "units": units,
                "balance": bal,
            }

    @atomic_write
    def scan_increment_annual_line(
        self,
        inventory_id: int,
        item_code: str,
        delta: Optional[float] = None,
        set_qty: Optional[float] = None,
        actor_id: int = 0,
    ) -> Dict[str, Any]:
        norm = (item_code or "").strip()
        if not norm:
            raise ValueError("يرجى مسح أو إدخال كود الصنف.")
        if set_qty is not None:
            new_set = exact_stock_input(set_qty, nonnegative=True)
            delta_val = None
        else:
            delta_val = exact_stock_input(1 if delta is None else delta)
            if delta_val == 0:
                raise ValueError("مقدار التعديل يجب ألا يساوي صفراً.")
            new_set = None

        item = self.get_item_by_code(norm)
        item_id = int(item["item_id"])

        if self.is_demo:
            ses = next((x for x in self.store.annual_sessions if x["inventory_id"] == inventory_id), None)  # type: ignore
            if not ses:
                raise KeyError("جلسة الجرد غير موجودة.")
            if ses["status"] in ("APPROVED", "CLOSED", "CANCELLED"):
                raise ValueError("لا يمكن الجرد أو التعديل على جلسة جرد معتمدة أو ملغاة.")
            ln = next((x for x in self.store.annual_lines if x["inventory_id"] == inventory_id and x["item_id"] == item_id), None)  # type: ignore
            if not ln:
                raise KeyError(f"الصنف ({item['item_name']}) غير مدرج في جلسة الجرد الحالية.")
            cur_q = float(ln["counted_quantity"]) if ln.get("counted_quantity") is not None else 0.0
            if new_set is not None:
                final_q = round(new_set, 3)
            else:
                final_q = add_amount(cur_q, delta_val, 3)
                if final_q < 0:
                    raise ValueError("لا يمكن إنقاص الكمية الفعلية إلى قيمة سالبة.")
            ln["counted_quantity"] = final_q
            sys_q = float(ln["system_quantity"] or 0.0)
            diff = subtract_amount(final_q, sys_q, 3)
            self.store.write_audit_log("AnnualInventoryLines", ln["inventory_line_id"], "SCAN", f"جرد بالباركود {item['item_code']} -> {final_q}", actor_id)
            return {
                "inventory_line_id": int(ln["inventory_line_id"]),
                "inventory_id": int(inventory_id),
                "item_id": item_id,
                "item_code": item["item_code"],
                "item_name": item["item_name"],
                "system_quantity": sys_q,
                "counted_quantity": final_q,
                "counted_breakdown": format_unit_breakdown(final_q, self.master.list_item_units(item_id)),
                "variance": diff,
            }

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT Status FROM dbo.AnnualInventorySessions WHERE InventoryId = ?", (inventory_id,))
            srow = cur.fetchone()
            if not srow:
                raise KeyError("جلسة الجرد غير موجودة.")
            if str(srow[0] or "").upper() in ("APPROVED", "CLOSED", "CANCELLED"):
                raise ValueError("لا يمكن الجرد أو التعديل على جلسة جرد معتمدة أو ملغاة.")

            if new_set is not None:
                cur.execute(
                    """
                    UPDATE dbo.AnnualInventoryLines
                    SET CountedQuantity = ?
                    OUTPUT INSERTED.InventoryLineId, INSERTED.SystemQuantity, INSERTED.CountedQuantity
                    WHERE InventoryId = ? AND ItemId = ?
                    """,
                    (round(new_set, 3), inventory_id, item_id),
                )
            else:
                # Atomic concurrency-safe increment/decrement preventing negative CountedQuantity
                cur.execute(
                    """
                    SELECT InventoryLineId, ISNULL(CountedQuantity, 0)
                    FROM dbo.AnnualInventoryLines WITH (UPDLOCK, ROWLOCK)
                    WHERE InventoryId = ? AND ItemId = ?
                    """,
                    (inventory_id, item_id),
                )
                lrow = cur.fetchone()
                if not lrow:
                    raise KeyError(f"الصنف ({item['item_name']}) غير مدرج في جلسة الجرد الحالية.")
                if decimal_value(lrow[1]) + decimal_value(delta_val) < 0:
                    raise ValueError("لا يمكن إنقاص الكمية الفعلية إلى قيمة سالبة.")
                cur.execute(
                    """
                    UPDATE dbo.AnnualInventoryLines
                    SET CountedQuantity = ROUND(ISNULL(CountedQuantity, 0) + ?, 3)
                    OUTPUT INSERTED.InventoryLineId, INSERTED.SystemQuantity, INSERTED.CountedQuantity
                    WHERE InventoryId = ? AND ItemId = ?
                    """,
                    (quant(delta_val, 3), inventory_id, item_id),
                )
            urow = cur.fetchone()
            if not urow:
                raise KeyError(f"الصنف ({item['item_name']}) غير مدرج في جلسة الجرد الحالية.")
            finish_sql_cursor(cur)
            line_id = int(urow[0])
            sys_q = float(urow[1] or 0.0)
            final_q = float(urow[2] or 0.0)
            sql_store.write_audit_log("AnnualInventoryLines", line_id, "SCAN", f"جرد بالباركود {item['item_code']} -> {final_q}", actor_id)
            return {
                "inventory_line_id": line_id,
                "inventory_id": int(inventory_id),
                "item_id": item_id,
                "item_code": item["item_code"],
                "item_name": item["item_name"],
                "system_quantity": sys_q,
                "counted_quantity": final_q,
                "counted_breakdown": format_unit_breakdown(final_q, self.master.list_item_units(item_id)),
                "variance": subtract_amount(final_q, sys_q, 3),
            }

