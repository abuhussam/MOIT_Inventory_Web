import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app

class SecurityCheckpoint(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'security.json'
        self.state = SecurityStateStore(self.path)
        self.store = DemoDataStore()
        self.app = create_app(AppSettings(mode='demo'), self.store, self.state)
        self.client = TestClient(self.app)
    def login(self, client):
        self.assertEqual(client.post('/api/auth/login', json={'username':'admin','password':'Admin@2026'}).status_code, 200)
    def test_empty_permissions_search(self):
        svc = self.app.state.turbo_search
        self.assertEqual(svc.instant_search('زيت', permissions={})['items'], [])
        self.assertEqual(svc.instant_search('زيت', permissions=None)['items'], [])
    def test_logout_current_session_only(self):
        other = TestClient(self.app)
        self.login(self.client); self.login(other)
        token = self.client.cookies.get('moit_inv_session')
        self.assertEqual(self.client.post('/api/auth/logout').status_code, 200)
        replay = TestClient(self.app)
        self.assertEqual(replay.get('/api/auth/me', headers={'Authorization': 'Bearer '+token}).status_code,401)
        self.assertEqual(other.get('/api/auth/me').status_code,200)
        app2 = create_app(AppSettings(mode='demo'), self.store, SecurityStateStore(self.path))
        self.assertEqual(TestClient(app2).get('/api/auth/me',headers={'Authorization':'Bearer '+token}).status_code,401)
    def test_public_health_minimal(self):
        r = self.client.get('/api/health')
        self.assertEqual(r.status_code,200)
        self.assertEqual(set(r.json()['database']), {'ok','mode','state_ar'})
    def test_demo_login_hint(self):
        html=self.client.get('/login').text
        self.assertIn('Admin@2026',html)
        self.assertNotIn('>123456<',html)
    def test_folder_policy_end_to_end(self):
        self.login(self.client)
        for screen in ('Archive','ArchiveReports'):
            self.store.permissions[2][screen] = {f'can_{a}': True for a in ('view','add','edit','delete','print')}
        svc = self.app.state.archive_svc
        svc.save_folder_group_permission(1,1,True,True,True,1)
        svc.save_folder_group_permission(1,2,False,False,False,1)
        restricted = TestClient(self.app)
        self.assertEqual(restricted.post('/api/auth/login',json={'username':'store_clerk','password':'Clerk@2026'}).status_code,200)
        folders=restricted.get('/api/archive/folders').json()['items']
        self.assertFalse({1,2,3} & {x['folder_id'] for x in folders})
        docs=restricted.get('/api/archive/documents?page=1').json()
        self.assertEqual(docs['total_count'],0)
        self.assertEqual(restricted.get('/api/archive/reports').json()['stats']['total_documents'],0)
        self.assertEqual(restricted.get('/api/search/instant?scope=archive&q=ARC').json()['items'],[])
        self.assertIn(restricted.get('/api/archive/files/1').status_code,(403,404))
        self.assertIn(restricted.delete('/api/archive/documents/1').status_code,(403,404))
        self.assertFalse(self.store.archive_documents[0]['is_deleted'])
        self.assertEqual(self.client.get('/api/archive/files/1').status_code,200)
        # Current session must observe group membership changes.
        svc.set_group_member(2,2,False,1)
        svc.set_group_member(1,2,True,1)
        self.assertEqual(restricted.get('/api/archive/files/1').status_code,200)

class G4RequestBoundary(SecurityCheckpoint):
    def test_same_origin_scheme_and_fetch_metadata(self):
        self.login(self.client)
        for headers in (
            {"Origin":"https://testserver"},
            {"Origin":"http://testserver.evil"},
            {"Origin":"null"},
            {"Origin":"http://testserver/path"},
            {"Referer":"http://evil.invalid/page"},
            {"Sec-Fetch-Site":"cross-site"},
            {"Sec-Fetch-Site":"same-site"},
        ):
            r=self.client.post('/api/auth/logout',headers=headers)
            self.assertEqual(r.status_code,403,headers)
            self.assertEqual(r.headers['cache-control'],'no-store')
            self.assertEqual(self.client.get('/api/auth/me').status_code,200)
        self.assertEqual(self.client.post('/api/auth/logout',headers={"Origin":"http://testserver:80","Sec-Fetch-Site":"same-origin"}).status_code,200)

    def test_optional_host_allowlist(self):
        app=create_app(AppSettings(mode='demo',allowed_hosts=('testserver',)),self.store,self.state)
        client=TestClient(app)
        self.assertEqual(client.get('/api/health').status_code,200)
        self.assertEqual(client.get('/api/health',headers={'Host':'unlisted.invalid'}).status_code,400)

    def test_malformed_cookie_unauthorized(self):
        for token in ('é.a.b','a.b.c','a.'+'b'*8192+'.c','a.b.c='):
            r=self.client.get('/api/auth/me',headers={'Authorization':'Bearer '+token} if token.isascii() else {},cookies={'moit_inv_session':token} if token.isascii() else {})
            self.assertEqual(r.status_code,401)
        from app.security import decode_and_verify_token
        self.assertIsNone(decode_and_verify_token('é.a.b','key'))

    def test_signed_invalid_claims_fail_closed(self):
        import hashlib,hmac,json,time
        from app.security import _b64url_encode,decode_and_verify_token
        now=int(time.time())
        good=dict(sub=1,ver=0,iat=now-1,exp=now+60,jti='a'*32)
        def signed(payload,header=None):
            h=_b64url_encode(json.dumps(header or {'alg':'HS256','typ':'JWT'}).encode())
            p=_b64url_encode(json.dumps(payload).encode())
            s=_b64url_encode(hmac.new(b'key',(h+'.'+p).encode(),hashlib.sha256).digest())
            return h+'.'+p+'.'+s
        self.assertEqual(decode_and_verify_token(signed(good),'key'),good)
        for payload in ([],dict(good,exp=now),dict(good,sub=True),dict(good,ver=-1),dict(good,jti=''),dict(good,iat=now+1000),dict(good,exp='invalid')):
            self.assertIsNone(decode_and_verify_token(signed(payload),'key'))
        self.assertIsNone(decode_and_verify_token(signed(good,{'alg':'none','typ':'JWT'}),'key'))

    def test_user_administrator_cannot_escalate_or_reset_superior(self):
        self.login(self.client)
        self.store.permissions[2]["Users"]={"can_view":True,"can_edit":True}
        restricted=TestClient(self.app)
        self.assertEqual(restricted.post('/api/auth/login',json={'username':'store_clerk','password':'Clerk@2026'}).status_code,200)
        old=self.store.get_user_permissions(2)
        r=restricted.put('/api/master/users/2/permissions',json={"permissions":[{"screen_name":"BackupRestore","can_edit":True}]})
        self.assertEqual(r.status_code,403)
        self.assertEqual(self.store.get_user_permissions(2),old)
        r=restricted.put('/api/master/users/1',json={"username":"admin","full_name":"admin","password":"NotAllowed123!","is_active":True})
        self.assertEqual(r.status_code,403)
        self.assertEqual(self.client.get('/api/auth/me').status_code,200)
        self.assertEqual(restricted.put('/api/master/users/1/permissions',json={"permissions":[]}).status_code,403)
        self.assertEqual(self.client.put('/api/master/users/2/permissions',json={"permissions":[{"screen_name":"unknown","can_view":True}]}).status_code,400)
        self.assertEqual(self.client.put('/api/master/users/2/permissions',json={"permissions":[{"screen_name":"Dashboard","can_view":True},{"screen_name":"dashboard","can_view":True}]}).status_code,400)
        self.assertEqual(self.client.put('/api/master/users/2/permissions',json={"permissions":[{"screen_name":"Dashboard","can_view":True}]}).status_code,200)
        self.assertEqual(restricted.get('/api/master/users').status_code,403)
        self.assertTrue(any('Users;' in str(r) and 'edit:1->0' in str(r) for r in self.store.audit_logs))
