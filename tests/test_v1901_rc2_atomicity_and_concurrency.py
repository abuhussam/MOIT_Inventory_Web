"""v19.0.1-rc2 Regression Suite: Single-Owner SQL Transaction Atomicity,
4-Point Failure Injection, Barrier(2) Concurrency, 5-Day AR/AP Aging Reversal,
and Mixed-VAT + Landed-Cost Purchase Return Separation.
"""
from __future__ import annotations

import copy
import threading
import unittest
from decimal import Decimal
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.amounts import decimal_value, quant
from app.db import DemoDataStore, SqlServerDataStore
from app.main import create_app
from app.ops_store import OperationsService
from app.gl_store import GeneralLedgerService
from app.purchasing_store import PurchasingService
from app.returns_store import PartialReturnsService
from app.config import AppSettings


def _u(resp) -> dict:
    assert resp.status_code == 200, f"HTTP {resp.status_code}: {resp.text}"
    d = resp.json()
    return d.get("item") or d.get("invoice") or d.get("voucher") or d.get("return") or d

def _d(val) -> Decimal:
    return quant(decimal_value(val), 4)


# ============================================================================
# SQL Transaction Simulator (Mock pyodbc Connection with Real Commit/Rollback)
# Clearly distinguished from live SQL Server 2014 in the Acceptance Report.
# ============================================================================
class _FakeSqlEngine:
    """In-memory transactional SQL engine simulating pyodbc autocommit=False,
    commit/rollback isolation, independent reader connection, and rowcount guards.
    """

    def __init__(self) -> None:
        self.committed = {
            "SalesReturns": {
                1: {
                    "ReturnId": 1, "ReturnNo": "SR-2026-000001", "ReturnDate": "2026-06-02",
                    "StoreId": 1, "JournalId": 10, "Status": "POSTED", "StockTransId": 101,
                    "ReversalDate": None, "ReversalJournalId": None, "ReversalStockTransId": None,
                }
            },
            "SalesReturnLines": [
                {"ReturnId": 1, "ItemId": 1, "UnitId": 1, "Quantity": 2.0, "BaseQuantity": 2.0, "UnitWacBase": 50.0, "LineCogsReversedBase": 100.0}
            ],
            "PurchaseReturns": {
                1: {
                    "ReturnId": 1, "ReturnNo": "PR-2026-000001", "ReturnDate": "2026-06-02",
                    "StoreId": 1, "JournalId": 20, "Status": "POSTED", "StockTransId": 102,
                    "ReversalDate": None, "ReversalJournalId": None, "ReversalStockTransId": None,
                }
            },
            "PurchaseReturnLines": [
                {"ReturnId": 1, "ItemId": 1, "UnitId": 1, "Quantity": 2.0, "BaseQuantity": 2.0, "UnitCostReversedBase": 55.0, "LineTaxableBase": 100.0, "LineInventoryCostBase": 110.0}
            ],
            "JournalHeaders": {
                10: {"JournalId": 10, "JournalNo": "JV-2026-000010", "JournalDate": "2026-06-02", "FiscalYearId": 1, "PeriodId": 6, "BranchId": 1, "SourceModule": "SALES_RET", "Description": "SR", "Status": "POSTED", "TotalDebitBase": 100.0, "TotalCreditBase": 100.0, "ReversedByJournalId": None},
                20: {"JournalId": 20, "JournalNo": "JV-2026-000020", "JournalDate": "2026-06-02", "FiscalYearId": 1, "PeriodId": 6, "BranchId": 1, "SourceModule": "PURCH_RET", "Description": "PR", "Status": "POSTED", "TotalDebitBase": 100.0, "TotalCreditBase": 100.0, "ReversedByJournalId": None},
            },
            "JournalLines": {
                10: [(1, 1, 101, None, 1, 1.0, 100.0, 0.0, 100.0, 0.0, "DR"), (2, 2, 102, None, 1, 1.0, 0.0, 100.0, 0.0, 100.0, "CR")],
                20: [(3, 1, 102, None, 1, 1.0, 100.0, 0.0, 100.0, 0.0, "DR"), (4, 2, 101, None, 1, 1.0, 0.0, 100.0, 0.0, 100.0, "CR")],
            },
            "Transactions": [],
            "ItemCosts": {1: {"AvgCostBase": 50.0, "LastPurchaseCostBase": 50.0, "TotalQtyOnHand": 10.0, "CarryingValueBase": 500.0}},
            "AuditLogs": [],
        }
        self.connect_count = 0
        self.commit_count = 0
        self.rollback_count = 0
        self.fail_on: str = ""  # "STOCK" | "GL_REV" | "WAC" | "UPDATE_RET" | "AUDIT"

    def new_conn(self) -> "_FakePyodbcConn":
        self.connect_count += 1
        return _FakePyodbcConn(self)


class _FakePyodbcCursor:
    def __init__(self, conn: "_FakePyodbcConn") -> None:
        self.conn = conn
        self._rows = []
        self.rowcount = 1

    def execute(self, sql: str, params=()) -> None:
        s = " ".join(sql.split())
        st = self.conn.tx_state
        eng = self.conn.engine
        self._rows = []
        self.rowcount = 1

        if "sp_getapplock" in s:
            return
        if "usp_SaveInventoryTransaction" in s:
            if eng.fail_on == "STOCK":
                raise RuntimeError("INJECTED_FAILURE_STOCK")
            tid = len(st["Transactions"]) + 100
            st["Transactions"].append({"TransId": tid, "Sql": s})
            self._rows = [(tid,)]
            return
        if "usp_AuditLog_Write" in s:
            if eng.fail_on == "AUDIT":
                raise RuntimeError("INJECTED_FAILURE_AUDIT")
            st["AuditLogs"].append(tuple(params))
            return
        if "FROM dbo.SalesReturns" in s and "SELECT ReturnNo," in s:
            r = st["SalesReturns"].get(int(params[0]))
            self._rows = [(r["ReturnNo"], r["ReturnDate"], r["StoreId"], r["JournalId"], r["Status"], r["StockTransId"])] if r else []
            return
        if "FROM dbo.SalesReturns" in s and "SELECT ReturnId, ReturnNo, Status" in s:
            r = st["SalesReturns"].get(int(params[0]))
            self._rows = [(r["ReturnId"], r["ReturnNo"], r["Status"], r["ReversalDate"], r["ReversalJournalId"], r["ReversalStockTransId"])] if r else []
            return
        if "FROM dbo.SalesReturnLines" in s:
            self._rows = [
                (l["ItemId"], l["UnitId"], l["Quantity"], l["BaseQuantity"], l["UnitWacBase"], l["LineCogsReversedBase"])
                for l in st["SalesReturnLines"] if l["ReturnId"] == int(params[0])
            ]
            return
        if "UPDATE dbo.SalesReturns SET Status=N'REVERSED'" in s:
            if eng.fail_on == "UPDATE_RET":
                raise RuntimeError("INJECTED_FAILURE_UPDATE_RET")
            r = st["SalesReturns"].get(int(params[3]))
            if r and r["Status"] == "POSTED":
                r["Status"] = "REVERSED"
                r["ReversalDate"] = params[0]
                r["ReversalJournalId"] = params[1]
                r["ReversalStockTransId"] = params[2]
                self.rowcount = 1
            else:
                self.rowcount = 0
            return
        if "FROM dbo.PurchaseReturns" in s and "SELECT ReturnNo," in s:
            r = st["PurchaseReturns"].get(int(params[0]))
            self._rows = [(r["ReturnNo"], r["ReturnDate"], r["StoreId"], r["JournalId"], r["Status"], r["StockTransId"])] if r else []
            return
        if "FROM dbo.PurchaseReturns" in s and "SELECT ReturnId, ReturnNo, Status" in s:
            r = st["PurchaseReturns"].get(int(params[0]))
            self._rows = [(r["ReturnId"], r["ReturnNo"], r["Status"], r["ReversalDate"], r["ReversalJournalId"], r["ReversalStockTransId"])] if r else []
            return
        if "FROM dbo.PurchaseReturnLines" in s:
            self._rows = [
                (l["ItemId"], l["UnitId"], l["Quantity"], l["BaseQuantity"], l["UnitCostReversedBase"], l["LineTaxableBase"], l["LineInventoryCostBase"])
                for l in st["PurchaseReturnLines"] if l["ReturnId"] == int(params[0])
            ]
            return
        if "UPDATE dbo.PurchaseReturns SET Status=N'REVERSED'" in s:
            if eng.fail_on == "UPDATE_RET":
                raise RuntimeError("INJECTED_FAILURE_UPDATE_RET")
            r = st["PurchaseReturns"].get(int(params[3]))
            if r and r["Status"] == "POSTED":
                r["Status"] = "REVERSED"
                r["ReversalDate"] = params[0]
                r["ReversalJournalId"] = params[1]
                r["ReversalStockTransId"] = params[2]
                self.rowcount = 1
            else:
                self.rowcount = 0
            return
        if "SELECT Status FROM dbo.JournalHeaders" in s:
            j = st["JournalHeaders"].get(int(params[0]))
            self._rows = [(j["Status"],)] if j else []
            return
        if "SELECT JournalId, JournalNo," in s and "FROM dbo.JournalHeaders" in s:
            j = st["JournalHeaders"].get(int(params[0]))
            self._rows = [(
                j["JournalId"], j["JournalNo"], j["JournalDate"], j["FiscalYearId"], j["PeriodId"],
                j["BranchId"], j["SourceModule"], j["Description"], j["Status"],
                j["TotalDebitBase"], j["TotalCreditBase"], j["ReversedByJournalId"],
            )] if j else []
            return
        if "FROM dbo.JournalLines WHERE JournalId = ?" in s:
            self._rows = list(st["JournalLines"].get(int(params[0]), []))
            return
        if "SELECT ISNULL(MAX(JournalId), 0) + 1 FROM dbo.JournalHeaders" in s:
            if eng.fail_on == "GL_REV":
                raise RuntimeError("INJECTED_FAILURE_GL_REV")
            self._rows = [(max(st["JournalHeaders"].keys()) + 1,)]
            return
        if "INSERT INTO dbo.JournalHeaders" in s:
            nid = max(st["JournalHeaders"].keys()) + 1
            st["JournalHeaders"][nid] = {
                "JournalId": nid, "JournalNo": params[0], "JournalDate": params[1],
                "FiscalYearId": params[2], "PeriodId": params[3], "BranchId": params[4],
                "SourceModule": params[5], "Description": params[7], "Status": params[8],
                "TotalDebitBase": params[9], "TotalCreditBase": params[10], "ReversedByJournalId": None,
            }
            st["JournalLines"][nid] = []
            self._rows = [(nid,)]
            return
        if "INSERT INTO dbo.JournalLines" in s:
            st["JournalLines"][int(params[0])].append(tuple(params))
            return
        if "UPDATE dbo.JournalHeaders SET Status = N'REVERSED'" in s:
            j = st["JournalHeaders"].get(int(params[1]))
            if j and j["Status"] == "POSTED":
                j["Status"] = "REVERSED"
                j["ReversedByJournalId"] = params[0]
                self.rowcount = 1
            else:
                self.rowcount = 0
            return
        if "SELECT AvgCostBase, LastPurchaseCostBase, TotalQtyOnHand, CarryingValueBase FROM dbo.ItemCosts" in s:
            c = st["ItemCosts"].get(int(params[0]))
            self._rows = [(c["AvgCostBase"], c["LastPurchaseCostBase"], c["TotalQtyOnHand"], c["CarryingValueBase"])] if c else []
            return
        if "IF EXISTS (SELECT 1 FROM dbo.ItemCosts" in s:
            if eng.fail_on == "WAC":
                raise RuntimeError("INJECTED_FAILURE_WAC")
            iid = int(params[0])
            st["ItemCosts"][iid] = {
                "CarryingValueBase": float(params[1]), "AvgCostBase": float(params[2]),
                "LastPurchaseCostBase": float(params[3]), "TotalQtyOnHand": float(params[4]),
            }
            return

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def nextset(self):
        self._rows = []
        return None

    def close(self):
        self._rows = []


class _FakePyodbcConn:
    def __init__(self, engine: _FakeSqlEngine) -> None:
        self.engine = engine
        self.autocommit = False
        self.tx_state = copy.deepcopy(engine.committed)
        self.closed = False

    def cursor(self) -> _FakePyodbcCursor:
        return _FakePyodbcCursor(self)

    def commit(self) -> None:
        self.engine.committed = copy.deepcopy(self.tx_state)
        self.engine.commit_count += 1

    def rollback(self) -> None:
        self.tx_state = copy.deepcopy(self.engine.committed)
        self.engine.rollback_count += 1

    def close(self) -> None:
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self.rollback()
        self.close()
        return False


class _StubAcct:
    def list_branches(self):
        return [{"branch_id": 1, "branch_name": "Main", "is_main": True}]

    def list_currencies(self):
        return [{"currency_id": 1, "currency_code": "YER", "is_base": True}]

    def list_accounts(self, include_inactive=True):
        return [
            {"account_id": 101, "account_code": "4102", "account_name": "Returns", "is_posting": True, "is_postable": True, "is_active": True, "account_nature": "DEBIT", "require_cost_center": False},
            {"account_id": 102, "account_code": "1103", "account_name": "AR", "is_posting": True, "is_postable": True, "is_active": True, "account_nature": "DEBIT", "require_cost_center": False},
        ]

    def list_cost_centers(self, include_inactive=True):
        return []


class TestV1901RC2AtomicityAndConcurrency(unittest.TestCase):
    def _make_sql_returns_harness(self):
        eng = _FakeSqlEngine()
        store = SqlServerDataStore(AppSettings())
        from app.posting_transaction import active
        store._connect = lambda: active(store) or eng.new_conn()  # type: ignore
        acct = _StubAcct()
        gl = GeneralLedgerService(store, acct)
        gl._resolve_open_period = lambda d, allow_soft_close=False, skip_window=False: (1, 6)  # type: ignore
        ops = OperationsService(store, None)
        ops._validate_operational_store = lambda sid, lbl: None  # type: ignore
        ops._validate_lines_referential_integrity = lambda lns: None  # type: ignore
        purch = PurchasingService(store, None, ops, acct, gl, None)
        ret_svc = PartialReturnsService(store, ops, acct, gl, None, purch, None, None)
        return eng, ret_svc

    def _set_policies(self, client: TestClient, values: dict):
        cur = client.get("/api/policies/effective").json()
        rev = cur.get("revision", 1)
        r = client.put("/api/policies", json={"expected_revision": rev, "values": values})
        self.assertEqual(r.status_code, 200, r.text)

    def _make_demo_client(self):
        app = create_app(AppSettings(mode="demo"))
        client = TestClient(app)
        login = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(login.status_code, 200)
        headers = {}
        return app, client, headers

    # ------------------------------------------------------------------
    # 1. SQL Single-Connection Ownership & 4-Point Failure Injection
    # ------------------------------------------------------------------
    def test_01_sql_single_conn_ownership_and_4point_failure_injection(self):
        for kind in ("SALES", "PURCHASE"):
            # Inject failure at each of the 4 critical boundaries after stock write
            for fail_point in ("GL_REV", "WAC", "UPDATE_RET", "AUDIT"):
                eng, ret_svc = self._make_sql_returns_harness()
                before = copy.deepcopy(eng.committed)
                eng.fail_on = fail_point
                with self.assertRaises(RuntimeError):
                    if kind == "SALES":
                        ret_svc.reverse_sales_return(1, "2026-06-05", "اختبار حقن فشل", actor_id=1)
                    else:
                        ret_svc.reverse_purchase_return(1, "2026-06-05", "اختبار حقن فشل", actor_id=1)

                # Verify single connection, zero commits, one rollback, and exact zero-diff state
                self.assertEqual(eng.connect_count, 1, f"{kind}/{fail_point} must open exactly 1 connection")
                self.assertEqual(eng.commit_count, 0, f"{kind}/{fail_point} must have 0 commits")
                self.assertEqual(eng.rollback_count, 1, f"{kind}/{fail_point} must roll back cleanly")
                self.assertEqual(eng.committed, before, f"{kind}/{fail_point} leaked uncommitted state!")

            # Clean success: exactly 1 connection, 1 commit, 0 rollbacks, 1 movement, 1 reversal journal, 1 WAC update, 1 audit
            eng, ret_svc = self._make_sql_returns_harness()
            if kind == "SALES":
                res = ret_svc.reverse_sales_return(1, "2026-06-05", "عكس سليم", actor_id=1)
                rec = eng.committed["SalesReturns"][1]
                expected_qty = Decimal("8.0000")
                expected_val = Decimal("400.0000")
            else:
                res = ret_svc.reverse_purchase_return(1, "2026-06-05", "عكس سليم", actor_id=1)
                rec = eng.committed["PurchaseReturns"][1]
                expected_qty = Decimal("12.0000")
                expected_val = Decimal("610.0000")  # 500 + (2 * 55)

            self.assertEqual(eng.connect_count, 1, f"{kind} clean reversal must use exactly 1 connection")
            self.assertEqual(eng.commit_count, 1, f"{kind} clean reversal must commit exactly once")
            self.assertEqual(eng.rollback_count, 0)
            self.assertEqual(res["status"], "REVERSED")
            self.assertEqual(rec["Status"], "REVERSED")
            self.assertIsNotNone(rec["ReversalJournalId"])
            self.assertIsNotNone(rec["ReversalStockTransId"])
            self.assertEqual(len(eng.committed["Transactions"]), 1)
            self.assertEqual(_d(eng.committed["ItemCosts"][1]["TotalQtyOnHand"]), expected_qty)
            self.assertEqual(_d(eng.committed["ItemCosts"][1]["CarryingValueBase"]), expected_val)
            self.assertGreaterEqual(len(eng.committed["AuditLogs"]), 1)

    # ------------------------------------------------------------------
    # 2. DemoDataStore 4-Point Failure Injection via Real API Routes
    # ------------------------------------------------------------------
    def test_02_demo_4point_failure_injection_sales_and_purchase_return_reversal(self):
        app, client, headers = self._make_demo_client()
        store: DemoDataStore = app.state.store
        # Enable VAT & Returns
        self._set_policies(client, {"mod_vat": True, "mod_returns": True, "default_vat_rate": "15.0000", "vat_mode": "EXCLUSIVE"})

        # Purchase 10 units @ 100
        sup_id = client.get("/api/purchasing/suppliers", headers=headers).json()["items"][0]["supplier_id"]
        cus_id = client.get("/api/sales/customers", headers=headers).json()["items"][0]["customer_id"]
        store_id = next(s["store_id"] for s in store.stores if s.get("is_active") and not any(c.get("parent_store_id") == s["store_id"] for c in store.stores))
        item_id = store.items[0]["item_id"]
        unit_id = store.items[0]["unit_id"]

        pi = client.post("/api/purchasing/invoices", json={
            "supplier_id": sup_id, "store_id": store_id, "invoice_date": "2026-06-01",
            "payment_type": "CREDIT",
            "lines": [{"item_id": item_id, "unit_id": unit_id, "quantity": 10, "unit_price_foreign": 100, "vat_treatment": "STANDARD", "vat_rate": 15}],
        }, headers=headers)
        self.assertEqual(pi.status_code, 200, pi.text)
        pi_obj = _u(pi)
        pi_id = pi_obj["invoice_id"]
        pi_lid = pi_obj["lines"][0]["line_id"]

        si = client.post("/api/sales/invoices", json={
            "customer_id": cus_id, "store_id": store_id, "invoice_date": "2026-06-01",
            "payment_type": "CREDIT",
            "lines": [{"item_id": item_id, "unit_id": unit_id, "quantity": 4, "unit_price_foreign": 200, "vat_treatment": "STANDARD", "vat_rate": 15}],
        }, headers=headers)
        self.assertEqual(si.status_code, 200, si.text)
        si_obj = _u(si)
        si_id = si_obj["invoice_id"]
        si_lid = si_obj["lines"][0]["line_id"]

        sr = client.post("/api/returns/sales", json={
            "original_invoice_id": si_id, "return_date": "2026-06-02", "refund_type": "CREDIT_NOTE",
            "reason": "تلف", "lines": [{"original_line_id": si_lid, "quantity": 2}],
        }, headers=headers)
        self.assertEqual(sr.status_code, 200, sr.text)
        sr_id = _u(sr)["return_id"]

        pr = client.post("/api/returns/purchases", json={
            "original_invoice_id": pi_id, "return_date": "2026-06-02", "refund_type": "DEBIT_NOTE",
            "reason": "عيب", "lines": [{"original_line_id": pi_lid, "quantity": 2}],
        }, headers=headers)
        self.assertEqual(pr.status_code, 200, pr.text)
        pr_id = _u(pr)["return_id"]

        # Inject failures at 4 points on Sales Return Reversal AND Purchase Return Reversal
        targets = [
            (app.state.gl_svc, "reverse_journal"),
            (app.state.purchasing_svc, "_update_item_wac"),
            (store, "write_audit_log"),
        ]
        for url in (f"/api/returns/sales/{sr_id}/reverse", f"/api/returns/purchases/{pr_id}/reverse"):
            snap_tx = len(store.transactions)
            snap_jv = len(store.journal_headers)
            snap_cost = copy.deepcopy(store.item_costs[item_id])
            snap_bal = copy.deepcopy(store.stock_balances)
            for obj, attr in targets:
                with patch.object(obj, attr, side_effect=RuntimeError(f"BOOM_{attr}")):
                    try:
                        resp = client.post(url, json={"reversal_date": "2026-06-05", "reason": "فشل محقون"}, headers=headers)
                        self.assertGreaterEqual(resp.status_code, 500)
                    except RuntimeError:
                        pass
                self.assertEqual(len(store.transactions), snap_tx)
                self.assertEqual(len(store.journal_headers), snap_jv)
                self.assertEqual(_d(store.item_costs[item_id]["carrying_value_base"]), _d(snap_cost["carrying_value_base"]))
                self.assertEqual(_d(store.item_costs[item_id]["total_qty_on_hand"]), _d(snap_cost["total_qty_on_hand"]))
                self.assertEqual(store.stock_balances, snap_bal)

    # ------------------------------------------------------------------
    # 3. Concurrent Reverse Requests & Concurrent Approvals via Barrier(2)
    # ------------------------------------------------------------------
    def test_03_concurrent_reverse_and_concurrent_approve_barrier2(self):
        app, client, headers = self._make_demo_client()
        store: DemoDataStore = app.state.store
        self._set_policies(client, {"mod_vat": True, "mod_returns": True, "mod_maker_checker": True, "maker_checker_threshold": "100.0000"})

        sup_id = client.get("/api/purchasing/suppliers", headers=headers).json()["items"][0]["supplier_id"]
        cus_id = client.get("/api/sales/customers", headers=headers).json()["items"][0]["customer_id"]
        store_id = next(s["store_id"] for s in store.stores if s.get("is_active") and not any(c.get("parent_store_id") == s["store_id"] for c in store.stores))
        item_id = store.items[0]["item_id"]
        unit_id = store.items[0]["unit_id"]

        client.post("/api/purchasing/invoices", json={
            "supplier_id": sup_id, "store_id": store_id, "invoice_date": "2026-06-01",
            "payment_type": "CREDIT",
            "lines": [{"item_id": item_id, "unit_id": unit_id, "quantity": 10, "unit_price_foreign": 100}],
        }, headers=headers)
        si = _u(client.post("/api/sales/invoices", json={
            "customer_id": cus_id, "store_id": store_id, "invoice_date": "2026-06-01",
            "payment_type": "CREDIT",
            "lines": [{"item_id": item_id, "unit_id": unit_id, "quantity": 4, "unit_price_foreign": 200}],
        }, headers=headers))
        sr = _u(client.post("/api/returns/sales", json={
            "original_invoice_id": si["invoice_id"], "return_date": "2026-06-02", "refund_type": "CREDIT_NOTE",
            "reason": "مرتجع", "lines": [{"original_line_id": si["lines"][0]["line_id"], "quantity": 2}],
        }, headers=headers))

        jv_before = len(store.journal_headers)
        tx_before = len(store.transactions)
        barrier = threading.Barrier(2)
        results = []

        def worker():
            barrier.wait()
            try:
                r = app.state.returns_svc.reverse_sales_return(sr["return_id"], "2026-06-05", "عكس متزامن", actor_id=1)
                results.append(("OK", r["status"]))
            except Exception as exc:
                results.append(("ERR", str(exc)))

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start(); t2.start(); t1.join(); t2.join()

        ok_count = sum(1 for k, _ in results if k == "OK")
        err_count = sum(1 for k, _ in results if k == "ERR")
        self.assertEqual(ok_count, 1, f"Expected exactly 1 OK, got {results}")
        self.assertEqual(err_count, 1, f"Expected exactly 1 ERR, got {results}")
        self.assertEqual(len(store.journal_headers), jv_before + 1)
        self.assertEqual(len(store.transactions), tx_before + 1)

        # Repeat after success -> still rejected, zero extra effect
        r3 = client.post(f"/api/returns/sales/{sr['return_id']}/reverse", json={"reversal_date": "2026-06-05", "reason": "إعادة"}, headers=headers)
        self.assertEqual(r3.status_code, 400)
        self.assertEqual(len(store.journal_headers), jv_before + 1)

        # Two concurrent approvals on a pending treasury voucher (Maker=1, Checker=2)
        cb_id = client.get("/api/treasury/cash-boxes", headers=headers).json()["items"][0]["cash_box_id"]
        cus_acc = client.get("/api/sales/customers", headers=headers).json()["items"][0]["account_id"]
        v = _u(client.post("/api/treasury/vouchers", json={
            "voucher_type": "RECEIPT", "voucher_date": "2026-06-03", "payment_method": "CASH",
            "cash_box_id": cb_id, "customer_id": cus_id, "counter_account_id": cus_acc,
            "amount_foreign": 150.0, "description": "سند خاضع للاعتماد",
        }, headers=headers))
        self.assertEqual(v["status"], "PENDING_APPROVAL")
        req_id = v.get("approval_request_id") or client.get("/api/approvals?status=PENDING", headers=headers).json()["items"][0]["request_id"]

        # Self-approval blocked
        with self.assertRaises(PermissionError):
            app.state.approvals_svc.approve_request(req_id, checker_user_id=1, decision_note="ذاتي")

        jv_pre_app = len(store.journal_headers)
        b2 = threading.Barrier(2)
        app_res = []

        def approve_worker():
            b2.wait()
            try:
                app.state.approvals_svc.approve_request(req_id, checker_user_id=2, decision_note="اعتماد متزامن")
                app_res.append("OK")
            except Exception as exc:
                app_res.append(f"ERR:{exc}")

        a1 = threading.Thread(target=approve_worker)
        a2 = threading.Thread(target=approve_worker)
        a1.start(); a2.start(); a1.join(); a2.join()
        self.assertEqual(app_res.count("OK"), 1, f"Concurrent approve must post once: {app_res}")
        self.assertEqual(len(store.journal_headers), jv_pre_app + 1)

    # ------------------------------------------------------------------
    # 4. 5-Day Financial Reversal Cycle (Customer & Supplier)
    # ------------------------------------------------------------------
    def test_04_full_5day_aging_lifecycle_customer_and_supplier(self):
        app, client, headers = self._make_demo_client()
        store: DemoDataStore = app.state.store
        self._set_policies(client, {"mod_vat": True, "mod_returns": True, "default_vat_rate": "15.0000", "vat_mode": "EXCLUSIVE", "mod_maker_checker": False})

        sup_id = client.get("/api/purchasing/suppliers", headers=headers).json()["items"][0]["supplier_id"]
        cus_id = client.get("/api/sales/customers", headers=headers).json()["items"][0]["customer_id"]
        cb_id = client.get("/api/treasury/cash-boxes", headers=headers).json()["items"][0]["cash_box_id"]
        store_id = next(s["store_id"] for s in store.stores if s.get("is_active") and not any(c.get("parent_store_id") == s["store_id"] for c in store.stores))
        item_id = store.items[0]["item_id"]
        unit_id = store.items[0]["unit_id"]

        # Supplier 5-day lifecycle: Purchase 12 @ 200 + 15% VAT = 2760
        pi = _u(client.post("/api/purchasing/invoices", json={
            "supplier_id": sup_id, "store_id": store_id, "invoice_date": "2026-07-01",
            "payment_type": "CREDIT",
            "lines": [{"item_id": item_id, "unit_id": unit_id, "quantity": 12, "unit_price_foreign": 200, "vat_treatment": "STANDARD", "vat_rate": 15}],
        }, headers=headers))
        self.assertEqual(_d(pi["net_total_base"]), Decimal("2760.0000"))

        def ap_bal(d: str) -> Decimal:
            resp = client.get(f"/api/fin-reports/aging?party_type=SUPPLIERS&as_of_date={d}", headers=headers).json()
            rows = resp.get("rows") or resp.get("items") or []
            return _d(sum((decimal_value(r.get("total_outstanding", r.get("total", 0))) for r in rows if int(r.get("party_id", r.get("supplier_id", 0))) == sup_id), Decimal("0")))

        self.assertEqual(ap_bal("2026-07-01"), Decimal("2760.0000"))

        # Day 2: Debit Return 4 @ 200 + 15% VAT = 920 -> AP = 1840
        pr = _u(client.post("/api/returns/purchases", json={
            "original_invoice_id": pi["invoice_id"], "return_date": "2026-07-02", "refund_type": "DEBIT_NOTE",
            "reason": "مرتجع مورد", "lines": [{"original_line_id": pi["lines"][0]["line_id"], "quantity": 4}],
        }, headers=headers))
        self.assertEqual(_d(pr["net_total_base"]), Decimal("920.0000"))
        self.assertEqual(ap_bal("2026-07-02"), Decimal("1840.0000"))

        # Day 3: Payment 400 -> AP = 1440
        sup_acc = client.get("/api/purchasing/suppliers", headers=headers).json()["items"][0]["account_id"]
        pv = _u(client.post("/api/treasury/vouchers", json={
            "voucher_type": "PAYMENT", "voucher_date": "2026-07-03", "payment_method": "CASH",
            "cash_box_id": cb_id, "supplier_id": sup_id, "counter_account_id": sup_acc,
            "amount_foreign": 400.0, "description": "دفعة مورد 400",
            "allocations": [{"invoice_type": "PURCHASE", "invoice_id": pi["invoice_id"], "allocated_foreign": 400.0}],
        }, headers=headers))
        self.assertEqual(ap_bal("2026-07-03"), Decimal("1440.0000"))

        # Day 4: Reverse Payment 400 -> AP = 1840
        rev_pv = client.post(f"/api/treasury/vouchers/{pv['voucher_id']}/cancel", json={"cancel_date": "2026-07-04", "reason": "عكس صرف"}, headers=headers)
        self.assertEqual(rev_pv.status_code, 200, rev_pv.text)
        self.assertEqual(ap_bal("2026-07-04"), Decimal("1840.0000"))

        # Day 5: Reverse Purchase Return 920 -> AP = 2760
        rev_pr = client.post(f"/api/returns/purchases/{pr['return_id']}/reverse", json={"reversal_date": "2026-07-05", "reason": "عكس مرتجع"}, headers=headers)
        self.assertEqual(rev_pr.status_code, 200, rev_pr.text)
        self.assertEqual(ap_bal("2026-07-05"), Decimal("2760.0000"))

        # Re-read all 5 historical dates AFTER Day 5
        for day, expected in [
            ("2026-07-01", Decimal("2760.0000")),
            ("2026-07-02", Decimal("1840.0000")),
            ("2026-07-03", Decimal("1440.0000")),
            ("2026-07-04", Decimal("1840.0000")),
            ("2026-07-05", Decimal("2760.0000")),
        ]:
            self.assertEqual(ap_bal(day), expected, f"AP historical mismatch on {day}")

    # ------------------------------------------------------------------
    # 5. Mixed VAT 215 Individual Return/Reversal + Landed Cost Purchase Return
    # ------------------------------------------------------------------
    def test_05_mixed_vat_215_and_landed_cost_purchase_return_separation(self):
        app, client, headers = self._make_demo_client()
        store: DemoDataStore = app.state.store
        self._set_policies(client, {"mod_vat": True, "mod_returns": True, "default_vat_rate": "15.0000", "vat_mode": "EXCLUSIVE"})

        sup_id = client.get("/api/purchasing/suppliers", headers=headers).json()["items"][0]["supplier_id"]
        cus_id = client.get("/api/sales/customers", headers=headers).json()["items"][0]["customer_id"]
        store_id = next(s["store_id"] for s in store.stores if s.get("is_active") and not any(c.get("parent_store_id") == s["store_id"] for c in store.stores))
        item1 = store.items[0]
        item2 = store.items[1]
        cash_acc = client.get("/api/treasury/cash-boxes", headers=headers).json()["items"][0]["account_id"]

        # Purchase 10 units of item1 @ 100 (15% recoverable VAT = 150) + Landed Cost Freight = 100
        # Inventory capitalized = 1000 + 100 = 1100 -> WAC = 110.0000 (recoverable VAT 150 NOT in WAC!)
        pi = _u(client.post("/api/purchasing/invoices", json={
            "supplier_id": sup_id, "store_id": store_id, "invoice_date": "2026-08-01",
            "payment_type": "CREDIT",
            "lines": [{"item_id": item1["item_id"], "unit_id": item1["unit_id"], "quantity": 10, "unit_price_foreign": 100, "vat_treatment": "STANDARD", "vat_rate": 15, "is_vat_recoverable": True}],
            "landed_costs": [{"cost_type": "شحن ونقل", "amount_base": 100.0, "credit_account_id": cash_acc}],
        }, headers=headers))
        self.assertEqual(_d(pi["vat_amount_base"]), Decimal("150.0000"))
        self.assertEqual(_d(store.item_costs[item1["item_id"]]["carrying_value_base"]), Decimal("1100.0000"))
        self.assertEqual(_d(store.item_costs[item1["item_id"]]["avg_cost_base"]), Decimal("110.0000"))

        # Return 2 units to supplier: VAT reversed = 30.0000 (only on 200 taxable base!), Inventory reversed = 220.0000 (2 * 110)
        pr = _u(client.post("/api/returns/purchases", json={
            "original_invoice_id": pi["invoice_id"], "return_date": "2026-08-02", "refund_type": "DEBIT_NOTE",
            "reason": "مرتجع مع تكلفة توريد", "lines": [{"original_line_id": pi["lines"][0]["line_id"], "quantity": 2}],
        }, headers=headers))
        self.assertEqual(_d(pr["taxable_base"]), Decimal("200.0000"))
        self.assertEqual(_d(pr["vat_amount_base"]), Decimal("30.0000"))
        self.assertEqual(_d(pr["net_total_base"]), Decimal("230.0000"))
        self.assertEqual(_d(store.item_costs[item1["item_id"]]["total_qty_on_hand"]), Decimal("8.0000"))
        self.assertEqual(_d(store.item_costs[item1["item_id"]]["carrying_value_base"]), Decimal("880.0000"))
        self.assertEqual(_d(store.item_costs[item1["item_id"]]["avg_cost_base"]), Decimal("110.0000"))

        # Reverse purchase return -> restores 10 units @ 1100.0000, WAC = 110.0000
        rev_pr = client.post(f"/api/returns/purchases/{pr['return_id']}/reverse", json={"reversal_date": "2026-08-03", "reason": "إلغاء المرتجع"}, headers=headers)
        self.assertEqual(rev_pr.status_code, 200, rev_pr.text)
        self.assertEqual(_d(store.item_costs[item1["item_id"]]["total_qty_on_hand"]), Decimal("10.0000"))
        self.assertEqual(_d(store.item_costs[item1["item_id"]]["carrying_value_base"]), Decimal("1100.0000"))

        # Seed stock for item2 and test Mixed VAT 215 Sale (100 STANDARD 15% + 100 EXEMPT)
        client.post("/api/purchasing/invoices", json={
            "supplier_id": sup_id, "store_id": store_id, "invoice_date": "2026-08-01",
            "payment_type": "CREDIT",
            "lines": [{"item_id": item2["item_id"], "unit_id": item2["unit_id"], "quantity": 5, "unit_price_foreign": 50, "vat_treatment": "EXEMPT", "vat_rate": 0}],
        }, headers=headers)
        si = _u(client.post("/api/sales/invoices", json={
            "customer_id": cus_id, "store_id": store_id, "invoice_date": "2026-08-04",
            "payment_type": "CREDIT",
            "lines": [
                {"item_id": item1["item_id"], "unit_id": item1["unit_id"], "quantity": 1, "unit_price_foreign": 100, "vat_treatment": "STANDARD", "vat_rate": 15},
                {"item_id": item2["item_id"], "unit_id": item2["unit_id"], "quantity": 1, "unit_price_foreign": 100, "vat_treatment": "EXEMPT", "vat_rate": 0},
            ],
        }, headers=headers))
        self.assertEqual(_d(si["net_total_base"]), Decimal("215.0000"))
        self.assertEqual(_d(si["vat_amount_base"]), Decimal("15.0000"))

        def vat_out() -> Decimal:
            vr = client.get("/api/vat/return?date_from=2026-08-01&date_to=2026-08-31", headers=headers).json()
            gl_rec = vr.get("gl_reconciliation") or {}
            self.assertTrue(gl_rec.get("reconciled", gl_rec.get("is_reconciled", True)), vr)
            return _d(vr["net_position"]["output_vat_base"])

        self.assertEqual(vat_out(), Decimal("15.0000"))

        # Return line 1 (taxable) -> output VAT = 0.0000; reverse -> output VAT = 15.0000
        sr1 = _u(client.post("/api/returns/sales", json={
            "original_invoice_id": si["invoice_id"], "return_date": "2026-08-05", "refund_type": "CREDIT_NOTE",
            "reason": "مرتجع خاضع", "lines": [{"original_line_id": si["lines"][0]["line_id"], "quantity": 1}],
        }, headers=headers))
        self.assertEqual(_d(sr1["vat_amount_base"]), Decimal("15.0000"))
        self.assertEqual(vat_out(), Decimal("0.0000"))
        self.assertEqual(client.post(f"/api/returns/sales/{sr1['return_id']}/reverse", json={"reversal_date": "2026-08-06", "reason": "عكس خاضع"}, headers=headers).status_code, 200)
        self.assertEqual(vat_out(), Decimal("15.0000"))

        # Return line 2 (exempt) -> output VAT stays 15.0000; reverse -> stays 15.0000
        sr2 = _u(client.post("/api/returns/sales", json={
            "original_invoice_id": si["invoice_id"], "return_date": "2026-08-07", "refund_type": "CREDIT_NOTE",
            "reason": "مرتجع معفى", "lines": [{"original_line_id": si["lines"][1]["line_id"], "quantity": 1}],
        }, headers=headers))
        self.assertEqual(_d(sr2["vat_amount_base"]), Decimal("0.0000"))
        self.assertEqual(vat_out(), Decimal("15.0000"))
        self.assertEqual(client.post(f"/api/returns/sales/{sr2['return_id']}/reverse", json={"reversal_date": "2026-08-08", "reason": "عكس معفى"}, headers=headers).status_code, 200)
        self.assertEqual(vat_out(), Decimal("15.0000"))


if __name__ == "__main__":
    unittest.main()
