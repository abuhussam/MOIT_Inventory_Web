"""Field candidate regression. All data is synthetic."""
import unittest
from unittest.mock import patch
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from decimal import Decimal
import test_phase23_acceptance as fixture
from app.posting_transaction import transaction
from app.routes_purchasing import PurchaseInvoicePayload


class Closure(unittest.TestCase):
    def setUp(self):
        c=self.case=fixture.IntegratedFinancialAcceptance()
        c.setUp()
        self.f=c.f
        self.store=c.store

    def test_purchase_does_not_materialize_unrelated_catalog(self):
        with patch.object(self.f.master,'list_items',side_effect=AssertionError('full catalogue')), \
             patch.object(self.f.purchasing,'list_suppliers',side_effect=AssertionError('all supplier balances')):
            inv=self.case.buy()
        self.assertEqual(inv['net_total_base'],1200)
        self.assertEqual(inv['lines'][0]['item_code'],self.case.item['item_code'])
        self.assertEqual(inv['supplier_name'],self.f.supplier['supplier_name'])

    def test_bidirectional_invoice_link_is_atomic_and_cannot_be_reassigned(self):
        gl = self.f.purchasing.gl
        original = gl._link_new_invoice
        before = self.case.snapshot()
        def fail_after_link(*args):
            original(*args)
            raise RuntimeError("after reverse link")
        with patch.object(gl, "_link_new_invoice", side_effect=fail_after_link):
            with self.assertRaisesRegex(RuntimeError, "after reverse link"):
                self.case.buy()
        self.assertEqual(before, self.case.snapshot())
        invoice = self.case.buy()
        key = invoice["journal_id"]
        row = next(h for h in self.store.journal_headers if h["journal_id"] == key)
        self.assertEqual((row["source_module"],row["source_ref_id"]), ("PURCHASE_INV", invoice["invoice_id"]))
        with self.assertRaises(ValueError):
            with transaction(self.store):
                original(key, "PURCHASE_INV", invoice["invoice_id"] + 1)
        self.assertEqual(row["source_ref_id"], invoice["invoice_id"])

    def test_inactive_invoice_branch(self):
        self.store.branches[0]['is_active']=False
        before=self.case.snapshot()
        with self.assertRaises(ValueError):
            self.case.buy(dict(self.case.data,branch_id=self.store.branches[0]['branch_id']))
        self.assertEqual(before,self.case.snapshot())

    def test_inactive_invoice_currency(self):
        cur=next(c for c in self.store.currencies if c['is_base'])
        cur['is_active']=False
        before=self.case.snapshot()
        with self.assertRaises(ValueError):
            self.case.buy(dict(self.case.data,currency_id=cur['currency_id']))
        self.assertEqual(before,self.case.snapshot())

    def test_inactive_unit(self):
        unit=next(u for u in self.store.units if u['unit_id']==self.case.item['unit_id'])
        unit['is_active']=False
        before=self.case.snapshot()
        with self.assertRaises(ValueError):
            self.case.buy()
        self.assertEqual(before,self.case.snapshot())

    def test_party_audit_failure(self):
        for party,svc in [('supplier',self.f.purchasing),('customer',self.f.sales)]:
            collection=party+'s'
            for action in ('create','update'):
                with self.subTest(party=party,action=action):
                    original=deepcopy(getattr(self.store,collection))
                    args=({party+'_name':'تجربة'},1) if action=='create' else (original[0][party+'_id'],{'phone':'00023'},1)
                    with patch.object(self.store,'write_audit_log',side_effect=RuntimeError('fault')):
                        with self.assertRaisesRegex(RuntimeError,'fault'):
                            getattr(svc,action+'_'+party)(*args)
                    self.assertEqual(original,getattr(self.store,collection))

    def test_manual_code_does_not_block_auto_number(self):
        for party,prefix,svc in [('supplier','SUP',self.f.purchasing),('customer','CUS',self.f.sales)]:
            with self.subTest(party=party):
                create=getattr(svc,'create_'+party)
                n=len(getattr(self.store,party+'s'))
                explicit=f'{prefix}-{n+2:03d}'
                create({party+'_code':explicit,party+'_name':'اسم'},1)
                saved=create({party+'_name':'اسم ثان'},1)
                self.assertNotEqual(saved[party+'_code'],explicit)

    def test_alias_and_nested_rollback(self):
        entry={'items':[{'amount':Decimal('1.0001')}], 'text':'نص'}
        self.store.pos_drafts=[entry,entry]
        with self.assertRaisesRegex(RuntimeError,'cancel'):
            with transaction(self.store):
                self.assertIs(self.store.pos_drafts[0],self.store.pos_drafts[1])
                self.store.pos_drafts[0]['items'][0]['amount']=0
                raise RuntimeError('cancel')
        self.assertEqual(entry['items'][0]['amount'],Decimal('1.0001'))

    def test_foreign_actor_cannot_repeat_a_post(self):
        from app.posting_transaction import PostingConflict
        req = dict(self.case.data, request_id=str(uuid4()))
        original = self.case.buy(req)
        before = self.case.snapshot()
        for payload in (req, dict(req, notes="modified")):
            with self.assertRaises(PostingConflict):
                self.f.purchasing.create_purchase_invoice(payload, 2)
        self.assertEqual(before, self.case.snapshot())
        self.assertEqual(self.case.buy(req)["invoice_id"], original["invoice_id"])

    def test_admin_rollback_and_duplicate_names(self):
        master = self.f.master
        fields = ("users", "permissions", "vehicles", "lookups", "audit_logs")
        snapshot = lambda: deepcopy([getattr(self.store, f) for f in fields])
        user = self.store.users[2]
        with self.assertRaises(ValueError):
            master.save_user(self.store.users[1]["username"], "duplicate", True, None, 1, 2)
        before = snapshot()
        for fn, args in [
            (master.save_user, (user["username"], "changed", False, None, 1, 2)),
            (master.save_user_permissions_matrix, (2, [], 1)),
            (master.create_lookup, ("drivers", "اختبار", 1)),
            (master.update_lookup, ("drivers", self.store.lookups["drivers"][0]["id"], "جديد", False, 1)),
            (master.save_vehicle, (dict(unique_no="تجربة"), 1)),
            (master.save_vehicle, (dict(unique_no="تعديل"), 1, 1)),
        ]:
            with self.subTest(fn=fn.__name__), patch.object(self.store, "_append_audit", side_effect=RuntimeError("audit")):
                with self.assertRaisesRegex(RuntimeError, "audit"):
                    fn(*args)
                self.assertEqual(before, snapshot())

    def test_item_link_rejection_before_write(self):
        m = self.f.master
        missing = 2147483647
        self.store.units[-1]["is_active"] = False
        before = deepcopy([self.store.items, self.store.item_units, self.store.audit_logs])
        item = self.store.items[0]
        with self.assertRaises(ValueError):
            m.update_item(item["item_id"], "معدل", missing, 1, True, 1)
        for unit in (missing, self.store.units[-1]["unit_id"]):
            with self.assertRaises(ValueError):
                m.update_item(item["item_id"], "معدل", 1, unit, True, 1)
            with self.assertRaises(ValueError):
                m.create_item("جديد", 1, unit, 1)
        with self.assertRaises(ValueError):
            m.create_item("جديد", missing, 1, 1)
        with self.assertRaises(ValueError):
            m.add_item_unit(missing, 1, 2, True, 1)
        self.assertEqual(before, [self.store.items, self.store.item_units, self.store.audit_logs])

    def test_lost_answer_replay(self):
        request=dict(self.case.data,request_id=str(uuid4()))
        before=len(self.store.journal_headers)
        self.case.buy(request)
        with ThreadPoolExecutor(10) as workers:
            invoices=list(workers.map(lambda _:self.case.buy(request),range(20)))
        self.assertEqual(len({x['invoice_id'] for x in invoices}),1)
        self.assertEqual(len(self.store.journal_headers),before+1)

    def test_boolean_ids_in_nested_contract(self):
        for field in ('item_id','unit_id','quantity','unit_price_foreign'):
            data=deepcopy(self.case.data)
            data['lines'][0][field]=True
            with self.subTest(field=field),self.assertRaises(ValueError):
                PurchaseInvoicePayload.model_validate(data)

    def test_catalog_audit_rollback(self):
        master=self.f.master
        row=self.store.items[0]
        cat,unit=row["category_id"],row["unit_id"]
        for action,args in [(master.create_item,("جديد",cat,unit,1)),
                            (master.update_item,(row["item_id"],"تعديل",cat,unit,False,1)),
                            (master.create_store,("جديد",None,1)),
                            (master.create_unit,("جديد",1)),
                            (master.create_category,("جديد",None,1))]:
            def snapshot():
                return deepcopy([getattr(self.store,t) for t in ("items","item_units","categories","stores","units")])
            with self.subTest(method=action.__name__):
                previous=snapshot()
                with patch.object(self.store,"write_audit_log",side_effect=RuntimeError("audit")),self.assertRaises(RuntimeError):
                    action(*args)
                self.assertEqual(previous,snapshot())

    def test_catalog_nested_transaction_rollback(self):
        row=self.store.items[0]
        before=deepcopy(self.store.items)
        with self.assertRaises(RuntimeError):
            with transaction(self.store):
                self.f.master.create_item("جديد",row["category_id"],row["unit_id"],1)
                self.assertEqual(len(self.store.items),len(before)+1)
                raise RuntimeError("late failure")
        self.assertEqual(self.store.items,before)

    def test_catalog_pages_and_parallel_codes(self):
        m=self.f.master
        r=self.store.items[0]
        with ThreadPoolExecutor(10) as pool:
            codes=list(pool.map(lambda n:m.create_item(f"اختبار {n}",r["category_id"],r["unit_id"],1)["item_code"],range(20)))
        self.assertEqual(len(set(codes)),20)
        all_rows=m.list_items()
        for page in (1,2,10**15):
            data=m.list_items_paged(page=page,page_size=3)
            n=(data["page"]-1)*3
            self.assertEqual((data["items"],data["total_count"]),(all_rows[n:n+3],len(all_rows)))


class LiveSessionSnapshot(unittest.TestCase):
    def test_fresh_snapshot_per_request_across_workers(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from app.config import SecurityStateStore
        from app.security import issue_session_token
        with TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            a, b = SecurityStateStore(path), SecurityStateStore(path)

            def issue():
                return issue_session_token(1, "user", "اختبار", b.get_token_version(1),
                                           b.signing_secret, 300)

            token = issue()
            with patch.object(a, "_load_or_init", wraps=a._load_or_init) as load:
                payload, version = a.read_verified_session(token)
                self.assertEqual(payload["ver"], version)
                load.assert_called_once_with()
            b.revoke_session(payload["jti"], payload["exp"])
            self.assertEqual(a.read_verified_session(token), (None, None))
            fresh = issue()
            b.bump_token_version(1)
            payload, version = a.read_verified_session(fresh)
            self.assertNotEqual(payload["ver"], version)
            fresh = issue()
            b.rotate_signing_secret()
            self.assertEqual(a.read_verified_session(fresh), (None, None))
            self.assertEqual(a.read_verified_session("bad"), (None, None))


class SessionAndPurchaseReads(unittest.TestCase):
    def test_live_session_no_hash_no_grant_and_inactive(self):
        from app.db import SqlServerDataStore
        from app.permissions import has_permission
        from unittest.mock import MagicMock
        store = object.__new__(SqlServerDataStore)
        connection = MagicMock()
        cursor = connection.__enter__.return_value.cursor.return_value
        store._connect = MagicMock(return_value=connection)
        user = (7, 'reader', 'قارئ')
        cursor.fetchall.side_effect = [
            [user + ('ITEMS', 1, 0, 0, 0, 0), user + ('Stores', 0, 1, 0, 0, 0)],
            [user + ('Items', 0, 0, 0, 0, 0)],
            [user + (None,) * 6], [],
        ]
        identity, grants = store.read_session_permissions(7)
        self.assertEqual(identity, dict(user_id=7, username='reader', full_name='قارئ'))
        self.assertTrue(has_permission(grants, 'Items'))
        self.assertFalse(has_permission(grants, 'Items', 'add'))
        self.assertTrue(has_permission(grants, 'Stores', 'add'))
        self.assertNotIn("N'Items'", cursor.execute.call_args.args[0])
        _, fresh = store.read_session_permissions(7, items_only=True)
        self.assertFalse(has_permission(fresh, 'Items'))
        sql, params = cursor.execute.call_args.args
        self.assertIn("N'Items'", sql)
        self.assertIn("U.IsActive=1", sql)
        self.assertNotIn('Password', sql)
        self.assertEqual(params, (7,))
        self.assertEqual(store.read_session_permissions(7, items_only=True), (identity, {}))
        self.assertEqual(store.read_session_permissions(7), (None, {}))
        for call in (store._connect, cursor.execute, cursor.close):
            self.assertEqual(call.call_count, 4)

    def test_session_deferred_error_cannot_grant(self):
        from app.db import SqlServerDataStore
        from unittest.mock import MagicMock
        store = object.__new__(SqlServerDataStore)
        store._connect = MagicMock()
        cursor = store._connect.return_value.__enter__.return_value.cursor.return_value
        cursor.fetchall.return_value = [(1, 'u', 'u', 'Items', True, False, False, False, False)]
        cursor.nextset.side_effect = RuntimeError('late SQL error')
        with self.assertRaisesRegex(RuntimeError, 'late SQL error'):
            store.read_session_permissions(1, items_only=True)
        cursor.close.assert_called_once()

    def test_bulk_purchase_preserves_repeats_cost_and_order(self):
        c = fixture.IntegratedFinancialAcceptance()
        c.setUp()
        line = c.data['lines'][0]
        lines = [dict(line, quantity=i, unit_price_foreign=100+i) for i in range(1, 11)]
        master = c.f.purchasing.master
        before = c.f.purchasing.get_item_cost(line['item_id'])
        with patch.object(master, 'list_item_units_bulk', wraps=master.list_item_units_bulk) as bulk, \
             patch.object(master, 'list_item_units', side_effect=AssertionError('per-line read')):
            invoice = c.buy(dict(c.data, lines=lines))
            bulk.assert_called_once()
        self.assertEqual([x['quantity'] for x in invoice['lines']], list(range(1, 11)))
        self.assertEqual(invoice['net_total_base'], 5885)
        after = c.f.purchasing.get_item_cost(line['item_id'])
        self.assertEqual(after['carrying_value_base'] - before['carrying_value_base'], 5885)
        self.assertEqual(after['total_qty_on_hand'] - before['total_qty_on_hand'], 55)

    def test_bulk_purchase_rejects_unlinked_last_unit_without_writes(self):
        c = fixture.IntegratedFinancialAcceptance()
        c.setUp()
        line = c.data['lines'][0]
        before = c.snapshot()
        with self.assertRaisesRegex(ValueError, 'غير مرتبطة'):
            c.buy(dict(c.data, lines=[line, dict(line, unit_id=999999)]))
        self.assertEqual(c.snapshot(), before)


class RelatedRecordRollback(unittest.TestCase):
    def setUp(self):
        self.case = fixture.IntegratedFinancialAcceptance()
        self.case.setUp()
        self.f, self.db = self.case.f, self.case.store

    def snapshot(self):
        return deepcopy({k: v for k, v in vars(self.db).items() if isinstance(v, (dict, list, set))})

    def assert_unchanged(self, before):
        after = self.snapshot()
        self.assertEqual(sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k)), [])

    def test_duplicate_box_and_bank_cannot_leave_orphan_account(self):
        for create, data in [
            (self.f.treasury.create_cash_box, dict(box_code='TSTBOX', box_name='صندوق')),
            (self.f.treasury.create_bank_account, dict(bank_code='TSTBANK', bank_name='بنك')),
        ]:
            with self.subTest(create=create.__name__):
                create(data, 1)
                before = self.snapshot()
                with self.assertRaises(ValueError):
                    create(data, 1)
                self.assert_unchanged(before)

    def test_related_records_on_late_audit_error(self):
        tid = self.case.buy()['stock_trans_id']
        sid = self.case.data['store_id']
        operations = [
            lambda: self.f.acct.save_branch(dict(branch_name='اختبار', is_main=True, store_ids=[sid]), 1),
            lambda: self.f.acct.save_cost_center(dict(center_name='اختبار'), 1),
            lambda: self.f.treasury.create_cash_box(dict(box_name='صندوق'), 1),
            lambda: self.f.treasury.create_bank_account(dict(bank_name='بنك'), 1),
            lambda: self.f.ops.add_attachment(tid, 'a.pdf', b'test', 1),
            lambda: self.f.ops.create_annual_session(2026, sid, '2026-01-11', '', 1),
        ]
        for i, run in enumerate(operations):
            with self.subTest(case=i):
                before = self.snapshot()
                with patch.object(self.db, '_append_audit', side_effect=RuntimeError('audit failed')):
                    with self.assertRaisesRegex(RuntimeError, 'audit failed'):
                        run()
                self.assert_unchanged(before)

    def test_barcode_and_count_in_parent_rollback(self):
        from app.pos_barcodes import add_unit_barcode, delete_unit_barcode
        self.case.buy()
        self.f.ops.create_annual_session(2026, self.case.data['store_id'], '2026-01-11', '', 1)
        line = self.db.annual_lines[-1]['inventory_line_id']
        uid = self.db.item_units[0]['item_unit_id']
        add_unit_barcode(self.db, uid, 'TEST92', 1)
        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, 'abort'):
            with transaction(self.db):
                delete_unit_barcode(self.db, uid, 'TEST92', 1)
                add_unit_barcode(self.db, uid, 'TEST93', 1)
                self.f.ops.save_annual_line(line, 27, 'اختبار', 1)
                raise RuntimeError('abort')
        self.assert_unchanged(before)

    def test_invalid_treasury_reference_before_creating_account(self):
        for key in ('branch_id', 'currency_id'):
            for create, data in [(self.f.treasury.create_bank_account, dict(bank_name='بنك')),
                                 (self.f.treasury.create_cash_box, dict(box_name='صندوق'))]:
                before = self.snapshot()
                with self.assertRaises(ValueError):
                    create(dict(data, **{key: 999999}), 1)
                self.assert_unchanged(before)

    def test_closed_count_cannot_be_overwritten(self):
        self.case.buy()
        self.f.ops.create_annual_session(2026, self.case.data['store_id'], '2026-01-11', '', 1)
        line = self.db.annual_lines[-1]
        item = next(i for i in self.db.items if i['item_id'] == line['item_id'])
        for status in ('APPROVED', 'CLOSED', 'CANCELLED'):
            self.db.annual_sessions[-1]['status'] = status
            before = self.snapshot()
            with self.assertRaises(ValueError):
                self.f.ops.save_annual_line(line['inventory_line_id'], 11, '', 1)
            with self.assertRaises(ValueError):
                self.f.ops.scan_increment_annual_line(line['inventory_id'], item['item_code'], actor_id=1)
            self.assert_unchanged(before)


class AccountingWriteIntegrity(unittest.TestCase):
    def setUp(self):
        from app.db import DemoDataStore
        from app.accounting_store import AccountingCoreService
        self.store = DemoDataStore()
        self.service = AccountingCoreService(self.store)

    def snapshot(self):
        return deepcopy({k:v for k,v in vars(self.store).items() if isinstance(v, (list,dict))})

    def test_audit_abort_rolls_back_calendar_currency_rates_and_window(self):
        svc = self.service
        unit = next(c for c in self.store.currencies if not c["is_base"])
        for name, op in [
            ('year', lambda: svc.create_fiscal_year("Z2088", "سنة", "2088-01-01", "2088-12-31", 1)),
            ('currency', lambda: svc.save_currency(dict(currency_code="T99",currency_name="عملة"),1)),
            ('rate', lambda: svc.add_exchange_rate(unit["currency_id"], "2026-03-03", 2, "", 1, force_override=True)),
            ('window', lambda: svc.save_posting_window(14, 5, 1)),
        ]:
            with self.subTest(case=name):
                before = self.snapshot()
                with patch.object(self.store, '_append_audit', side_effect=RuntimeError("audit")):
                    with self.assertRaisesRegex(RuntimeError, "audit"):
                        op()
                after = self.snapshot()
                self.assertEqual([k for k in before.keys() | after.keys() if before.get(k)!=after.get(k)], [])

    def test_bad_periods_and_missing_dates_rejected_atomically(self):
        for start,end in [("2088-04-01","2088-05-01"),("","2088-12-31"),("2088-01-01","")]:
            with self.subTest(start=start, end=end):
                before = self.snapshot()
                with self.assertRaises(ValueError):
                    self.service.create_fiscal_year("Y", "سنة", start, end, 1)
                self.assertEqual(before, self.snapshot())

    def test_non_calendar_year_leap_day_and_contiguity(self):
        from datetime import date, timedelta
        fy = self.service.create_fiscal_year("FY88", "سنة", "2087-07-01", "2088-06-30", 1)
        self.assertEqual(len(fy["periods"]),12)
        self.assertEqual(fy["periods"][7]["end_date"], "2088-02-29")
        day=date.fromisoformat(fy["start_date"])
        for p in fy['periods']:
            self.assertEqual(day.isoformat(),p["start_date"])
            day=date.fromisoformat(p["end_date"])+timedelta(days=1)
        self.assertEqual(day.isoformat(),"2088-07-01")

    def test_sql_utf16_capacity_and_reference_integrity(self):
        svc = self.service
        for k,op in [
            ('branch',lambda:svc.save_branch(dict(branch_name='ع'*149+'😀'),1)),
            ('currency',lambda:svc.save_currency(dict(currency_name='ع'*99+'😀',currency_code='X11'),1)),
            ('account',lambda:svc.create_account(dict(account_name='ع'*199+'😀',root_type='ASSET'),1)),
            ('center',lambda:svc.save_cost_center(dict(center_name='ع'*149+'😀'),1)),
            ('currency_ref',lambda:svc.create_account(dict(account_name='أصل',root_type='ASSET',currency_id=999999),1)),
            ('center_ref',lambda:svc.save_cost_center(dict(center_name='أ',parent_center_id=999999),1)),
            ('branch_ref',lambda:svc.save_cost_center(dict(center_name='ب',branch_id=999999),1)),
        ]:
            with self.subTest(case=k):
                before=self.snapshot()
                with self.assertRaises(ValueError):
                    op()
                self.assertEqual(before,self.snapshot())

    def test_duplicate_center_on_edit_and_create(self):
        one=self.service.save_cost_center(dict(center_name='أ',center_code='C81'),1)
        two=self.service.save_cost_center(dict(center_name='ب',center_code='C82'),1)
        self.assertNotEqual(one['cost_center_id'],two['cost_center_id'])
        for key in (None,two['cost_center_id']):
            with self.subTest(key=key):
                before=self.snapshot()
                with self.assertRaises(ValueError):
                    self.service.save_cost_center(dict(center_name='ج',center_code='c81'),1,key)
                self.assertEqual(before,self.snapshot())
