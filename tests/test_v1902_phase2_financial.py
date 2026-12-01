"""Phase 2 focused HTTP and transaction tests using isolated demo stores."""
import copy
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from app.backup_store import BackupRestoreService
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore, _AutoCloseConn
from app.main import create_app
from app.posting_transaction import transaction, FINANCIAL_FIELDS, financial_operation, PostingConflict
from app.routes_gl import ManualJournalPosting


class FinancialPhase2(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = DemoDataStore()
        self.app = create_app(AppSettings(mode='demo'), self.store, SecurityStateStore(Path(self.tmp.name)/'state.json'))
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.assertEqual(self.client.post('/api/auth/login', json={'username':'admin','password':'Admin@2026'}).status_code, 200)
        self.gl = self.app.state.gl_svc
        self.approvals = self.app.state.approvals_svc
        acc = {a['account_code']: a for a in self.gl.acct.list_accounts()}
        self.payload = {'journal_date':'2026-01-10', 'description':'Synthetic financial test', 'request_id':str(uuid4()),
                        'lines':[{'account_id':acc['1105']['account_id'],'debit_foreign':1234.5678},
                                 {'account_id':acc['3101']['account_id'],'credit_foreign':1234.5678}]}
    def snapshot(self):
        return copy.deepcopy({k:v for k,v in vars(self.store).items() if k in FINANCIAL_FIELDS})
    def enable_approval(self):
        c = self.client
        r = c.get('/api/policies/effective').json()
        response = c.put('/api/policies', json={'expected_revision':r['revision'], 'values':{'mod_maker_checker':True,'maker_checker_threshold':'1000.0000'}})
        self.assertEqual(response.status_code,200,response.text)
    def test_manual_20_replays_one_journal_and_approval(self):
        self.enable_approval()
        svc = ManualJournalPosting(self.gl,self.approvals)
        before = self.snapshot()
        with ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(lambda _: svc.post_manual_journal(self.payload,1),range(20)))
        self.assertTrue(all(x == results[0] for x in results))
        self.assertEqual(results[0]['journal']['status'],'DRAFT')
        self.assertEqual(len(self.store.journal_headers)-len(before['journal_headers']),1)
        self.assertEqual(len(self.store.approval_requests)-len(before['approval_requests']),1)
        self.assertEqual(len(self.store.journal_lines)-len(before['journal_lines']),2)
        replay = self.client.post('/api/gl/journals',json=dict(self.payload,description='different'))
        self.assertEqual(replay.status_code,409,replay.text)
    def test_approval_failure_rolls_back_journal_and_replay_key(self):
        self.enable_approval()
        before = self.snapshot()
        original = self.approvals.submit_request
        def fail(*args,**kwargs):
            original(*args,**kwargs)
            raise RuntimeError('injected approval failure')
        with patch.object(self.approvals,'submit_request',side_effect=fail):
            self.assertEqual(self.client.post('/api/gl/journals',json=self.payload).status_code,500)
        self.assertEqual(self.snapshot(),before)
        response = self.client.post('/api/gl/journals',json=self.payload)
        self.assertEqual(response.status_code,200,response.text)
        self.assertTrue(response.json()['pending_approval'])
    def test_public_journal_source_restricted(self):
        before = self.snapshot()
        r = self.client.post('/api/gl/journals',json=dict(self.payload,source_module='FX_REVAL'))
        self.assertEqual(r.status_code,400)
        self.assertEqual(self.snapshot(),before)
    def test_nested_failure_cannot_be_swallowed(self):
        before=self.snapshot()
        with self.assertRaises(ValueError):
            with transaction(self.store):
                try:
                    with transaction(self.store):
                        self.store.journal_headers.append({'journal_id':9999})
                        raise RuntimeError('synthetic')
                except RuntimeError:
                    pass
        self.assertEqual(self.snapshot(),before)
    def test_named_payload_and_target_scope(self):
        class Stub:
            store=self.store
            @financial_operation
            def update_transaction(self, trans_id, payload, actor_id):
                return {'id':trans_id}
        svc=Stub()
        self.assertEqual(svc.update_transaction(1,{'request_id':self.payload['request_id']},1),{'id':1})
        with self.assertRaises(PostingConflict):
            svc.update_transaction(2,{'request_id':self.payload['request_id']},1)
    def test_backup_summary_non_restorable(self):
        response=self.client.get('/api/backup/download-snapshot')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['kind'],'statistical_summary')
        self.assertFalse(response.json()['restorable'])
    def test_restore_rejects_unapproved_media_before_connection(self):
        store=Mock()
        svc=BackupRestoreService(AppSettings(mode='sqlserver'),store)
        svc.backup_dir=Path(self.tmp.name)/'approved'
        svc.backup_dir.mkdir()
        path=Path(self.tmp.name)/'outside.bak'
        path.touch()
        with self.assertRaises(ValueError):
            svc.restore_backup(str(path),'RESTORE',1)
        store._connect_maintenance.assert_not_called()
    def test_restore_rejects_foreign_header_before_single_user(self):
        store=Mock(); conn=store._connect_maintenance.return_value; cur=conn.cursor.return_value
        svc=BackupRestoreService(AppSettings(mode='sqlserver'),store)
        svc.backup_dir=Path(self.tmp.name)
        (svc.backup_dir/'test.bak').touch()
        cur.fetchone.return_value = ("12.0.6024.0",)
        cur.description=[(n,) for n in ('DatabaseName','BackupType','Position','HasBackupChecksums','IsDamaged','SoftwareVersionMajor')]
        cur.fetchall.return_value=[('ForeignLab',1,1,True,False,12)]
        with self.assertRaises(ValueError):
            svc.restore_backup('test.bak','RESTORE',1)
        self.assertFalse(any('SINGLE_USER' in str(x) for x in cur.execute.call_args_list))
        conn.close.assert_called_once()
    def test_odbc_proxy_forwards_autocommit(self):
        raw=Mock(); wrapper=_AutoCloseConn(raw)
        wrapper.autocommit=True
        self.assertTrue(raw.autocommit)
    def test_exact_decimal_input_and_loss_rejection(self):
        from app.amounts import legacy_exact_number
        from decimal import Decimal
        self.assertEqual(Decimal(str(legacy_exact_number('1234.5678'))),Decimal('1234.5678'))
        with self.assertRaises(ValueError):
            legacy_exact_number('99999999999999.9999')
        p=copy.deepcopy(self.payload)
        p['lines'][0]['debit_foreign']='1234.56785'
        p['lines'][1]['credit_foreign']='1234.56785'
        r=self.client.post('/api/gl/journals',json=p)
        self.assertEqual(r.status_code,200,r.text)
        j=r.json()['journal']
        self.assertEqual(Decimal(str(j['total_debit_base'])),Decimal('1234.5679'))
        self.assertEqual(j['total_debit_base'],j['total_credit_base'])
        p['request_id']=str(uuid4())
        p['lines'][0]['debit_foreign']='99999999999999.9999'
        p['lines'][1]['credit_foreign']='99999999999999.9999'
        before=self.snapshot()
        self.assertEqual(self.client.post('/api/gl/journals',json=p).status_code,400)
        self.assertEqual(self.snapshot(),before)
    def test_closed_period_blocks_pending_approval(self):
        self.enable_approval()
        r=self.client.post('/api/gl/journals',json=self.payload)
        self.assertEqual(r.status_code,200,r.text)
        req=r.json()['approval_request']['request_id']
        jid=r.json()['journal']['journal_id']
        period=self.gl.get_journal_detail(jid)['period_id']
        self.gl.acct.set_period_status(period,'HARD_CLOSE',1,'Synthetic period close')
        before=self.snapshot()
        with self.assertRaises(ValueError):
            self.approvals.approve_request(req,2)
        self.assertEqual(self.snapshot(),before)
