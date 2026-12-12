"""E2/E5: independent Decimal KPI oracle, not SQL or historical certification."""
import io
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from openpyxl import load_workbook
from app.kpi_store import ExecutiveKPIService

D = Decimal


def service(revenue="100.0000", amount="1000000000000.0000", increments=4):
    fin = SimpleNamespace(
        get_income_statement=lambda *a, **kw: {
            "total_revenue": D(revenue), "total_cogs": D("101.0000"),
            "gross_profit": D("-1.0000"), "net_income": D("-2.0000"),
            "total_operating_expenses": D("1.0000")},
        get_trial_balance=lambda *a, **kw: {"is_balanced": True},
        get_aging_report=lambda *a, **kw: {"totals": {"total":D("1.0000"),
            "d31_60": D("0.0001"), "d61_90": D("0.0002"), "d90_plus":D("0.0003")}},
    )
    treasury=SimpleNamespace(get_summary=lambda: {"total_cash_base":D("1.0001"),
        "total_bank_base":D("2.0002"),"due_soon_count":0,
        "pending_incoming_count":0,"pending_outgoing_count":0})
    purchasing=SimpleNamespace(list_item_costs=lambda:[{"total_value_base":D(amount)}]+
        [{"total_value_base":D("0.0001")} for _ in range(increments)])
    acct=SimpleNamespace(list_branches=lambda:[{"branch_id":1,"branch_code":"B1","branch_name":"Synthetic"}])
    svc=ExecutiveKPIService(None,acct,treasury,purchasing,SimpleNamespace(),fin)
    def row(value):
        return {"branch_id":1,"invoice_date":"2026-01-15","customer_id":1,
                "net_total_base":D(value),"total_cogs_base":D(value),"gross_profit_base":D(0)}
    sales=[row(amount)]+[row("0.0001") for _ in range(increments)]
    return svc,sales


class TestSovereignKpi(unittest.TestCase):
    def test_report_sum_preserves_four_decimal_ticks_at_large_representable_total(self):
        svc,rows=service()
        with patch.object(svc,"_activity",return_value=(rows,[],[])):
            result=svc.get_executive_dashboard(2026,1)
        expected=D("1000000000000.0004")
        self.assertEqual(D(str(result["kpis"]["inventory_valuation_base"])),expected)
        self.assertEqual(D(str(result["monthly_trend"][0]["sales_base"])),expected)
        self.assertEqual(D(str(result["top_customers"][0]["sales_base"])),expected)
        self.assertEqual(D(str(result["kpis"]["total_liquidity_base"])),D("3.0003"))
        self.assertEqual(D(str(result["risk_radar"]["overdue_ar_over_30d"])),D("0.0006"))
        self.assertEqual(result["monthly_trend"][1]["sales_base"],0)
        self.assertEqual(result["scope"]["position_branch_scope"],"ALL")
        self.assertEqual(result["scope"]["branch_id"],1)
        self.assertEqual(result["kpis"]["gross_margin_pct"],-1)
        self.assertTrue(result["kpis"]["margin_defined"])

    def test_unrepresentable_legacy_aggregate_fails_instead_of_silent_rounding(self):
        svc,rows=service(amount="10000000000000.0000",increments=1)
        with patch.object(svc,"_activity",return_value=(rows,[],[])):
            with self.assertRaises(ValueError):
                svc.get_executive_dashboard(2026,1)

    def test_undefined_margin_export_is_not_zero_percentage(self):
        svc,rows=service(revenue="0",amount="10",increments=0)
        with patch.object(svc,"_activity",return_value=(rows,[],[])):
            result=svc.get_executive_dashboard(2026)
        self.assertFalse(result["kpis"]["margin_defined"])
        # Preserve the previous numeric compatibility field for legacy clients.
        self.assertEqual(result["kpis"]["gross_margin_pct"],0)
        wb=load_workbook(io.BytesIO(svc.export_boardroom_excel(result)),read_only=True)
        try:
            self.assertEqual(wb.worksheets[0]["B7"].value,"غير معرّف")
            self.assertEqual(wb.worksheets[0]["B9"].value,"غير معرّف")
        finally:
            wb.close()
