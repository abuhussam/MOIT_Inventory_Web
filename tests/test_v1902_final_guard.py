import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.login_guard import LoginGuard
from app.main import create_app


class FinalGuardTests(unittest.TestCase):
    def test_header_spoof_does_not_bypass_account_limit(self):
        with tempfile.TemporaryDirectory() as td:
            app = create_app(AppSettings(mode='demo'), DemoDataStore(), SecurityStateStore(Path(td)/'state.json'))
            with TestClient(app) as c:
                for i in range(5):
                    self.assertEqual(c.post('/api/auth/login', json={'username':'admin','password':'wrong'}, headers={'X-Forwarded-For':f'192.0.2.{i}'}).status_code,401)
                self.assertEqual(c.post('/api/auth/login',json={'username':'admin','password':'wrong'},headers={'X-Forwarded-For':'192.0.2.6'}).status_code,429)

    def test_independent_instances_concurrent_and_restart(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'guard.sqlite3'
            guards=[LoginGuard(path) for _ in range(20)]
            with ThreadPoolExecutor(max_workers=20) as pool:
                results=list(pool.map(lambda n:guards[n].begin('USER',str(n)),range(20)))
            self.assertEqual(sum(x is not None for x in results),5)
            self.assertIsNone(LoginGuard(path).begin('user','new-ip'))
            good=next(x for x in results if x)
            guards[0].succeed(good)
            self.assertIsNotNone(LoginGuard(path).begin('user','new-ip'))

    def test_ip_limit_expiry_and_capacity(self):
        guard=LoginGuard(window=10,account_limit=5,ip_limit=2,capacity=3)
        with patch('app.login_guard.time.time',return_value=100):
            self.assertTrue(guard.begin('a','ip'))
            self.assertTrue(guard.begin('b','ip'))
            self.assertIsNone(guard.begin('c','ip'))
            self.assertTrue(guard.begin('c','other'))
            self.assertIsNone(guard.begin('d','third'))
        with patch('app.login_guard.time.time',return_value=111):
            self.assertTrue(guard.begin('d','ip'))

    def test_audit_requires_explicit_permission_and_export(self):
        with tempfile.TemporaryDirectory() as td:
            store=DemoDataStore()
            app=create_app(AppSettings(mode='demo'),store,SecurityStateStore(Path(td)/'state.json'))
            with TestClient(app) as c:
                self.assertEqual(c.post('/api/auth/login',json={'username':'store_clerk','password':'Clerk@2026'}).status_code,200)
                self.assertEqual(c.get('/api/audit/logs').status_code,403)
                self.assertEqual(c.get('/api/dashboard/stats').json()['recent_audit'],[])
                store.permissions[2]['AuditLog']={'can_view':True,'can_print':False}
                self.assertEqual(c.get('/api/audit/logs').status_code,200)
                self.assertEqual(c.get('/api/audit/export/excel').status_code,403)
                store.permissions[2]['AuditLog']['can_print']=True
                self.assertEqual(c.get('/api/audit/export/excel').status_code,200)
                store.permissions[2]['AuditLog']['can_view']=False
                self.assertEqual(c.get('/api/audit/logs').status_code,403)

    def test_modern_hash_legacy_compatibility_and_disabled_marker(self):
        from app.security import create_user_password_hash,verify_user_password,UNPROVISIONED,validate_password_policy
        h,s=create_user_password_hash('synthetic example')
        self.assertTrue(h.startswith('pbkdf2-sha256$600000$'))
        self.assertEqual(verify_user_password('synthetic example',h,s),(True,False))
        self.assertEqual(verify_user_password('other',h,s),(False,False))
        old,salt=create_user_password_hash('synthetic example',modern=False)
        self.assertEqual(verify_user_password('synthetic example',old,salt),(True,True))
        self.assertEqual(verify_user_password(UNPROVISIONED,UNPROVISIONED,None),(False,False))
        with self.assertRaises(ValueError):
            validate_password_policy('short',minimum=12)

    def test_provision_only_disabled_marker_and_audit_rollback(self):
        from unittest.mock import Mock
        from app.provision_admin import provision
        cfg=AppSettings(mode='sqlserver')
        connect=Mock()
        conn=connect.return_value
        cur=conn.cursor.return_value
        cur.fetchone.return_value=None
        with self.assertRaises(RuntimeError):
            provision(cfg,'synthetic long password',connect=connect)
        conn.commit.assert_not_called()
        conn.rollback.assert_called_once()
        cur.fetchone.return_value=(1,)
        cur.execute.side_effect=[None,RuntimeError('audit failure')]
        with self.assertRaises(RuntimeError):
            provision(cfg,'synthetic long password',connect=connect)
        conn.commit.assert_not_called()
        self.assertEqual(conn.rollback.call_count,2)
        cur.execute.side_effect=None
        provision(cfg,'synthetic long password',connect=connect)
        conn.commit.assert_called_once()
        self.assertIn('IsActive=0',cur.execute.call_args_list[-2].args[0])

    def test_body_limit_declared_and_chunked_before_parser(self):
        from fastapi import FastAPI, Request
        from app.body_limit import AttachmentBodyLimit
        inner=FastAPI()
        calls=[]
        @inner.post('/api/archive/documents')
        async def upload(request: Request):
            calls.append(await request.body())
            return {'ok':True}
        c=TestClient(AttachmentBodyLimit(inner,archive_limit=12))
        self.assertEqual(c.post('/api/archive/documents',content=b'X'*13).status_code,413)
        self.assertEqual(c.post('/api/archive/documents',content=iter([b'X'*7,b'Y'*7])).status_code,413)
        self.assertEqual(calls,[])
        self.assertEqual(c.post('/api/archive/documents',content=iter([b'a',b'b'])).status_code,200)
        self.assertEqual(calls,[b'ab'])

    def test_null_origin_denied(self):
        with tempfile.TemporaryDirectory() as td:
            app=create_app(AppSettings(mode='demo'),DemoDataStore(),SecurityStateStore(Path(td)/'state.json'))
            with TestClient(app) as c:
                r=c.post('/api/auth/login',json={'username':'admin','password':'Admin@2026'},headers={'Origin':'null'})
                self.assertEqual(r.status_code,403)
