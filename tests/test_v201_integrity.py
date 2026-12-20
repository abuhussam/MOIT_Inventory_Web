"""Reliability closure: synthetic data only. Includes negative cases and an independent ledger."""
import unittest
from datetime import date
from copy import deepcopy
from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import Mock, patch
from fastapi import FastAPI, APIRouter
from fastapi.testclient import TestClient
from app.validators import validate_iso_date
from app.amounts import decimal_value
from app.routes_sales import ItemPricePayload
from app.routes_master import ItemUnitPayload
from app.decimal_route import DecimalJSONRoute
from app.posting_transaction import transaction
from app.db_bootstrap import split_sql_batches
from app.unit_utils import format_unit_breakdown
import test_phase23_acceptance as fixture


class Boundaries(unittest.TestCase):
    def test_go_windows(self):
        self.assertEqual(split_sql_batches("SELECT 1\r\nGO\r\nSELECT 2\r\nGO\r\n"),["SELECT 1","SELECT 2"])

    def test_dates(self):
        self.assertEqual(validate_iso_date("2024-02-29T12:00:00Z"),"2024-02-29")
        for bad in ("2026-01-01junk","2024-02-29T25:00","2023-02-29"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                validate_iso_date(bad)

    def test_numeric(self):
        for bad in ("1_2","1,234",True,"NaN","Infinity","",{},[],None):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                decimal_value(bad)
        self.assertEqual(decimal_value("١٢٫٣"),D("12.3"))
        self.assertEqual(decimal_value("1e-3"),D(".001"))

    def test_json(self):
        a=FastAPI()
        r=APIRouter(route_class=DecimalJSONRoute)
        calls=[]
        @r.post("/price")
        def price(body:ItemPricePayload):
            calls.append(body.sale_price_base)
            return True
        a.include_router(r)
        with TestClient(a,raise_server_exceptions=False) as client:
            for v in ["true","0.1000000000000000001","1, \"sale_price_base\":2","NaN","1e9999","Infinity"]:
                resp=client.post("/price",content='{"item_id":1,"unit_id":2,"sale_price_base":'+v+'}',headers={"content-type":"application/json"})
                with self.subTest(v=v):
                    self.assertIn(resp.status_code,(400,422))
            self.assertEqual(calls,[])
            self.assertEqual(client.post("/price",json=dict(item_id=1,unit_id=2,sale_price_base="١٢٫٣")).status_code,200)
            self.assertEqual(calls,[12.3])

    def test_ids_and_factor(self):
        for v in (True,"1.0000001","0.0000001","1_2"):
            with self.subTest(value=v),self.assertRaises(ValueError):
                ItemUnitPayload(unit_id=1,conversion_factor=v)
        with self.assertRaises(ValueError):
            ItemPricePayload(item_id=True,unit_id=1,sale_price_base=3)

    def test_missing_qty(self):
        for v in (None,"",float('nan'),"xx"):
            self.assertEqual(format_unit_breakdown(v,[],"حبة"),"غير متاح")
        self.assertEqual(format_unit_breakdown(0,[],"حبة"),"0 حبة")

    def test_swallowed_nested_error(self):
        conn=Mock()
        conn.cursor.return_value.nextset.return_value=None
        with self.assertRaises(ValueError):
            with transaction(SimpleNamespace(_connect=lambda:conn)) as borrowed:
                try:
                    with borrowed:
                        raise RuntimeError("simulated statement failure")
                except RuntimeError:
                    pass
        conn.commit.assert_not_called()
        conn.rollback.assert_called_once()
        conn.close.assert_called_once()


class Documents(unittest.TestCase):
    def setUp(self):
        self.case=fixture.IntegratedFinancialAcceptance()
        self.case.setUp()
        self.f=self.case.f
        item=self.case.item
        self.i,self.u=item["item_id"],item["unit_id"]

    def test_no_silent_truncation(self):
        for name in ["أ"*201,"ن"*199+"📦"]:
            with self.subTest(length=len(name)),self.assertRaises(ValueError):
                self.f.sales.create_customer({"customer_name":name},1)
        with self.assertRaises(ValueError):
            self.f.purchasing.create_supplier({"supplier_name":"مورد","supplier_code":"0"*31},1)

    def test_atomic_price(self):
        before=deepcopy(self.f.store.item_prices)
        with patch.object(self.f.store,'write_audit_log',side_effect=RuntimeError("audit")):
            with self.assertRaises(RuntimeError):
                self.f.sales.upsert_item_price(self.i,self.u,11,1,1)
        self.assertEqual(self.f.store.item_prices,before)

    def test_ref_price(self):
        with self.assertRaises(ValueError):
            self.f.sales.upsert_item_price(self.i,self.u,20,0,1,3,0.00001)
        with self.assertRaises(ValueError):
            self.f.sales.upsert_item_price(self.i,self.u,20,0,1,987654,10)
        p=self.f.sales.upsert_item_price(self.i,self.u,1.23445,0,1)
        self.assertEqual(D(str(p['sale_price_base'])),D('1.2345'))

    def test_gl_text_and_inactive(self):
        accounts=[a['account_id'] for a in self.f.acct.list_accounts() if a['is_posting'] and a['is_active'] and not a['require_cost_center']]
        lines=[dict(account_id=accounts[0],debit_foreign=1),dict(account_id=accounts[1],credit_foreign=1)]
        before=self.case.snapshot()
        for kw in (dict(description="ق"*401),dict(line_notes="س"*301),dict(cost_center_id=1)):
            description=kw.pop("description","اختبار")
            self.f.store.cost_centers[0]["is_active"]=False
            with self.subTest(key=list(kw)),self.assertRaises(ValueError):
                self.f.gl.create_journal("2026-01-10",description,[dict(lines[0],**kw),lines[1]],1)
        self.assertEqual(before,self.case.snapshot())

    def test_explicit_zero_is_not_an_omitted_reference(self):
        from app.routes_gl import JournalLinePayload
        from app.routes_treasury import VoucherCreatePayload
        from app.routes_sales import SalesInvoicePayload
        from app.routes_purchasing import PurchaseInvoicePayload
        from pydantic import ValidationError
        before = self.case.snapshot()
        for name in ("currency_id", "branch_id"):
            for value in (False, 0, "0", -1):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    self.case.buy({**self.case.data, name: value})
                self.assertEqual(self.case.snapshot(), before)
        for cls in (JournalLinePayload, VoucherCreatePayload, SalesInvoicePayload, PurchaseInvoicePayload):
            for key in {"currency_id", "branch_id", "cost_center_id"} & cls.model_fields.keys():
                with self.subTest(model=cls.__name__, field=key), self.assertRaises(ValidationError) as cm:
                    cls.model_validate({key: 0})
                self.assertIn((key,), [e["loc"] for e in cm.exception.errors()])

    def test_independent_purchase(self):
        data=deepcopy(self.case.data)
        data["lines"][0].update(quantity=1.125,unit_price_foreign=80.04)
        before=len(self.f.store.journal_headers)
        result=self.case.buy(data)
        self.assertEqual(len(self.f.store.journal_headers),before+1)
        expected=D("90.0450")
        self.assertEqual(D(str(result["net_total_base"])),expected)
        rows=[r for r in self.f.store.journal_lines if r["journal_id"]==result["journal_id"]]
        self.assertEqual(len(rows),2)
        for side in ("debit_base","credit_base"):
            self.assertEqual(sum(D(str(r[side])) for r in rows),expected)

class Isolation(unittest.TestCase):
    def test_separate_sessions(self):
        from app.main import create_app
        from app.config import AppSettings, SqlServerConfig
        from app.db import DemoDataStore
        with patch('app.main.ensure_database_initialized'):
            def path(mode,name):
                cfg=AppSettings(mode=mode,sql=SqlServerConfig(database=name))
                return create_app(cfg,store=DemoDataStore()).state.security_state.state_path
            self.assertEqual(len({path("demo","A"),path("sqlserver","A"),path("sqlserver","B")}),3)

    def test_invalid_mode(self):
        from app.main import create_app
        from app.config import AppSettings
        with self.assertRaises(ValueError):
            create_app(AppSettings(mode='sql-server'))

    def test_unknown_ledger_entry(self):
        from app.db_bootstrap import _ledger
        cur=Mock()
        cur.fetchone.return_value=(64,)
        cur.fetchall.return_value=[('999_future.sql',None)]
        with self.assertRaises(RuntimeError):
            _ledger(cur,{'006_AccountingCore.sql':'a'*64})

    def test_delayed_schema_error(self):
        import test_db_bootstrap_v102 as db
        from app.db_bootstrap import ensure_database_initialized
        from app.config import AppSettings
        conn=db._FakeConn(True,True)
        cur=conn.cur
        def delayed():
            if cur.executed[-1][0].startswith("-- Read-only v19.3"):
                raise RuntimeError("late schema failure")
            return False
        cur.nextset=delayed
        with self.assertRaisesRegex(RuntimeError,"late schema failure"):
            ensure_database_initialized(AppSettings(),pyodbc_mod=SimpleNamespace(connect=lambda *a,**k:conn))


class AdditionalBoundaries(unittest.TestCase):
    def test_boolean_keys(self):
        from app.pos_workspace import DraftEditLine
        from app.routes_archive import MoveDocumentPayload
        from app.routes_kpi import ActivateLotBody
        from app.routes_policies import PresetApplyPayload
        for model,data in [
            (DraftEditLine,dict(item_id=True,unit_id=1,quantity="1",unit_price_foreign="2")),
            (ActivateLotBody,dict(item_code="X",store_id=True,count_id=1)),
            (MoveDocumentPayload,dict(folder_id=True)),
            (PresetApplyPayload,dict(expected_revision=True))]:
            with self.subTest(name=model.__name__),self.assertRaises(ValueError):
                model(**data)

    def test_native_harness_imports_existing_functions(self):
        import ast
        from pathlib import Path
        import app.db_bootstrap as db
        tree=ast.parse(Path(__file__).with_name("test_sqlserver2014_lab.py").read_text(encoding="utf-8-sig"))
        imports=[a.name for n in ast.walk(tree) if isinstance(n,ast.ImportFrom) and n.module=='app.db_bootstrap' for a in n.names]
        self.assertTrue(imports)
        for name in imports:
            self.assertTrue(hasattr(db,name),name)

class StockUnitIntegrity(unittest.TestCase):
    def test_missing_link_cannot_post_as_base_unit(self):
        from app.purchasing_store import PurchasingService
        service = SimpleNamespace(is_demo=False)
        for links in ([], [dict(unit_id=2,conversion_factor=1,is_active=False)]):
            with self.assertRaisesRegex(ValueError, "رابط نشط"):
                PurchasingService._resolve_conversion_factor(service, 1, 2, links, posting=True)
        self.assertEqual(PurchasingService._resolve_conversion_factor(service, 1, 2,
            [dict(unit_id=2,conversion_factor=12,is_active=True)], posting=True),12)

class ApprovalIntegrity(unittest.TestCase):
    def setUp(self):
        from app.approvals_store import ApprovalsAndGuideService
        from app.db import DemoDataStore
        self.store = DemoDataStore()
        self.service = ApprovalsAndGuideService(self.store, None)
        self.data = dict(module_code="MANUAL", entity_type="CUSTOM", entity_id=None,
                         document_no="000045", amount_base="23.0001", summary_ar="اختبار", maker_user_id=1)

    def test_approval_utf16_reject_instead_of_cut(self):
        for name, size in [('document_no',60), ('module_code',40), ('entity_type',40), ('summary_ar',400)]:
            with self.subTest(field=name):
                with self.assertRaises(ValueError):
                    self.service.submit_request(**{**self.data,name:'م'*(size-1)+'🚚'})
        self.assertFalse(self.store.approval_requests)

    def test_unknown_and_unrepresentable_approval_amount(self):
        for value in (None, '', False, '99999999999999.9999'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.service.submit_request(**{**self.data, 'amount_base':value})
        self.assertFalse(self.store.approval_requests)

    def test_approval_decision_reject_before_state_change(self):
        rec=self.service.submit_request(**{**self.data,'summary_ar':'ش'*398+'🚚'})
        self.assertEqual(rec['document_no'],'000045')
        rid=rec['request_id']
        for op in [self.service.approve_request,self.service.reject_request]:
            with self.assertRaises(ValueError):
                op(rid,2,'ر'*399+'🚚')
            self.assertEqual(self.service.get_request(rid)['status'],'PENDING')
        note='م'*398+'🚚'
        self.service.reject_request(rid,2,note)
        self.assertEqual(self.service.get_request(rid)['decision_note'],note)

    def test_sql_int_and_unicode_bounds(self):
        from app.routes_kpi import ActivateLotBody
        self.assertEqual(ActivateLotBody(item_code="X", store_id=1, count_id=2147483648).count_id, 2147483648)
        with self.assertRaises(ValueError):
            ActivateLotBody(item_code="X", store_id=1, count_id=2**63)
        from app.routes_master import ItemPayload, UnitPayload
        from pydantic import ValidationError
        for v in [True,2147483648,-2147483649,"2147483648"]:
            with self.subTest(value=v),self.assertRaises(ValidationError):
                ItemPayload(item_name='م',unit_id=v,category_id=1)
        with self.assertRaises(ValidationError):
            UnitPayload(unit_name='ك'*99+'🚚')
        self.assertEqual(UnitPayload(unit_name='ك'*98+'🚚').unit_name,'ك'*98+'🚚')


class PurchaseBatchIntegrity(unittest.TestCase):
    def test_bounded_columns_order_and_failure_propagation(self):
        from app.purchasing_store import PurchasingService
        fields = ("line_no item_id unit_id quantity conversion_factor base_quantity unit_price_foreign "
                  "line_total_foreign line_total_base allocated_landed_cost_base effective_unit_cost_base "
                  "vat_treatment vat_rate vat_mode line_discount_foreign line_taxable_foreign "
                  "line_vat_foreign line_taxable_base line_vat_base is_vat_recoverable").split()
        rows = [dict.fromkeys(fields) for _ in range(101)]
        for i, row in enumerate(rows):
            row.update({field: i * 100 + j for j, field in enumerate(fields)})
            row['vat_mode'] = 'EXCLUSIVE'
            row['vat_treatment'] = 'STANDARD'
            row['unit_price_foreign'] = D("1.0001") + i
        for size in (1, 19, 20, 21, 40, 41, 100, 101):
            cur = Mock()
            PurchasingService._insert_purchase_lines(cur, 9, rows[:size])
            self.assertEqual(cur.execute.call_count, (size + 19) // 20)
            actual = []
            for call in cur.execute.call_args_list:
                sql, params = call.args
                self.assertEqual(sql.count('?'), len(params))
                self.assertNotIn('EXCLUSIVE', sql)
                self.assertLessEqual(len(params), 420)
                actual.extend(params)
            expected = [v for row in rows[:size] for v in (9, *(row[k] for k in fields))]
            self.assertEqual(expected, actual)
        cur = Mock()
        cur.execute.side_effect = [None, RuntimeError('batch interrupted')]
        with self.assertRaisesRegex(RuntimeError, 'batch interrupted'):
            PurchasingService._insert_purchase_lines(cur, 9, rows)
        self.assertEqual(cur.execute.call_count, 2)
