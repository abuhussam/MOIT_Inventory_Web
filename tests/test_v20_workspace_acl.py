"""G4: financial export is read AND print, no service call on denial."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.routes_fin_reports import build_fin_reports_router


class TestFinancialWorkspaceACL(unittest.TestCase):
    def setUp(self):
        self.permissions = {}
        self.service = Mock()
        self.service.export_excel.return_value = b"synthetic-workbook"
        app = FastAPI()
        app.include_router(build_fin_reports_router(self.service, lambda: SimpleNamespace(permissions=self.permissions)))
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()

    def test_read_and_print_required_for_each_export(self):
        cases = (
            ("FinancialStatements", "trial_balance", "get_trial_balance"),
            ("FinancialStatements", "income_statement", "get_income_statement"),
            ("FinancialStatements", "balance_sheet", "get_balance_sheet"),
            ("AgingReports", "aging", "get_aging_report"),
        )
        for screen, report, method in cases:
            for can_view, can_print in ((False, False), (False, True), (True, False), (True, True)):
                with self.subTest(screen=screen, report=report, view=can_view, print=can_print):
                    self.service.reset_mock()
                    self.permissions.clear()
                    self.permissions[screen] = {"can_view": can_view, "can_print": can_print}
                    response = self.client.get("/api/fin-reports/export-excel", params={
                        "report_type": report, "date_from": "2026-01-01", "date_to": "2026-12-31",
                        "as_of_date": "2026-12-31", "branch_id": 7, "cost_center_id": 3,
                        "party_type": "SUPPLIERS"})
                    self.assertEqual(response.status_code, 200 if can_view and can_print else 403)
                    if can_view and can_print:
                        getattr(self.service, method).assert_called_once()
                        self.service.export_excel.assert_called_once()
                        if report in ("trial_balance", "income_statement"):
                            getattr(self.service, method).assert_called_with("2026-01-01", "2026-12-31", 7, 3)
                        elif report == "balance_sheet":
                            self.service.get_balance_sheet.assert_called_with("2026-12-31", 7)
                        else:
                            self.service.get_aging_report.assert_called_with("SUPPLIERS", "2026-12-31")
                    else:
                        self.assertEqual(self.service.mock_calls, [])

    def test_cross_screen_export_denied(self):
        self.permissions["FinancialStatements"] = {"can_view": True, "can_print": True}
        self.assertEqual(self.client.get("/api/fin-reports/export-excel", params={"report_type":"aging"}).status_code,403)
        self.assertEqual(self.service.mock_calls,[])
        self.permissions.clear()
        self.permissions["AgingReports"] = {"can_view":True, "can_print":True}
        self.assertEqual(self.client.get("/api/fin-reports/export-excel", params={"report_type":"income_statement"}).status_code,403)
        self.assertEqual(self.service.mock_calls,[])
