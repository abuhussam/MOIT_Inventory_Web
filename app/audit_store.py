"""Comprehensive Audit Log Service & RTL Excel Exporter (Phase 3).

Matches dbo.vw_AuditLogDetailed verbatim:
  AuditId, EntityName, EntityId, ActionType, ActionDescription,
  PerformedBy, PerformedByName, PerformedAt
"""
from __future__ import annotations

import datetime as dt
import io
import math
from typing import Any, Dict, List, Optional

from .db import DataStore, DemoDataStore, SqlServerDataStore
from .validators import validate_date_range


def _classify_action(action_type: str) -> str:
    a = (action_type or "").upper()
    if any(k in a for k in ("LOGIN", "LOGOUT", "PASSWORD", "AUTH", "UNLOCK")):
        return "auth"
    if any(k in a for k in ("DELETE", "CANCEL", "REMOVE", "DISABLE")):
        return "delete"
    if any(k in a for k in ("CREATE", "ADD", "INSERT", "SAVE", "UPLOAD", "BACKUP")):
        return "create"
    return "update"



_EXCEL_FORMULA_PREFIXES = ('=', '+', '-', '@', '\t', '\r')

def _safe_excel_val(val: Any) -> Any:
    if isinstance(val, str) and val and val[0] in _EXCEL_FORMULA_PREFIXES:
        return "'" + val
    return val

class AuditService:
    def __init__(self, store: DataStore):
        self.store = store
        self.is_demo = isinstance(store, DemoDataStore)

    def get_filter_options(self) -> Dict[str, List[str]]:
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            entities = sorted({str(r.get("entity_name", "")) for r in s.audit_logs if r.get("entity_name")})
            actions = sorted({str(r.get("action_type", "")) for r in s.audit_logs if r.get("action_type")})
            users = sorted({str(r.get("performed_by", "")) for r in s.audit_logs if r.get("performed_by")})
            return {"entities": entities, "actions": actions, "users": users}

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT DISTINCT EntityName FROM dbo.vw_AuditLogDetailed WHERE EntityName IS NOT NULL ORDER BY EntityName;")
            entities = [str(r[0]) for r in cur.fetchall() if r[0]]
            cur.execute("SELECT DISTINCT ActionType FROM dbo.vw_AuditLogDetailed WHERE ActionType IS NOT NULL ORDER BY ActionType;")
            actions = [str(r[0]) for r in cur.fetchall() if r[0]]
            cur.execute("SELECT DISTINCT ISNULL(PerformedByName, N'النظام') FROM dbo.vw_AuditLogDetailed ORDER BY 1;")
            users = [str(r[0]) for r in cur.fetchall() if r[0]]
        return {"entities": entities, "actions": actions, "users": users}

    def list_audit_logs(
        self,
        entity_name: str = "",
        action_type: str = "",
        performed_by: str = "",
        date_from: str = "",
        date_to: str = "",
        search: str = "",
        page: int = 1,
        page_size: Optional[int] = 50,
    ) -> Dict[str, Any]:
        page = max(1, int(page))
        complete = page_size is None
        page_size = None if complete else max(1, min(500, int(page_size)))
        if complete:
            page = 1
        ent_f = entity_name.strip()
        act_f = action_type.strip()
        usr_f = performed_by.strip()
        _df, _dt_to = validate_date_range(date_from, date_to)
        df = _df or ""
        dt_to = _dt_to or "" 
        q = search.strip().lower()

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            matched: List[Dict[str, Any]] = []
            for r in reversed(s.audit_logs):
                ent = str(r.get("entity_name", ""))
                act = str(r.get("action_type", ""))
                usr = str(r.get("performed_by", "النظام"))
                desc = str(r.get("description", ""))
                ts = str(r.get("performed_at", ""))
                day_part = ts[:10]

                if ent_f and ent.lower() != ent_f.lower():
                    continue
                if act_f and act.lower() != act_f.lower():
                    continue
                if usr_f and usr.lower() != usr_f.lower():
                    continue
                if df and day_part < df:
                    continue
                if dt_to and day_part > dt_to:
                    continue
                if q and (
                    q not in ent.lower()
                    and q not in act.lower()
                    and q not in usr.lower()
                    and q not in desc.lower()
                    and q not in str(r.get("entity_id", "")).lower()
                ):
                    continue
                matched.append(
                    {
                        "audit_id": int(r.get("audit_id", 0)),
                        "entity_name": ent,
                        "entity_id": r.get("entity_id"),
                        "action_type": act,
                        "action_category": _classify_action(act),
                        "description": desc,
                        "performed_by": usr,
                        "performed_at": ts,
                    }
                )

            total = len(matched)
            kpis = {
                "total": total,
                "creates": sum(1 for x in matched if x["action_category"] == "create"),
                "updates": sum(1 for x in matched if x["action_category"] == "update"),
                "deletes": sum(1 for x in matched if x["action_category"] == "delete"),
                "auth": sum(1 for x in matched if x["action_category"] == "auth"),
            }
            total_pages = 1 if complete else max(1, math.ceil(total / page_size))
            rows = matched if complete else matched[(page - 1) * page_size:page * page_size]
            return {
                "ok": True,
                "rows": rows,
                "total_count": total,
                "page": page,
                "page_size": page_size,
                "total_pages": total_pages,
                "kpis": kpis,
            }

        sql_store: SqlServerDataStore = self.store  # type: ignore
        where_clauses = ["1 = 1"]
        params: List[Any] = []
        if ent_f:
            where_clauses.append("EntityName = ?")
            params.append(ent_f)
        if act_f:
            where_clauses.append("ActionType = ?")
            params.append(act_f)
        if usr_f:
            where_clauses.append("ISNULL(PerformedByName, N'النظام') = ?")
            params.append(usr_f)
        if df:
            where_clauses.append("PerformedAt >= ?")
            params.append(df)
        if dt_to:
            where_clauses.append("PerformedAt < DATEADD(DAY, 1, CAST(? AS DATE))")
            params.append(dt_to)
        if search.strip():
            like = f"%{search.strip()}%"
            where_clauses.append(
                "(ISNULL(ActionDescription, N'') LIKE ? OR EntityName LIKE ? OR ActionType LIKE ? OR ISNULL(PerformedByName, N'') LIKE ?)"
            )
            params.extend([like, like, like, like])

        where_sql = " AND ".join(where_clauses)
        offset = 0 if complete else (page - 1) * page_size

        # Complete output uses one ordered result set. Its count and categories
        # are derived from exactly the rows returned, not a separate page/count.
        if complete:
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(f"""SELECT AuditId, EntityName, EntityId, ActionType,
                    ISNULL(ActionDescription, N''), ISNULL(PerformedByName, N'النظام'),
                    CONVERT(NVARCHAR(19), PerformedAt, 120)
                    FROM dbo.vw_AuditLogDetailed WHERE {where_sql}
                    ORDER BY AuditId DESC;""", params)
                rows = [self._audit_row(r) for r in cur.fetchall()]
            kpis = {"total": len(rows), "creates": 0, "updates": 0, "deletes": 0, "auth": 0}
            for row in rows:
                category = row["action_category"]
                kpis[{"create":"creates", "update":"updates", "delete":"deletes", "auth":"auth"}[category]] += 1
            return {"ok": True, "rows": rows, "total_count": len(rows), "page": 1,
                    "page_size": None, "total_pages": 1, "kpis": kpis}

        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(f"SELECT COUNT(1) FROM dbo.vw_AuditLogDetailed WHERE {where_sql};", params)
            total = int(cur.fetchone()[0] or 0)

            cur.execute(
                f"""
                SELECT ActionType, COUNT(1)
                FROM dbo.vw_AuditLogDetailed
                WHERE {where_sql}
                GROUP BY ActionType;
                """,
                params,
            )
            kpis = {"total": total, "creates": 0, "updates": 0, "deletes": 0, "auth": 0}
            for act_val, cnt in cur.fetchall():
                cat = _classify_action(str(act_val or ""))
                if cat == "create":
                    kpis["creates"] += int(cnt or 0)
                elif cat == "delete":
                    kpis["deletes"] += int(cnt or 0)
                elif cat == "auth":
                    kpis["auth"] += int(cnt or 0)
                else:
                    kpis["updates"] += int(cnt or 0)

            cur.execute(
                f"""
                SELECT AuditId, EntityName, EntityId, ActionType, ISNULL(ActionDescription, N''),
                       ISNULL(PerformedByName, N'النظام'), CONVERT(NVARCHAR(19), PerformedAt, 120)
                FROM dbo.vw_AuditLogDetailed
                WHERE {where_sql}
                ORDER BY AuditId DESC
                OFFSET ? ROWS FETCH NEXT ? ROWS ONLY;
                """,
                [*params, offset, page_size],
            )
            rows = [self._audit_row(r) for r in cur.fetchall()]

        total_pages = max(1, math.ceil(total / page_size))
        return {
            "ok": True,
            "rows": rows,
            "total_count": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "kpis": kpis,
        }

    @staticmethod
    def _audit_row(r):
        return {"audit_id": int(r[0]), "entity_name": str(r[1]),
                "entity_id": int(r[2]) if r[2] is not None else None,
                "action_type": str(r[3]), "action_category": _classify_action(str(r[3])),
                "description": str(r[4]), "performed_by": str(r[5]), "performed_at": str(r[6])}

    def export_audit_excel(self, rows: List[Dict[str, Any]], filters_summary: str = "") -> bytes:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

        wb = Workbook()
        ws = wb.active
        ws.title = "سجل التدقيق الأمني"
        ws.views.sheetView[0].rightToLeft = True

        # Title Banner
        ws.merge_cells("A1:G1")
        ws["A1"] = "سجل التدقيق والرقابة الشامل (Audit Log)"
        ws["A1"].font = Font(name="Cairo", size=14, bold=True, color="FFFFFF")
        ws["A1"].fill = PatternFill("solid", fgColor="0B3B3C")
        ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 30

        ws.merge_cells("A2:G2")
        meta = f"تاريخ التصدير: {dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | عدد السجلات: {len(rows)}"
        if filters_summary:
            meta += f" | الفلاتر: {filters_summary}"
        ws["A2"] = meta
        ws["A2"].font = Font(name="Cairo", size=10, color="334155")
        ws["A2"].fill = PatternFill("solid", fgColor="F1F5F9")
        ws["A2"].alignment = Alignment(horizontal="right", vertical="center")
        ws.row_dimensions[2].height = 22

        headers = ["رقم السجل", "التاريخ والوقت", "المستخدم", "الوحدة / الجدول", "معرف السجل", "نوع العملية", "الوصف التفصيلي"]
        header_fill = PatternFill("solid", fgColor="0F766E")
        header_font = Font(name="Cairo", size=11, bold=True, color="FFFFFF")
        thin = Side(border_style="thin", color="CBD5E1")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)

        ws.append(headers)
        ws.row_dimensions[3].height = 24
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=3, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = border

        alt_fill = PatternFill("solid", fgColor="F8FAFC")
        body_font = Font(name="Cairo", size=10, color="0F172A")

        for idx, r in enumerate(rows, start=4):
            ws.append(
                [
                    r.get("audit_id", ""),
                    r.get("performed_at", ""),
                    r.get("performed_by", ""),
                    r.get("entity_name", ""),
                    r.get("entity_id") if r.get("entity_id") is not None else "—",
                    r.get("action_type", ""),
                    r.get("description", ""),
                ]
            )
            ws.row_dimensions[idx].height = 20
            for c in range(1, len(headers) + 1):
                cell = ws.cell(row=idx, column=c)
                cell.value = _safe_excel_val(cell.value)
                cell.font = body_font
                cell.border = border
                cell.alignment = Alignment(horizontal="center" if c in (1, 2, 5, 6) else "right", vertical="center", wrap_text=(c == 7))
                if idx % 2 == 1:
                    cell.fill = alt_fill

        ws.freeze_panes = "A4"
        widths = [12, 22, 22, 20, 14, 22, 56]
        for i, w in enumerate(widths, start=1):
            col_letter = ws.cell(row=3, column=i).column_letter
            ws.column_dimensions[col_letter].width = w

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
