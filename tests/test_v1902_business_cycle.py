"""Rehearsal of the business contract; the SQL CI job is independently mandatory."""
import tempfile
import unittest
from pathlib import Path
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app
from fastapi.testclient import TestClient
from acceptance.sql_business_lab import BusinessCycle, Evidence


class BusinessCycleContract(unittest.TestCase):
    def test_integrated_demo_rehearsal(self):
        with tempfile.TemporaryDirectory() as td:
            app=create_app(AppSettings(mode='demo'),DemoDataStore(),SecurityStateStore(Path(td)/'state.json'))
            ev=Evidence(Path(td)/'rehearsal.json','demo-rehearsal')
            with TestClient(app) as client:
                BusinessCycle(app,client,ev).run('Admin@2026')
            self.assertTrue(ev.data['checks'])
            self.assertTrue(all(r['status']=='PASS' for r in ev.data['checks']))
