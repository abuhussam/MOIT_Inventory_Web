"""Phase 4 Reports Center, Vehicle Oil Due, Print Settings & Clean RTL Excel Export.

Supports both live SQL Server (vw_StockBalancesDetailed, usp_Report_*Paged,
usp_Report_VehicleOilDue, ReportHeaderSettings, ReportFooterSignatories,
UserReportColumnSettings) and DemoDataStore.
"""
from __future__ import annotations
from .unit_utils import format_unit_breakdown

import base64
import datetime as dt
import io
from typing import Any, Dict, List, Optional

from .db import DataStore, DemoDataStore, SqlServerDataStore
from .validators import validate_date_range
from .master_store import MasterDataService
from .ops_store import OperationsService, TYPE_AR

REPORT_COLUMNS_DEF: Dict[str, List[Dict[str, str]]] = {
    "StockBalances": [
        {"key": "store_path", "label": "المخزن"},
        {"key": "item_name", "label": "اسم الصنف"},
        {"key": "category_path", "label": "التصنيف"},
        {"key": "unit_name", "label": "الوحدة الأساسية"},
        {"key": "quantity", "label": "الرصيد الحالي"},
        {"key": "unit_breakdown", "label": "التفصيل بالوحدات"},
    ],
    "TransactionsSummary": [
        {"key": "trans_no", "label": "رقم السند"},
        {"key": "trans_type_ar", "label": "النوع"},
        {"key": "trans_date", "label": "التاريخ"},
        {"key": "from_store", "label": "من مخزن"},
        {"key": "to_store", "label": "إلى مخزن"},
        {"key": "ordered_by", "label": "الموجه / الجهة"},
        {"key": "lines_count", "label": "عدد الأصناف"},
        {"key": "user_name", "label": "المستخدم"},
    ],
    "ItemMovement": [
        {"key": "trans_no", "label": "رقم السند"},
        {"key": "trans_type_ar", "label": "النوع"},
        {"key": "trans_date", "label": "التاريخ"},
        {"key": "store_path", "label": "المخزن"},
        {"key": "in_qty", "label": "وارد"},
        {"key": "out_qty", "label": "صادر"},
        {"key": "running_balance", "label": "الرصيد التراكمي"},
        {"key": "ordered_by", "label": "الجهة / الملاحظة"},
    ],
    "VehicleOilDue": [
        {"key": "unique_no", "label": "الرقم المميز"},
        {"key": "vehicle_type", "label": "نوع المركبة"},
        {"key": "model", "label": "الموديل"},
        {"key": "last_oil_date", "label": "آخر تغيير زيت"},
        {"key": "current_meter", "label": "العداد الحالي (كم)"},
        {"key": "next_due_meter", "label": "استحقاق التغيير (كم)"},
        {"key": "remaining_km", "label": "المتبقي (كم)"},
        {"key": "status_ar", "label": "الحالة"},
    ],
}



_EXCEL_FORMULA_PREFIXES = ('=', '+', '-', '@', '\t', '\r')

def _safe_excel_val(val: Any) -> Any:
    if isinstance(val, str) and val and val[0] in _EXCEL_FORMULA_PREFIXES:
        return "'" + val
    return val

class ReportsService:
    def __init__(self, store: DataStore, master: MasterDataService, ops: OperationsService):
        self.store = store
        self.master = master
        self.ops = ops
        self.is_demo = isinstance(store, DemoDataStore)
        if self.is_demo:
            self._init_demo_report_settings()

    def _init_demo_report_settings(self) -> None:
        s: DemoDataStore = self.store  # type: ignore
        if hasattr(s, "_reports_ready"):
            return
        s._reports_ready = True  # type: ignore
        s.report_header = {  # type: ignore
            "company_name": "اسم المؤسسة / الجهة",
            "system_name": "نظام إدارة المخازن والأرشفة الإلكتروني",
            "report_header_title": "تقرير مخزني رسمي",
            "address_line": "العنوان الرئيسي",
            "phone_number": "02-240000",
            "email_address": "inventory@organization.local",
            "footer_text": "وثيقة صادرة آلياً من نظام إدارة المخازن والأرشفة الإلكتروني",
            "logo_data_url": "",
        }
        s.report_signatories = [  # type: ignore
            {"signatory_id": 1, "title": "أمين المخزن", "person_name": "أحمد علي المخزنجي", "display_order": 1},
            {"signatory_id": 2, "title": "مدير إدارة المخازن", "person_name": "خالد سالم الإداري", "display_order": 2},
            {"signatory_id": 3, "title": "المدير العام للشؤون المالية", "person_name": "يعتمد", "display_order": 3},
        ]
        # (user_id, report_name) -> {column_key: bool}
        s.user_column_settings: Dict[tuple, Dict[str, bool]] = {}  # type: ignore

    # ---------------- 1. STOCK BALANCES ----------------

    def _get_all_item_units_map(self) -> Dict[int, List[Dict[str, Any]]]:
        if self.is_demo:
            umap = {u["unit_id"]: u["unit_name"] for u in self.store.units}  # type: ignore
            out: Dict[int, List[Dict[str, Any]]] = {}
            for iu in self.store.item_units:  # type: ignore
                if not iu.get("is_active", True):
                    continue
                out.setdefault(int(iu["item_id"]), []).append({
                    "unit_id": int(iu["unit_id"]),
                    "unit_name": umap.get(iu["unit_id"], ""),
                    "conversion_factor": float(iu.get("conversion_factor", 1.0)),
                    "is_default": bool(iu.get("is_default", False)),
                })
            return out
        sql_store: SqlServerDataStore = self.store  # type: ignore
        out = {}
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT IU.ItemId, IU.UnitId, U.UnitName, IU.ConversionFactor, IU.IsDefault
                FROM dbo.ItemUnits IU
                INNER JOIN dbo.Units U ON U.UnitId = IU.UnitId
                WHERE IU.IsActive = 1;
                """
            )
            for r in cur.fetchall():
                out.setdefault(int(r[0]), []).append({
                    "unit_id": int(r[1]),
                    "unit_name": str(r[2]),
                    "conversion_factor": float(r[3] or 1.0),
                    "is_default": bool(r[4]),
                })
        return out

    def report_stock_balances(
        self,
        store_id: Optional[int] = None,
        category_id: Optional[int] = None,
        search: str = "",
        balance_filter: str = "ALL",  # ALL | POSITIVE | ZERO | NEGATIVE
        item_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        if self.is_demo:
            stores_map = {s["store_id"]: s["store_path"] for s in self.master.list_stores()}
            items_list = self.master.list_items()
            items_map = {i["item_id"]: i for i in items_list}
            iu_map = self._get_all_item_units_map()
            q = search.strip().lower()
            rows = []
            for (sid, iid), qty in self.store.stock_balances.items():  # type: ignore
                if item_id is not None and iid != item_id:
                    continue
                if store_id and sid != store_id:
                    continue
                it = items_map.get(iid)
                if not it:
                    continue
                if category_id and it["category_id"] != category_id:
                    continue
                if balance_filter == "POSITIVE" and qty <= 0:
                    continue
                if balance_filter == "ZERO" and qty != 0:
                    continue
                if balance_filter == "NEGATIVE" and qty >= 0:
                    continue
                sp = stores_map.get(sid, "")
                if q and q not in it["item_name"].lower() and q not in sp.lower() and q not in it["category_path"].lower():
                    continue
                rows.append({
                    "store_path": sp,
                    "item_name": it["item_name"],
                    "category_path": it["category_path"],
                    "unit_name": it["unit_name"],
                    "quantity": round(float(qty), 3),
                    "unit_breakdown": format_unit_breakdown(qty, iu_map.get(iid, []), it["unit_name"]),
                })
            rows.sort(key=lambda r: (r["store_path"], r["item_name"]))
            total_qty = round(sum(r["quantity"] for r in rows), 3)
            return {"rows": rows, "total_count": len(rows), "total_quantity": total_qty}

        sql_store: SqlServerDataStore = self.store  # type: ignore
        q = search.strip()
        sql = """
        SELECT StorePath, ItemName, ISNULL(CategoryPath, N''), ISNULL(UnitName, N''), Quantity, ItemId
        FROM dbo.vw_StockBalancesDetailed
        WHERE (? IS NULL OR StoreId = ?)
          AND (? IS NULL OR CategoryId = ?)
          AND (? IS NULL OR ItemId = ?)
          AND (? = N'' OR ItemName LIKE N'%' + ? + N'%' OR StorePath LIKE N'%' + ? + N'%')
          AND (
               ? = N'ALL'
            OR (? = N'POSITIVE' AND Quantity > 0)
            OR (? = N'ZERO' AND Quantity = 0)
            OR (? = N'NEGATIVE' AND Quantity < 0)
          )
        ORDER BY StorePath, ItemName;
        """
        bf = balance_filter.upper()
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, (store_id, store_id, category_id, category_id, item_id, item_id, q, q, q, bf, bf, bf, bf))
            iu_map = self._get_all_item_units_map()
            rows = [
                {
                    "store_path": str(r[0]), "item_name": str(r[1]), "category_path": str(r[2]),
                    "unit_name": str(r[3]), "quantity": round(float(r[4] or 0), 3),
                    "unit_breakdown": format_unit_breakdown(float(r[4] or 0), iu_map.get(int(r[5]), []), str(r[3])),
                }
                for r in cur.fetchall()
            ]
        return {"rows": rows, "total_count": len(rows), "total_quantity": round(sum(r["quantity"] for r in rows), 3)}

    # ---------------- 2. TRANSACTIONS SUMMARY (PAGED) ----------------
    def report_transactions_summary(
        self,
        date_from: str,
        date_to: str,
        trans_type: str = "ALL",
        store_id: Optional[int] = None,
        oil_only: bool = False,
        vehicle_id: Optional[int] = None,
        driver_id: Optional[int] = None,
        sector_id: Optional[int] = None,
        director_id: Optional[int] = None,
        entity_id: Optional[int] = None,
        page: int = 1,
        page_size: Optional[int] = 50,
    ) -> Dict[str, Any]:
        d_from, d_to = validate_date_range(date_from, date_to)
        date_from, date_to = d_from or date_from, d_to or date_to
        tt = "" if trans_type.upper() == "ALL" else trans_type.upper()
        if self.is_demo:
            raw_by_id = {x["trans_id"]: x for x in self.store.transactions}  # type: ignore
            all_tx = self.ops.list_transactions(trans_type=tt, store_id=store_id, include_cancelled=False, limit=len(raw_by_id))
            all_tx.sort(key=lambda t: (t["trans_date"], t["trans_id"]), reverse=True)
            filtered = []
            for t in all_tx:
                raw = raw_by_id.get(t["trans_id"], {})
                if not (date_from <= t["trans_date"] <= date_to):
                    continue
                if oil_only and not t["is_oil_change"]:
                    continue
                if vehicle_id and raw.get("vehicle_id") != vehicle_id:
                    continue
                if driver_id and raw.get("driver_id") != driver_id:
                    continue
                if sector_id and raw.get("sector_id") != sector_id:
                    continue
                if director_id and raw.get("director_id") != director_id:
                    continue
                if entity_id and raw.get("directed_entity_id") != entity_id:
                    continue
                filtered.append(t)
            total = len(filtered)
            total_lines = sum(int(x.get("lines_count") or 0) for x in filtered)
            rows = filtered if page_size is None else filtered[(page - 1) * page_size:page * page_size]
            return {"rows": rows, "total_count": total, "total_lines": total_lines, "page": page, "page_size": page_size}

        # The legacy procedure caps pages at 1000 and returns no total.
        # Reuse its existing detailed view with one fixed, parameterized filter
        # for both paging and complete export; exclude cancelled rows as Demo does.
        where = ["V.TransDate>=?", "V.TransDate<=?", "V.IsCancelled=0"]
        params = [date_from, date_to]
        if tt:
            where.append("V.TransType=?")
            params.append(tt)
        if store_id:
            where.append("(V.FromStoreId=? OR V.ToStoreId=?)")
            params.extend((store_id, store_id))
        if oil_only:
            where.append("V.IsOilChange=1")
        for column, value in (("VehicleId", vehicle_id), ("DriverId", driver_id),
                              ("SectorId", sector_id), ("DirectorId", director_id),
                              ("DirectedEntityId", entity_id)):
            if value:
                where.append("V." + column + "=?")
                params.append(value)
        source = " FROM dbo.vw_TransactionSummaryDetailed V WHERE " + " AND ".join(where)
        sql = """SELECT V.TransId,V.TransNo,V.TransTypeName,V.TransDate,
                        V.FromStorePath,V.ToStorePath,COALESCE(NULLIF(V.DisplayDirectorName,N''),V.DirectedEntityName),V.LinesCount,V.CreatedByName,
                        COUNT_BIG(*) OVER() AS TotalCount,
                        SUM(CONVERT(bigint,V.LinesCount)) OVER() AS TotalLines""" + source + " ORDER BY V.TransDate DESC,V.TransId DESC"
        args = list(params)
        if page_size is not None:
            sql += " OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"
            args.extend(((page - 1) * page_size, page_size))
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, tuple(args))
            raw_rows = cur.fetchall()
            if raw_rows:
                total, total_lines = int(raw_rows[0][9]), int(raw_rows[0][10] or 0)
            elif page > 1 and page_size is not None:
                # Out-of-range page still reports the actual total.
                cur.execute("SELECT COUNT_BIG(*),COALESCE(SUM(CONVERT(bigint,V.LinesCount)),0)" + source, tuple(params))
                counts = cur.fetchone()
                total, total_lines = int(counts[0]), int(counts[1])
            else:
                total, total_lines = 0, 0
            rows = [{"trans_no": str(r[1] or ""), "trans_type_ar": str(r[2] or ""),
                     "trans_date": str(r[3] or "")[:10], "from_store": str(r[4] or ""),
                     "to_store": str(r[5] or ""), "ordered_by": str(r[6] or ""),
                     "lines_count": int(r[7] or 0), "user_name": str(r[8] or "")}
                    for r in raw_rows]
        return {"rows": rows, "total_count": total, "total_lines": total_lines, "page": page, "page_size": page_size}

    # ---------------- 3. ITEM MOVEMENT WITH OPENING BALANCE ----------------
    def report_item_movement(
        self,
        item_id: int,
        date_from: str,
        date_to: str,
        store_id: Optional[int] = None,
        page: int = 1,
        page_size: Optional[int] = 100,
        latest_first: bool = False,
        _reference: bool = False,
    ) -> Dict[str, Any]:
        d_from, d_to = validate_date_range(date_from, date_to)
        date_from, date_to = d_from or date_from, d_to or date_to
        if self.is_demo:
            stores_map = {s["store_id"]: s["store_path"] for s in self.master.list_stores()}
            opening = 0.0
            period_events = []
            for t in sorted(self.store.transactions, key=lambda x: (x["trans_date"], x["trans_id"])):  # type: ignore
                if t["is_cancelled"]:
                    continue
                for ln in t["lines"]:
                    if ln["item_id"] != item_id:
                        continue
                    bq = float(ln["base_quantity"])
                    in_q = 0.0
                    out_q = 0.0
                    sp = ""
                    if t["trans_type"] == "IN" and (not store_id or t["to_store_id"] == store_id):
                        in_q = bq
                        sp = stores_map.get(t["to_store_id"], "")
                    elif t["trans_type"] == "OUT" and (not store_id or t["from_store_id"] == store_id):
                        out_q = bq
                        sp = stores_map.get(t["from_store_id"], "")
                    elif t["trans_type"] == "TRANSFER":
                        if store_id and t["to_store_id"] == store_id:
                            in_q = bq
                            sp = stores_map.get(t["to_store_id"], "")
                        elif store_id and t["from_store_id"] == store_id:
                            out_q = bq
                            sp = stores_map.get(t["from_store_id"], "")
                        elif not store_id:
                            in_q = bq
                            out_q = bq
                            sp = f"{stores_map.get(t['from_store_id'], '')} → {stores_map.get(t['to_store_id'], '')}"
                    else:
                        continue

                    if t["trans_date"] < date_from:
                        opening += (in_q - out_q)
                    elif date_from <= t["trans_date"] <= date_to:
                        period_events.append({
                            "trans_no": t["trans_no"],
                            "trans_type_ar": TYPE_AR.get(t["trans_type"], t["trans_type"]),
                            "trans_type": t["trans_type"],
                            "trans_date": t["trans_date"],
                            "store_path": sp,
                            "in_qty": round(in_q, 3),
                            "out_qty": round(out_q, 3),
                            "ordered_by": t.get("ordered_by") or t.get("notes") or "",
                        })
            running = round(opening, 3)
            item_units = self.master.list_item_units(item_id)
            it_obj = next((i for i in self.master.list_items(include_inactive=True) if i["item_id"] == item_id), None)
            base_u = it_obj["unit_name"] if it_obj else ""
            for ev in period_events:
                running = round(running + ev["in_qty"] - ev["out_qty"], 3)
                ev["running_balance"] = running
                ev["running_balance_breakdown"] = format_unit_breakdown(running, item_units, base_u)
            ordered = list(reversed(period_events)) if latest_first else period_events
            page_rows = ordered if page_size is None else ordered[(page - 1) * page_size:page * page_size]
            return {
                "opening_balance": round(opening, 3),
                "opening_breakdown": format_unit_breakdown(opening, item_units, base_u),
                "closing_balance": running,
                "closing_breakdown": format_unit_breakdown(running, item_units, base_u),
                "total_count": len(period_events),
                "rows": page_rows,
                "page": page, "page_size": page_size,
            }

        if page_size is not None and not _reference:
            return self._report_movement_page(item_id, date_from, date_to, store_id, page, page_size, latest_first)

        # Reuse the existing unpaged accounting procedure; its paged wrapper
        # already materializes the complete movement but drops global totals.
        # Keep materialization in SQL and transfer only the requested page,
        # except for an explicit print/export. No persistent schema changes.
        create_sql = """
            SET NOCOUNT ON;
            DECLARE @ReportMovement TABLE (
                TransId INT, LineId INT, TransNo NVARCHAR(50), TransTypeName NVARCHAR(50),
                TransType NVARCHAR(20), TransDate DATE, FromStoreId INT NULL,
                FromStorePath NVARCHAR(MAX), ToStoreId INT NULL, ToStorePath NVARCHAR(MAX),
                ItemId INT, ItemCode NVARCHAR(100), ItemName NVARCHAR(200), UnitId INT,
                UnitName NVARCHAR(100), Quantity DECIMAL(18,3), ConversionFactor DECIMAL(18,3),
                BaseQuantity DECIMAL(18,3), InQuantity DECIMAL(18,3), OutQuantity DECIMAL(18,3),
                RunningBalance DECIMAL(18,3), OrderedBy NVARCHAR(200), Notes NVARCHAR(MAX),
                IsCancelled BIT, IsOpeningRow BIT);
        """
        populate_sql = """
            INSERT INTO @ReportMovement
            EXEC dbo.usp_Report_ItemMovementWithOpeningBalance
                @ItemId=?, @StoreId=?, @DateFrom=?, @DateTo=?;
        """
        # Return totals and details as ONE result. In particular an empty or
        # out-of-range page still yields one aggregate row, even on drivers
        # that expose no second result set after INSERT EXEC.
        order = "TransDate DESC,TransId DESC,LineId DESC" if latest_first else "TransDate,TransId,LineId"
        interval = "D.position_no > ? AND D.position_no <= ?" if page_size is not None else "1=1"
        params = ((page - 1) * page_size, page * page_size) if page_size is not None else ()
        sql = f"""
            ;WITH Totals AS (
                SELECT COUNT_BIG(CASE WHEN IsOpeningRow=0 THEN 1 END) AS TotalCount,
                    COALESCE(MAX(CASE WHEN IsOpeningRow=1 THEN RunningBalance END),0) AS OpeningAmount,
                    COALESCE((SELECT TOP(1) RunningBalance FROM @ReportMovement
                        ORDER BY IsOpeningRow ASC,TransDate DESC,TransId DESC,LineId DESC),0) AS ClosingAmount
                FROM @ReportMovement
            ), Details AS (
                SELECT ROW_NUMBER() OVER (ORDER BY {order}) AS position_no,
                    TransNo,TransTypeName,TransDate,FromStorePath,ToStorePath,
                    InQuantity,OutQuantity,RunningBalance,OrderedBy,Notes,TransType
                FROM @ReportMovement WHERE IsOpeningRow=0
            )
            SELECT D.TransNo,D.TransTypeName,D.TransDate,D.FromStorePath,D.ToStorePath,
                   D.InQuantity,D.OutQuantity,D.RunningBalance,D.OrderedBy,D.Notes,D.TransType,
                   D.position_no,T.TotalCount,T.OpeningAmount,T.ClosingAmount
            FROM Totals T LEFT JOIN Details D ON {interval}
            ORDER BY D.position_no;
        """
        with self.store._connect() as conn:
            cur = conn.cursor()
            try:
                cur.execute(create_sql + populate_sql + sql, (item_id, store_id, date_from, date_to, *params))
                while cur.description is None:
                    if not cur.nextset():
                        raise RuntimeError("تعذر قراءة حركة الصنف.")
                raw_rows = cur.fetchall()
                while cur.nextset() is True:
                    pass
            finally:
                cur.close()
            if not raw_rows:
                raise RuntimeError("تعذر قراءة إجماليات حركة الصنف.")
            total, opening, closing = raw_rows[0][12:15]
            if raw_rows[0][11] is None:
                raw_rows = []
            rows = []
            for r in raw_rows:
                from_path, to_path = str(r[3] or ""), str(r[4] or "")
                sp = f"{from_path} → {to_path}" if from_path and to_path else (to_path or from_path)
                rows.append({"trans_no": str(r[0] or ""), "trans_type_ar": str(r[1] or ""),
                             "trans_date": str(r[2] or "")[:10], "store_path": sp, "trans_type": str(r[10]),
                             "in_qty": float(r[5] or 0), "out_qty": float(r[6] or 0),
                             "running_balance": float(r[7]), "ordered_by": str(r[8] or r[9] or "")})
        opening, closing = float(opening), float(closing)
        item_units = self.master.list_item_units(item_id)
        for ev in rows:
            ev["running_balance_breakdown"] = format_unit_breakdown(ev["running_balance"], item_units)
        return {
            "opening_balance": opening,
            "opening_breakdown": format_unit_breakdown(opening, item_units),
            "closing_balance": closing,
            "closing_breakdown": format_unit_breakdown(closing, item_units),
            "total_count": int(total),
            "rows": rows,
            "page": page, "page_size": page_size,
        }

    def _report_movement_page(self, item_id, date_from, date_to, store_id, page, page_size, latest_first):
        """Narrow SQL snapshot; defer expensive store-path decoration to the page.

        Keep the original procedure for complete exports and as a lab oracle.
        Same IN/OUT/TRANSFER cases, same stable date/header/line ordering.
        No persistent schema changes and no uncommitted-read hints.
        """
        if item_id <= 0:
            raise ValueError("يجب تحديد الصنف.")
        # Match the historical procedure's NULL/0 global scope.
        sid = store_id or None
        # ODBC parameterized batches can execute in a nested prepared scope.
        # Create local temp objects in a parameter-free outer-session batch
        # before any parameterized INSERT. SELECT INTO inside sp_prepexec
        # can otherwise leave no table visible to the next cursor.execute.
        create = """
            SET NOCOUNT ON;
            CREATE TABLE #MovementBase (
                TransId INT NOT NULL, LineId INT NOT NULL, TransDate DATE NOT NULL,
                TransNo NVARCHAR(50), TransType NVARCHAR(20), FromStoreId INT, ToStoreId INT,
                OrderedBy NVARCHAR(200), Notes NVARCHAR(MAX),
                InQuantity DECIMAL(18,3), OutQuantity DECIMAL(18,3),
                DeltaQuantity DECIMAL(18,3), BeforePeriod BIT NOT NULL
            );
            CREATE TABLE #MovementPage (
                TransId INT NOT NULL, LineId INT NOT NULL, TransDate DATE NOT NULL,
                RunningBalance DECIMAL(18,3)
            );
        """
        populate = """
            DECLARE @ItemId INT=?, @StoreId INT=?, @DateFrom DATE=?, @DateTo DATE=?;
            INSERT INTO #MovementBase
                (TransId,LineId,TransDate,TransNo,TransType,FromStoreId,ToStoreId,OrderedBy,Notes,
                 InQuantity,OutQuantity,DeltaQuantity,BeforePeriod)
            SELECT T.TransId, TL.LineId, T.TransDate, T.TransNo, T.TransType,
                   T.FromStoreId, T.ToStoreId, T.OrderedBy,
                   CASE WHEN T.TransDate>=@DateFrom THEN T.Notes END AS Notes,
                   CAST(CASE
                       WHEN T.TransType=N'IN' AND (@StoreId IS NULL OR T.ToStoreId=@StoreId) THEN TL.BaseQuantity
                       WHEN T.TransType=N'TRANSFER' AND (@StoreId IS NULL OR (@StoreId>0 AND T.ToStoreId=@StoreId)) THEN TL.BaseQuantity
                       ELSE 0 END AS decimal(18,3)) AS InQuantity,
                   CAST(CASE
                       WHEN T.TransType=N'OUT' AND (@StoreId IS NULL OR T.FromStoreId=@StoreId) THEN TL.BaseQuantity
                       WHEN T.TransType=N'TRANSFER' AND (@StoreId IS NULL OR (@StoreId>0 AND T.FromStoreId=@StoreId)) THEN TL.BaseQuantity
                       ELSE 0 END AS decimal(18,3)) AS OutQuantity,
                   CAST(CASE
                       WHEN T.TransType=N'IN' AND (@StoreId IS NULL OR T.ToStoreId=@StoreId) THEN TL.BaseQuantity
                       WHEN T.TransType=N'OUT' AND (@StoreId IS NULL OR T.FromStoreId=@StoreId) THEN -TL.BaseQuantity
                       WHEN T.TransType=N'TRANSFER' AND @StoreId>0 AND T.ToStoreId=@StoreId THEN TL.BaseQuantity
                       WHEN T.TransType=N'TRANSFER' AND @StoreId>0 AND T.FromStoreId=@StoreId THEN -TL.BaseQuantity
                       ELSE 0 END AS decimal(18,3)) AS DeltaQuantity,
                   CAST(CASE WHEN T.TransDate<@DateFrom THEN 1 ELSE 0 END AS bit) AS BeforePeriod
            FROM dbo.TransactionLines TL
            JOIN dbo.Transactions T ON T.TransId=TL.TransId
            JOIN dbo.Items I ON I.ItemId=TL.ItemId
            JOIN dbo.Units U ON U.UnitId=TL.UnitId
            WHERE TL.ItemId=@ItemId AND T.TransDate<=@DateTo AND T.IsCancelled=0
              AND (@StoreId IS NULL OR T.FromStoreId=@StoreId OR T.ToStoreId=@StoreId)
            OPTION(RECOMPILE);
        """
        totals = """
            SELECT COUNT_BIG(CASE WHEN BeforePeriod=0 THEN 1 END),
                   CAST(COALESCE(SUM(CASE WHEN BeforePeriod=1 THEN DeltaQuantity ELSE 0 END),0) AS decimal(18,3)),
                   CAST(COALESCE(SUM(DeltaQuantity),0) AS decimal(18,3))
            FROM #MovementBase;
        """
        order = "TransDate DESC,TransId DESC,LineId DESC" if latest_first else "TransDate,TransId,LineId"
        page_sql = """
            ;WITH Running AS (
                SELECT TransId,LineId,TransDate,
                    CAST(CAST(? AS decimal(18,3)) +
                        CAST(SUM(DeltaQuantity) OVER(ORDER BY TransDate,TransId,LineId
                             ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS decimal(19,3))
                        AS decimal(18,3)) AS RunningBalance
                FROM #MovementBase WHERE BeforePeriod=0
            )
            INSERT INTO #MovementPage (TransId,LineId,TransDate,RunningBalance)
            SELECT TransId,LineId,TransDate,RunningBalance FROM Running
            ORDER BY """ + order + " OFFSET ? ROWS FETCH NEXT ? ROWS ONLY;"
        decorate = """
            DECLARE @StoreId INT=?;
            SELECT B.TransNo,
                   CASE B.TransType WHEN N'IN' THEN N'قبض' WHEN N'OUT' THEN N'صرف'
                        WHEN N'TRANSFER' THEN N'تحويل' ELSE B.TransType END,
                   B.TransDate,ISNULL(FSP.StorePath,N''),ISNULL(TSP.StorePath,N''),
                   B.InQuantity,B.OutQuantity,P.RunningBalance,B.OrderedBy,
                   CASE WHEN B.TransType=N'TRANSFER' AND @StoreId IS NULL
                        THEN N'تحويل داخلي من: '+ISNULL(FSP.StorePath,N'')+N' إلى: '+ISNULL(TSP.StorePath,N'')
                        WHEN B.TransType=N'TRANSFER' AND @StoreId>0 AND B.FromStoreId=@StoreId
                        THEN N'تحويل صادر إلى: '+ISNULL(TSP.StorePath,N'')
                        WHEN B.TransType=N'TRANSFER' AND @StoreId>0 AND B.ToStoreId=@StoreId
                        THEN N'تحويل وارد من: '+ISNULL(FSP.StorePath,N'')
                        ELSE B.Notes END,B.TransType
            FROM #MovementPage P JOIN #MovementBase B ON B.TransId=P.TransId AND B.LineId=P.LineId
            LEFT JOIN dbo.vw_StorePaths FSP ON FSP.StoreId=B.FromStoreId
            LEFT JOIN dbo.vw_StorePaths TSP ON TSP.StoreId=B.ToStoreId
            ORDER BY """ + ("P.TransDate DESC,P.TransId DESC,P.LineId DESC" if latest_first else "P.TransDate,P.TransId,P.LineId")
        with self.store._connect() as conn:
            cur=conn.cursor()
            try:
                cur.execute(create)
                while cur.nextset() is True:
                    pass
                cur.execute(populate,(item_id,sid,date_from,date_to))
                while cur.nextset() is True:
                    pass
                cur.execute(totals)
                total,opening,closing=cur.fetchone()
                cur.execute(page_sql,(opening,(page-1)*page_size,page_size))
                while cur.nextset() is True:
                    pass
                cur.execute(decorate,(sid,))
                raw_rows=cur.fetchall()
            finally:
                cur.execute("IF OBJECT_ID('tempdb..#MovementPage') IS NOT NULL DROP TABLE #MovementPage; IF OBJECT_ID('tempdb..#MovementBase') IS NOT NULL DROP TABLE #MovementBase;")
                while cur.nextset() is True:
                    pass
                cur.close()
        item_units=self.master.list_item_units(item_id)
        rows=[]
        for r in raw_rows:
            from_path,to_path=str(r[3] or ""),str(r[4] or "")
            balance=float(r[7])
            rows.append({"trans_no":str(r[0] or ""),"trans_type_ar":str(r[1] or ""),
                         "trans_date":str(r[2] or "")[:10],
                         "store_path":f"{from_path} → {to_path}" if from_path and to_path else (to_path or from_path),
                         "trans_type":str(r[10]),"in_qty":float(r[5] or 0),"out_qty":float(r[6] or 0),
                         "running_balance":balance,"ordered_by":str(r[8] or r[9] or ""),
                         "running_balance_breakdown":format_unit_breakdown(balance,item_units)})
        opening,closing=float(opening),float(closing)
        return {"opening_balance":opening,"opening_breakdown":format_unit_breakdown(opening,item_units),
                "closing_balance":closing,"closing_breakdown":format_unit_breakdown(closing,item_units),
                "total_count":int(total),"rows":rows,"page":page,"page_size":page_size}

    # ---------------- 4. VEHICLE OIL DUE REPORT ----------------
    def report_vehicle_oil_due(
        self,
        status_filter: str = "ALL",  # ALL | OVERDUE | SOON | OK
        search: str = "",
        threshold_km: float = 500.0,
    ) -> Dict[str, Any]:
        if self.is_demo:
            q = search.strip().lower()
            rows = []
            for v in self.store.vehicles:  # type: ignore
                # Find latest oil-change transaction for this vehicle
                oil_txs = [
                    t for t in self.store.transactions  # type: ignore
                    if not t["is_cancelled"] and t.get("is_oil_change") and t.get("vehicle_id") == v["vehicle_id"]
                ]
                latest = oil_txs[-1] if oil_txs else None
                cur_m = float(latest["current_meter"]) if (latest and latest.get("current_meter") is not None) else 61800.0
                next_m = float(latest["next_oil_change_meter"]) if (latest and latest.get("next_oil_change_meter") is not None) else 62000.0
                rem = round(next_m - cur_m, 1)
                if rem <= 0:
                    st, st_ar = "OVERDUE", "متأخر — يستحق التغيير فوراً"
                elif rem <= threshold_km:
                    st, st_ar = "SOON", "قريب الاستحقاق"
                else:
                    st, st_ar = "OK", "سليم"
                if status_filter != "ALL" and st != status_filter:
                    continue
                if q and q not in v["unique_no"].lower() and q not in (v.get("vehicle_type") or "").lower():
                    continue
                rows.append({
                    "unique_no": v["unique_no"],
                    "vehicle_type": v.get("vehicle_type") or "",
                    "model": v.get("model") or "",
                    "last_oil_date": latest["trans_date"] if latest else "2026-08-15",
                    "current_meter": cur_m,
                    "next_due_meter": next_m,
                    "remaining_km": rem,
                    "status": st,
                    "status_ar": st_ar,
                })
            return {"rows": rows, "total_count": len(rows)}

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "EXEC dbo.usp_Report_VehicleOilDue @Status=?, @VehicleId=NULL, @SearchText=?, @RemainingThreshold=?;",
                (status_filter.upper(), search.strip() or None, threshold_km),
            )
            cols = [c[0] for c in cur.description] if cur.description else []
            rows = []
            for r in cur.fetchall():
                d = dict(zip(cols, r))
                cur_m = float(d.get("EffectiveCurrentMeter") if d.get("EffectiveCurrentMeter") is not None else (d.get("CurrentMeter") or 0))
                next_m = float(d.get("NextMeter") if d.get("NextMeter") is not None else (d.get("NextOilChangeMeter") or 0))
                rem = float(d.get("RemainingToNextOil") if d.get("RemainingToNextOil") is not None else (next_m - cur_m))
                st = "OVERDUE" if rem <= 0 else ("SOON" if rem <= threshold_km else "OK")
                rows.append({
                    "unique_no": str(d.get("VehicleUniqueNo") or d.get("UniqueNo") or ""),
                    "vehicle_type": str(d.get("VehicleType") or ""),
                    "model": str(d.get("Model") or ""),
                    "last_oil_date": str(d.get("LastOilChangeDate") or d.get("LastTransDate") or "")[:10],
                    "current_meter": cur_m,
                    "next_due_meter": next_m,
                    "remaining_km": round(rem, 1),
                    "status": st,
                    "status_ar": str(d.get("StatusText") or d.get("DueStatusAr") or ("متأخر — يستحق التغيير فوراً" if st == "OVERDUE" else ("قريب الاستحقاق" if st == "SOON" else "سليم"))),
                })
        return {"rows": rows, "total_count": len(rows)}

    # ---------------- REPORT HEADER / SIGNATORIES / COLUMN SETTINGS ----------------
    def get_print_settings(self, user_id: int) -> Dict[str, Any]:
        if self.is_demo:
            col_prefs = {
                rname: self.store.user_column_settings.get((user_id, rname), {c["key"]: True for c in cols})  # type: ignore
                for rname, cols in REPORT_COLUMNS_DEF.items()
            }
            return {
                "header": dict(self.store.report_header),  # type: ignore
                "signatories": list(self.store.report_signatories),  # type: ignore
                "column_definitions": REPORT_COLUMNS_DEF,
                "user_columns": col_prefs,
            }

        sql_store: SqlServerDataStore = self.store  # type: ignore
        header = {
            "company_name": "إدارة المخازن والأرشفة", "system_name": "نظام المخازن والأرشفة",
            "report_header_title": "تقرير رسمي", "address_line": "", "phone_number": "", "email_address": "", "footer_text": "",
        }
        sigs = []
        col_prefs = {rname: {c["key"]: True for c in cols} for rname, cols in REPORT_COLUMNS_DEF.items()}
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT TOP 1 CompanyName, ISNULL(SystemName,N''), ISNULL(ReportHeaderTitle,N''), ISNULL(AddressLine,N''), ISNULL(PhoneNumber,N''), ISNULL(EmailAddress,N''), ISNULL(FooterText,N''), LogoImage FROM dbo.ReportHeaderSettings WHERE IsActive=1 ORDER BY SettingId DESC;")
            row = cur.fetchone()
            if row:
                header = {
                    "company_name": str(row[0]), "system_name": str(row[1]), "report_header_title": str(row[2]),
                    "address_line": str(row[3]), "phone_number": str(row[4]), "email_address": str(row[5]), "footer_text": str(row[6]),
                    "logo_data_url": ("data:image/png;base64," + base64.b64encode(bytes(row[7])).decode("ascii")) if row[7] else "",
                }
            cur.execute("SELECT SignatoryId, Title, ISNULL(PersonName,N''), DisplayOrder FROM dbo.ReportFooterSignatories WHERE IsActive=1 ORDER BY DisplayOrder;")
            sigs = [{"signatory_id": int(r[0]), "title": str(r[1]), "person_name": str(r[2]), "display_order": int(r[3])} for r in cur.fetchall()]
            cur.execute("SELECT ReportName, ColumnKey, IsVisible FROM dbo.UserReportColumnSettings WHERE UserId=?;", (user_id,))
            for r in cur.fetchall():
                if str(r[0]) in col_prefs:
                    col_prefs[str(r[0])][str(r[1])] = bool(r[2])
        return {"header": header, "signatories": sigs, "column_definitions": REPORT_COLUMNS_DEF, "user_columns": col_prefs}

    def save_header_and_signatories(self, header: Dict[str, Any], signatories: List[Dict[str, Any]], actor_id: int) -> None:
        if self.is_demo:
            self.store.report_header.update(header)  # type: ignore
            self.store.report_signatories = [  # type: ignore
                {"signatory_id": idx + 1, "title": str(s.get("title", "")).strip(), "person_name": str(s.get("person_name", "")).strip(), "display_order": idx + 1}
                for idx, s in enumerate(signatories) if str(s.get("title", "")).strip()
            ]
            self.store.write_audit_log("ReportHeaderSettings", None, "EDIT", "تحديث ترويسة وتواقيع التقارير", actor_id)
            return

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("UPDATE dbo.ReportHeaderSettings SET IsActive = 0;")
            cur.execute(
                "INSERT INTO dbo.ReportHeaderSettings (CompanyName, SystemName, ReportHeaderTitle, AddressLine, PhoneNumber, EmailAddress, FooterText, LogoImage, IsActive) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1);",
                (header.get("company_name", ""), header.get("system_name", ""), header.get("report_header_title", ""), header.get("address_line", ""), header.get("phone_number", ""), header.get("email_address", ""), header.get("footer_text", ""), base64.b64decode(header["logo_data_url"].split(",", 1)[1]) if (header.get("logo_data_url") and "," in str(header.get("logo_data_url"))) else None),
            )
            cur.execute("EXEC dbo.usp_ClearReportFooterSignatories;")
            for idx, s in enumerate(signatories, start=1):
                if str(s.get("title", "")).strip():
                    cur.execute("EXEC dbo.usp_AddReportFooterSignatory @Title=?, @PersonName=?, @DisplayOrder=?;", (s["title"], s.get("person_name", ""), idx))
            conn.commit()
        self.store.write_audit_log("ReportHeaderSettings", None, "EDIT", "تحديث ترويسة وتواقيع التقارير", actor_id)

    def save_user_columns(self, user_id: int, report_name: str, columns: Dict[str, bool]) -> None:
        if report_name not in REPORT_COLUMNS_DEF:
            raise ValueError("اسم التقرير غير معروف.")
        if self.is_demo:
            self.store.user_column_settings[(user_id, report_name)] = {k: bool(v) for k, v in columns.items()}  # type: ignore
            return
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM dbo.UserReportColumnSettings WHERE UserId=? AND ReportName=?;", (user_id, report_name))
            for k, v in columns.items():
                cur.execute("INSERT INTO dbo.UserReportColumnSettings (UserId, ReportName, ColumnKey, IsVisible) VALUES (?, ?, ?, ?);", (user_id, report_name, k, int(bool(v))))
            conn.commit()

    # ---------------- CLEAN DATA-ONLY RTL EXCEL EXPORT ----------------
    def export_excel_bytes(self, report_name: str, rows: List[Dict[str, Any]], user_id: int) -> bytes:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

        if report_name not in REPORT_COLUMNS_DEF:
            raise ValueError("اسم التقرير غير مدعوم للتصدير.")
        prefs = self.get_print_settings(user_id)["user_columns"].get(report_name, {})
        active_cols = [c for c in REPORT_COLUMNS_DEF[report_name] if prefs.get(c["key"], True)]
        if not active_cols:
            active_cols = REPORT_COLUMNS_DEF[report_name]

        wb = Workbook()
        ws = wb.active
        ws.title = report_name[:31]
        ws.sheet_view.rightToLeft = True
        ws.freeze_panes = "A2"

        # Clean executive RTL data-only table with frozen header, autofilter, borders & subtle zebra
        hdr_fill = PatternFill("solid", fgColor="0F172A")
        zebra_fill = PatternFill("solid", fgColor="F8FAFC")
        hdr_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        cell_font = Font(name="Calibri", size=11, color="0F172A")
        thin_side = Side(style="thin", color="CBD5E1")
        cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

        ws.row_dimensions[1].height = 24
        for col_idx, col_def in enumerate(active_cols, start=1):
            c = ws.cell(row=1, column=col_idx, value=col_def["label"])
            c.fill = hdr_fill
            c.font = hdr_font
            c.border = cell_border
            c.alignment = Alignment(horizontal="center", vertical="center")

        for r_idx, row in enumerate(rows, start=2):
            ws.row_dimensions[r_idx].height = 20
            is_even = (r_idx % 2 == 0)
            for col_idx, col_def in enumerate(active_cols, start=1):
                val = row.get(col_def["key"], "")
                cell = ws.cell(row=r_idx, column=col_idx, value=_safe_excel_val(val))
                cell.font = cell_font
                cell.border = cell_border
                if is_even:
                    cell.fill = zebra_fill
                cell.alignment = Alignment(horizontal="right", vertical="center")
        if ws.dimensions:
            ws.auto_filter.ref = ws.dimensions

        for col_idx, col_def in enumerate(active_cols, start=1):
            max_len = max([len(col_def["label"])] + [len(str(r.get(col_def["key"], ""))) for r in rows[:200]])
            ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = min(max(max_len + 5, 14), 42)

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
