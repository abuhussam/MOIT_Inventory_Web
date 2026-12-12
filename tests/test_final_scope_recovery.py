import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from fastapi.testclient import TestClient
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class ScopeRecoveryTests(unittest.TestCase):
    def test_recovery_requires_write_grant_and_current_record(self):
        for enabled in (False, True):
            with self.subTest(enabled=enabled), tempfile.TemporaryDirectory() as directory:
                store=DemoDataStore()
                store.permissions[2]['Transactions']={'can_view':True,'can_add':True,'can_edit':True}
                cfg=AppSettings(mode='demo',record_scope_pilot={'2':{'username':'store_clerk','branch_ids':[1],'store_ids':[2,3],'allow_transfer_create':enabled}})
                app=create_app(cfg,store,SecurityStateStore(Path(directory)/'state.json'))
                path='/api/ops/transaction-requests/'+str(uuid4())
                with TestClient(app) as client, patch('app.routes_ops.committed_request',return_value={'trans_id':90001}) as cached, patch.object(app.state.ops_svc,'get_transaction_detail',return_value={'trans_type':'TRANSFER','from_store_id':2,'to_store_id':3}) as detail:
                    self.assertEqual(client.post('/api/auth/login',json={'username':'store_clerk','password':'Clerk@2026'}).status_code,200)
                    for params in ({'operation':'update'}, [('operation','create'),('operation','update')]):
                        self.assertEqual(client.get(path,params=params).status_code,403)
                    cached.assert_not_called()
                    if not enabled:
                        self.assertEqual(client.get(path).status_code,403)
                        cached.assert_not_called()
                        continue
                    self.assertEqual(client.get(path).json(),{'status':'COMMITTED','trans_id':90001})
                    detail.assert_called_once_with(90001,allowed_stores=(2,3),include_link_ids=True)
                    detail.return_value={"trans_type":"TRANSFER","from_store_id":2,"to_store_id":3,"vehicle_id":1}
                    self.assertEqual(client.get(path).status_code,403)
                    detail.return_value={'trans_type':'OUT','from_store_id':2,'to_store_id':None}
                    denied=client.get(path)
                    self.assertEqual(denied.status_code,403)
                    self.assertNotIn('90001',denied.text)
                    detail.side_effect=KeyError('Not found')
                    self.assertEqual(client.get(path).status_code,404)
                    cached.return_value=None
                    self.assertEqual(client.get(path).json(),{'status':'NOT_FOUND'})
