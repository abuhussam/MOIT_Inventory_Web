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
