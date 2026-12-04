"""ERP Phase 8 — Executive KPIs & Unified Financial-Sales-Inventory Command Center (v14.0 Gold Master).

Aggregates live executive metrics across all 8 ERP modules:
  - Financial Health: Revenue, COGS, Gross Profit & Margin %, Net Income & Margin %
  - Liquidity & Working Capital: Cash Boxes, Bank Accounts, AR, AP, Inventory WAC Valuation
  - 12-Month Performance Trend: Monthly Sales, COGS, Gross Profit, and Purchases
  - Leaderboards: Top 5 Customers by Sales, Top 5 Products by Revenue & Margin, Branch Profitability
  - Executive Risk Radar: Overdue AR (>30d), Overdue AP (>30d), Due-Soon Cheques, Trial Balance Integrity
  - RTL Boardroom Excel Export
"""
from __future__ import annotations

import datetime as dt
import io
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .accounting_store import AccountingCoreService
from .db import DataStore
from .fin_reports_store import FinancialReportsService
from .gl_store import _safe_excel_val
from .purchasing_store import PurchasingService
from .sales_store import SalesService
from .treasury_store import TreasuryService


class ExecutiveKPIService:
    """Unified Executive KPIs & Boardroom Analytics Service."""

    def __init__(
        self,
        store: DataStore,
        acct_svc: AccountingCoreService,
        treasury_svc: TreasuryService,
        purchasing_svc: PurchasingService,
        sales_svc: SalesService,
        fin_svc: FinancialReportsService,
    ):
        self.store = store
        self.acct = acct_svc
        self.treasury = treasury_svc
        self.purchasing = purchasing_svc
        self.sales = sales_svc
        self.fin = fin_svc

    def _activity(self, start, end, branch):
        if self.sales.is_demo:
            def selected(row):
                return row["status"] == "POSTED" and start <= row["invoice_date"] <= end and (not branch or row["branch_id"] == branch)
            customers = {p["customer_id"]:p for p in self.store.customers}
            items = {p["item_id"]:p for p in self.store.items}
            sales = [{**inv, "customer_name":customers[inv["customer_id"]]["customer_name"],
                      "customer_code":customers[inv["customer_id"]]["customer_code"]}
                     for inv in self.store.sales_invoices if selected(inv)]
            included = {inv["invoice_id"] for inv in sales}
            lines = [{**ln, "item_code":items[ln["item_id"]]["item_code"], "item_name":items[ln["item_id"]]["item_name"]}
                     for ln in self.store.sales_invoice_lines if ln["invoice_id"] in included]
            purchases = [{**inv,"total_capitalized_base": inv["net_total_base"]+inv["landed_cost_base"]}
                         for inv in self.store.purchase_invoices if selected(inv)]
            return sales, purchases, lines
        with self.store._connect() as conn:
            cur = conn.cursor()
            where = " WHERE H.Status=N'POSTED' AND H.InvoiceDate BETWEEN ? AND ? AND (? IS NULL OR H.BranchId=?) "
            args = (start,end,branch,branch)
            def rows(query, keys):
                cur.execute(query,args)
                return [dict(zip(keys.split(),row)) for row in cur.fetchall()]
            sales = rows("""SELECT CONVERT(char(10),H.InvoiceDate,23),H.BranchId,H.CustomerId,
                C.CustomerCode,C.CustomerName,H.NetTotalBase,H.TotalCogsBase,H.GrossProfitBase
                FROM dbo.SalesInvoices H JOIN dbo.Customers C ON C.CustomerId=H.CustomerId""" + where,
                "invoice_date branch_id customer_id customer_code customer_name net_total_base total_cogs_base gross_profit_base")
            purchases = rows("""SELECT CONVERT(char(10),H.InvoiceDate,23),H.BranchId,H.NetTotalBase+H.LandedCostBase
                FROM dbo.PurchaseInvoices H""" + where, "invoice_date branch_id total_capitalized_base")
            lines = rows("""SELECT L.ItemId,I.ItemCode,I.ItemName,SUM(L.BaseQuantity),SUM(L.LineTotalBase),SUM(L.LineCogsBase)
                FROM dbo.SalesInvoiceLines L JOIN dbo.SalesInvoices H ON H.InvoiceId=L.InvoiceId
                JOIN dbo.Items I ON I.ItemId=L.ItemId""" + where + "GROUP BY L.ItemId,I.ItemCode,I.ItemName",
                "item_id item_code item_name base_quantity line_total_base line_cogs_base")
            return sales,purchases,lines

    def get_executive_dashboard(self, year: Optional[int] = None, branch_id: Optional[int] = None) -> Dict[str, Any]:
        yr = int(year or dt.date.today().year)
        date_from = f"{yr}-01-01"
        date_to = f"{yr}-12-31"
        as_of = dt.date.today().isoformat()

        # 1. Core Financial Statements & Treasury Summary
        inc = self.fin.get_income_statement(date_from, date_to, branch_id=branch_id)
        tb = self.fin.get_trial_balance(date_from, date_to, branch_id=branch_id)
        trs = self.treasury.get_summary()
        ar_ag = self.fin.get_aging_report("CUSTOMERS", as_of)
        ap_ag = self.fin.get_aging_report("SUPPLIERS", as_of)

        # Inventory WAC Valuation
        item_costs = self.purchasing.list_item_costs()
        inv_val_base = round(sum(float(c["total_value_base"]) for c in item_costs), 4)

        total_rev = float(inc["total_revenue"])
        total_cogs = float(inc["total_cogs"])
        gross_profit = float(inc["gross_profit"])
        net_income = float(inc["net_income"])
        gross_margin_pct = round((gross_profit / total_rev) * 100.0, 2) if total_rev > 0 else 0.0
        net_margin_pct = round((net_income / total_rev) * 100.0, 2) if total_rev > 0 else 0.0
        total_liquidity = round(float(trs["total_cash_base"]) + float(trs["total_bank_base"]), 4)

        # 2. 12-Month Sales, COGS, Gross Profit & Purchases Trend
        months = [
            {"month": m, "label": f"{yr}-{m:02d}", "sales_base": 0.0, "cogs_base": 0.0, "gross_profit_base": 0.0, "purchases_base": 0.0}
            for m in range(1, 13)
        ]
        sales_invs, purch_invs, product_lines = self._activity(date_from,date_to,branch_id)

        cus_totals: Dict[int, Dict[str, Any]] = {}
        item_totals: Dict[int, Dict[str, Any]] = {}

        for inv in sales_invs:
            if branch_id and int(inv["branch_id"]) != int(branch_id):
                continue
            if not str(inv["invoice_date"]).startswith(f"{yr}-"):
                continue
            m_idx = max(0, min(11, int(str(inv["invoice_date"])[5:7]) - 1))
            months[m_idx]["sales_base"] = round(months[m_idx]["sales_base"] + float(inv["net_total_base"]), 4)
            months[m_idx]["cogs_base"] = round(months[m_idx]["cogs_base"] + float(inv["total_cogs_base"]), 4)
            months[m_idx]["gross_profit_base"] = round(months[m_idx]["gross_profit_base"] + float(inv["gross_profit_base"]), 4)

            cid = int(inv["customer_id"])
            c_rec = cus_totals.setdefault(cid, {
                "customer_id": cid, "customer_code": inv.get("customer_code", ""),
                "customer_name": inv.get("customer_name", ""), "invoices_count": 0,
                "sales_base": 0.0, "gross_profit_base": 0.0,
            })
            c_rec["invoices_count"] += 1
            c_rec["sales_base"] = round(c_rec["sales_base"] + float(inv["net_total_base"]), 4)
            c_rec["gross_profit_base"] = round(c_rec["gross_profit_base"] + float(inv["gross_profit_base"]), 4)

        for ln in product_lines:
            iid = int(ln["item_id"])
            i_rec = item_totals.setdefault(iid, {
                "item_id": iid, "item_code": ln.get("item_code", ""),
                "item_name": ln.get("item_name", ""), "qty_sold": 0.0,
                "sales_base": 0.0, "cogs_base": 0.0, "gross_profit_base": 0.0,
            })
            i_rec["qty_sold"] = round(i_rec["qty_sold"] + float(ln["base_quantity"]), 4)
            i_rec["sales_base"] = round(i_rec["sales_base"] + float(ln["line_total_base"]), 4)
            i_rec["cogs_base"] = round(i_rec["cogs_base"] + float(ln["line_cogs_base"]), 4)
            i_rec["gross_profit_base"] = round(i_rec["sales_base"] - i_rec["cogs_base"], 4)

        for pinv in purch_invs:
            if branch_id and int(pinv["branch_id"]) != int(branch_id):
                continue
            if not str(pinv["invoice_date"]).startswith(f"{yr}-"):
                continue
            m_idx = max(0, min(11, int(str(pinv["invoice_date"])[5:7]) - 1))
            months[m_idx]["purchases_base"] = round(months[m_idx]["purchases_base"] + float(pinv["total_capitalized_base"]), 4)

        top_customers = sorted(cus_totals.values(), key=lambda x: x["sales_base"], reverse=True)[:5]
        top_products = sorted(item_totals.values(), key=lambda x: x["sales_base"], reverse=True)[:5]

        # 3. Branch Profitability
        branches = self.acct.list_branches()
        branch_perf = []
        for br in branches:
            b_inc = self.fin.get_income_statement(date_from, date_to, branch_id=int(br["branch_id"]))
            branch_perf.append({
                "branch_id": br["branch_id"],
                "branch_code": br["branch_code"],
                "branch_name": br["branch_name"],
                "revenue_base": b_inc["total_revenue"],
                "expense_base": round(b_inc["total_cogs"] + b_inc["total_operating_expenses"], 4),
                "net_income_base": b_inc["net_income"],
            })

        # 4. Executive Risk Radar
        ar_t = ar_ag["totals"]
        ap_t = ap_ag["totals"]
        overdue_ar_30 = round(ar_t["d31_60"] + ar_t["d61_90"] + ar_t["d90_plus"], 4)
        overdue_ap_30 = round(ap_t["d31_60"] + ap_t["d61_90"] + ap_t["d90_plus"], 4)

        return {
            "year": yr,
            "scope": {
                "date_from": date_from, "date_to": date_to,
                "branch_id": branch_id,
                "position_as_of": as_of, "position_branch_scope": "ALL",
                "activity_basis": "POSTED_INVOICES",
                "income_basis": "POSTED_REVERSED_JOURNALS",
                "branch_comparison_scope": "ALL",
            },
            "kpis": {
                "total_revenue": total_rev,
                "total_cogs": total_cogs,
                "gross_profit": gross_profit,
                "gross_margin_pct": gross_margin_pct,
                "net_income": net_income,
                "net_margin_pct": net_margin_pct,
                "total_cash_base": trs["total_cash_base"],
                "total_bank_base": trs["total_bank_base"],
                "total_liquidity_base": total_liquidity,
                "inventory_valuation_base": inv_val_base,
                "total_ar_base": ar_t["total"],
                "total_ap_base": ap_t["total"],
                "due_soon_cheques": trs["due_soon_count"],
                "sales_invoices_count": sum(c["invoices_count"] for c in cus_totals.values()),
            },
            "risk_radar": {
                "trial_balance_balanced": bool(tb["is_balanced"]),
                "overdue_ar_over_30d": overdue_ar_30,
                "overdue_ap_over_30d": overdue_ap_30,
                "pending_incoming_cheques": trs["pending_incoming_count"],
                "pending_outgoing_cheques": trs["pending_outgoing_count"],
                "due_soon_cheques": trs["due_soon_count"],
            },
            "monthly_trend": months,
            "top_customers": top_customers,
            "top_products": top_products,
            "branch_profitability": branch_perf,
        }

    def export_boardroom_excel(self, dash: Dict[str, Any]) -> bytes:
        wb = Workbook()
        try:
            ws = wb.active
            ws.title = "ملخص مجلس الإدارة"
            ws.views.sheetView[0].rightToLeft = True
            hdr_fill = PatternFill(start_color="0F3D33", end_color="0F3D33", fill_type="solid")
            hdr_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            thin = Side(border_style="thin", color="CBD5E1")
            border = Border(left=thin, right=thin, top=thin, bottom=thin)

            ws.merge_cells("A1:D1")
            ws["A1"] = _safe_excel_val(f"التقرير التنفيذي الموحد (Executive KPIs) — السنة المالية {dash['year']}")
            ws["A1"].font = Font(name="Calibri", size=13, bold=True, color="0F3D33")
            ws["A1"].alignment = Alignment(horizontal="center")

            scope = dash.get("scope")
            if scope:
                branch = scope["branch_id"] if scope["branch_id"] is not None else "كل الفروع"
                ws.merge_cells("A2:D2")
                ws["A2"] = _safe_excel_val(f"الفترة {scope['date_from']} إلى {scope['date_to']} | الفرع: {branch} | السيولة والمخزون والذمم: كل الفروع، وضع حالي {scope['position_as_of']}")
                ws["A2"].alignment = Alignment(horizontal="right", wrap_text=True)
                ws.row_dimensions[2].height = 42
            k = dash["kpis"]
            kpi_rows = [
                ("إجمالي الإيرادات", k["total_revenue"]),
                ("تكلفة البضاعة المباعة (COGS)", k["total_cogs"]),
                ("مجمل الربح (Gross Profit)", k["gross_profit"]),
                ("هامش مجمل الربح (%)", k["gross_margin_pct"]),
                ("صافي الربح / (الخسارة)", k["net_income"]),
                ("هامش صافي الربح (%)", k["net_margin_pct"]),
                ("السيولة النقدية والبنكية (حالي، كل الفروع)", k["total_liquidity_base"]),
                ("تقييم المخزون (WAC) (حالي، كل الفروع)", k["inventory_valuation_base"]),
                ("إجمالي ذمم العملاء (AR) (حالي، كل الفروع)", k["total_ar_base"]),
                ("إجمالي ذمم الموردين (AP) (حالي، كل الفروع)", k["total_ap_base"]),
            ]
            for i, h in enumerate(["المؤشر التنفيذي", "القيمة (العملة الأساسية)"], start=1):
                c = ws.cell(row=3, column=i, value=h)
                c.fill = hdr_fill
                c.font = hdr_font
                c.alignment = Alignment(horizontal="center")
                c.border = border
                ws.column_dimensions[get_column_letter(i)].width = 32 if i == 1 else 22

            for idx, (lbl, val) in enumerate(kpi_rows, start=4):
                c1 = ws.cell(row=idx, column=1, value=_safe_excel_val(lbl))
                c2 = ws.cell(row=idx, column=2, value=_safe_excel_val(val))
                c1.border = border
                c2.border = border
                c1.alignment = Alignment(horizontal="right")
                c2.alignment = Alignment(horizontal="center")

            # Monthly sheet
            ws2 = wb.create_sheet("الأداء الشهري")
            ws2.views.sheetView[0].rightToLeft = True
            m_hdrs = ["الشهر", "المبيعات", "التكلفة (COGS)", "مجمل الربح", "المشتريات"]
            for i, h in enumerate(m_hdrs, start=1):
                c = ws2.cell(row=1, column=i, value=h)
                c.fill = hdr_fill
                c.font = hdr_font
                c.alignment = Alignment(horizontal="center")
                c.border = border
                ws2.column_dimensions[get_column_letter(i)].width = 18
            for r_idx, m in enumerate(dash["monthly_trend"], start=2):
                vals = [m["label"], m["sales_base"], m["cogs_base"], m["gross_profit_base"], m["purchases_base"]]
                for c_idx, v in enumerate(vals, start=1):
                    cell = ws2.cell(row=r_idx, column=c_idx, value=_safe_excel_val(v))
                    cell.border = border
                    cell.alignment = Alignment(horizontal="center")

            buf = io.BytesIO()
            wb.save(buf)
            return buf.getvalue()
        finally:
            wb.close()
