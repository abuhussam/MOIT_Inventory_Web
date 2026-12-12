"""Read scope pilot: real HTTP authentication and denial before service calls."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app
from app.record_scope import compile_grants


class TestRecordScope(unittest.TestCase):
    def test_invalid_config(self):
        for raw in (None, [], {"02":{}},
                    {"2":{"username":"clerk","branch_ids":[True],"store_ids":[]}},
                    {"2":{"username":"clerk","branch_ids":[1,1],"store_ids":[]}},
                    {"2":{"username":"clerk","branch_ids":[],"store_ids":[0]}}):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                compile_grants(raw)

    def test_authenticated_http_scopes(self):
        with tempfile.TemporaryDirectory() as directory:
            store=DemoDataStore()
            cfg=AppSettings(mode="demo",record_scope_pilot={"2":{"username":"store_clerk","branch_ids":[1],"store_ids":[2]}})
            app=create_app(cfg,store,SecurityStateStore(Path(directory)/"state.json"))
            store.permissions[2]["FinancialStatements"]={"can_view":True,"can_print":True}
            store.permissions[2]["Transactions"]={"can_view":True,"can_add":True}
            with TestClient(app) as client:
                self.assertEqual(client.post("/api/auth/login",json={"username":"store_clerk","password":"Clerk@2026"}).status_code,200)
                income="/api/fin-reports/income-statement"
                export="/api/fin-reports/export-excel"
                stock="/api/ops/stock-balance"
                dates={"date_from":"2026-01-01","date_to":"2026-12-31"}
                with patch.object(app.state.fin_svc,"get_income_statement",return_value={"synthetic":True}) as report, patch.object(app.state.fin_svc,"export_excel",return_value=b"synthetic") as workbook, patch.object(app.state.ops_svc,"get_stock_balance",return_value=0) as balance:
                    for params in (dates,{**dates,"branch_id":0},{**dates,"branch_id":2},
                                   list(dates.items())+[("branch_id","1"),("branch_id","2")]):
                        self.assertEqual(client.get(income,params=params).status_code,403)
                    self.assertEqual(client.get(export,params={**dates,"report_type":"income_statement","branch_id":2}).status_code,403)
                    self.assertEqual(client.get(export,params={**dates,"report_type":"aging","branch_id":1}).status_code,403)
                    self.assertEqual(client.get(stock,params={"store_id":1,"item_id":1}).status_code,403)
                    report.assert_not_called()
                    workbook.assert_not_called()
                    balance.assert_not_called()
                    self.assertEqual(client.get(income,params={**dates,"branch_id":1}).status_code,200)
                    report.assert_called_once_with("2026-01-01","2026-12-31",1,None)
                    self.assertEqual(client.get(export,params={**dates,"report_type":"income_statement","branch_id":1}).status_code,200)
                    workbook.assert_called_once()
                    self.assertEqual(client.get(stock,params={"store_id":2,"item_id":1}).status_code,200)
                    balance.assert_called_once_with(2,1)
                    # A record grant never grants a screen action.
                    store.permissions[2]["FinancialStatements"]={"can_view":False,"can_print":True}
                    report.reset_mock()
                    self.assertEqual(client.get(income,params={**dates,"branch_id":1}).status_code,403)
                    report.assert_not_called()
                for path in ("/api/kpi/executive","/api/ops/transactions","/api/ops/attachments/1","/api/sales/invoices","/api/accounting/branches"):
                    self.assertEqual(client.get(path).status_code,403,path)
                self.assertEqual(client.post("/api/ops/transactions",json={}).status_code,403)
                self.assertEqual(client.get("/api/auth/me").status_code,200)
                self.assertEqual(client.post("/api/auth/logout").status_code,200)
                # Unconfigured actor retains legacy permissions.
                self.assertEqual(client.post("/api/auth/login",json={"username":"admin","password":"Admin@2026"}).status_code,200)
                self.assertEqual(client.get("/api/accounting/branches").status_code,200)
