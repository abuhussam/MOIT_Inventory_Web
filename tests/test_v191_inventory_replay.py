"""V191-02: actual Demo HTTP replay and committed-status contract."""
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app

class InventoryReplayTests(unittest.TestCase):
    def test_twenty_replays_one_movement(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = DemoDataStore()
            app = create_app(settings=AppSettings(mode="demo"), store=store,
                             security_state=SecurityStateStore(Path(tmp) / "state.json"))
            with TestClient(app) as client:
                self.assertEqual(client.post("/api/auth/login", json={"username":"admin","password":"Admin@2026"}).status_code,200)
                headers = {"X-CSRF-Token":client.cookies.get("csrf_token","")}
                balance_url = "/api/ops/stock-balance?store_id=2&item_id=1"
                balance = client.get(balance_url).json()["balance"]
                before = len(store.transactions)
                key = str(uuid4())
                payload = {"request_id":key,"trans_type":"IN","to_store_id":2,
                           "lines":[{"item_id":1,"unit_id":1,"quantity":1}]}
                status_url = f"/api/ops/transaction-requests/{key}?operation=create"
                self.assertEqual(client.get(status_url).json()["status"],"NOT_FOUND")
                def post(_):
                    return client.post("/api/ops/transactions",json=payload,headers=headers)
                with ThreadPoolExecutor(max_workers=20) as pool:
                    replies = list(pool.map(post, range(20)))
                self.assertTrue(all(r.status_code == 200 for r in replies), [r.text for r in replies if r.status_code != 200])
                ids = {r.json()["item"]["trans_id"] for r in replies}
                self.assertEqual(len(ids),1)
                self.assertEqual(len(store.transactions),before+1)
                self.assertEqual(client.get(balance_url).json()["balance"],balance+1)
                self.assertEqual(client.get(status_url).json(),{"status":"COMMITTED","trans_id":next(iter(ids))})
                conflict = client.post("/api/ops/transactions",json={**payload,"notes":"different"},headers=headers)
                self.assertEqual(conflict.status_code,409,conflict.text)
                self.assertEqual(len(store.transactions),before+1)
                new = client.post("/api/ops/transactions",json={**payload,"request_id":str(uuid4())},headers=headers)
                self.assertEqual(new.status_code,200,new.text)
                self.assertEqual(client.get(balance_url).json()["balance"],balance+2)
