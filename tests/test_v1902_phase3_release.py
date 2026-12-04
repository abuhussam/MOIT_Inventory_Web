import re
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app import __version__
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app


class ReleaseContracts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = AppSettings(mode='demo')
        self.client = TestClient(create_app(cfg, DemoDataStore(), SecurityStateStore(Path(tmp.name)/'state.json')))
        self.addCleanup(self.client.close)
        self.cookie = cfg.cookie_name

    def login(self):
        r = self.client.post('/api/auth/login', json={'username':'admin','password':'Admin@2026'})
        self.assertEqual(r.status_code, 200)

    def test_version_fingerprint_all_assets(self):
        h = self.client.get('/api/health').json()
        self.assertEqual(h['version'], __version__)
        self.assertEqual(h['release_checkpoint'], 'v'+__version__)
        version = h['asset_version']
        self.assertRegex(__version__, r'^\d+\.\d+(?:\.\d+)?-rc\d+
        self.login()
        for page in ('/', '/login'):
            r = self.client.get(page)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers['cache-control'], 'no-store')
            self.assertNotIn('__ASSET_VERSION__', r.text)
            urls = re.findall(r'(?:src|href)="(/static/[^\"]+)"', r.text)
            self.assertTrue(urls)
            for url in urls:
                self.assertTrue(url.endswith('?v='+version), url)
                self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertEqual(self.client.get('/manifest.json').json()['version'], __version__)
        self.assertIn('inv-sys-'+version, self.client.get('/sw.js').text)

    def test_logout_shell_and_sensitive_cache(self):
        self.login()
        token = self.client.cookies.get(self.cookie)
        for path in ('/api/auth/me','/api/health','/sw.js','/manifest.json'):
            self.assertEqual(self.client.get(path).headers['cache-control'], 'no-store')
        self.assertEqual(self.client.post('/api/auth/logout').status_code, 200)
        self.client.cookies.set(self.cookie, token)
        r = self.client.get('/', follow_redirects=False)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers['location'], '/login')
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_unauthenticated_shell(self):
        self.assertEqual(self.client.get('/', follow_redirects=False).status_code, 302)
)
        self.assertRegex(version, r'^'+re.escape(__version__)+r'-[a-f0-9]{16}
        self.login()
        for page in ('/', '/login'):
            r = self.client.get(page)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers['cache-control'], 'no-store')
            self.assertNotIn('__ASSET_VERSION__', r.text)
            urls = re.findall(r'(?:src|href)="(/static/[^\"]+)"', r.text)
            self.assertTrue(urls)
            for url in urls:
                self.assertTrue(url.endswith('?v='+version), url)
                self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertEqual(self.client.get('/manifest.json').json()['version'], __version__)
        self.assertIn('inv-sys-'+version, self.client.get('/sw.js').text)

    def test_logout_shell_and_sensitive_cache(self):
        self.login()
        token = self.client.cookies.get(self.cookie)
        for path in ('/api/auth/me','/api/health','/sw.js','/manifest.json'):
            self.assertEqual(self.client.get(path).headers['cache-control'], 'no-store')
        self.assertEqual(self.client.post('/api/auth/logout').status_code, 200)
        self.client.cookies.set(self.cookie, token)
        r = self.client.get('/', follow_redirects=False)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers['location'], '/login')
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_unauthenticated_shell(self):
        self.assertEqual(self.client.get('/', follow_redirects=False).status_code, 302)
)
        self.login()
        for page in ('/', '/login'):
            r = self.client.get(page)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers['cache-control'], 'no-store')
            self.assertNotIn('__ASSET_VERSION__', r.text)
            urls = re.findall(r'(?:src|href)="(/static/[^\"]+)"', r.text)
            self.assertTrue(urls)
            for url in urls:
                self.assertTrue(url.endswith('?v='+version), url)
                self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertEqual(self.client.get('/manifest.json').json()['version'], __version__)
        self.assertIn('inv-sys-'+version, self.client.get('/sw.js').text)

    def test_logout_shell_and_sensitive_cache(self):
        self.login()
        token = self.client.cookies.get(self.cookie)
        for path in ('/api/auth/me','/api/health','/sw.js','/manifest.json'):
            self.assertEqual(self.client.get(path).headers['cache-control'], 'no-store')
        self.assertEqual(self.client.post('/api/auth/logout').status_code, 200)
        self.client.cookies.set(self.cookie, token)
        r = self.client.get('/', follow_redirects=False)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers['location'], '/login')
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_unauthenticated_shell(self):
        self.assertEqual(self.client.get('/', follow_redirects=False).status_code, 302)
