"""Actual HTTP parsing and concurrent search refresh contracts."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from decimal import Decimal

from fastapi import FastAPI, APIRouter
from fastapi.testclient import TestClient
from app.decimal_route import DecimalJSONRoute
from app.routes_sales import SalesLinePayload
from app.routes_gl import JournalLinePayload
from app.search_engine import InvertedPrefixIndex, TurboSearchService


class ExactHTTPTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        router = APIRouter(route_class=DecimalJSONRoute)

        @router.post('/line')
        def line(payload: SalesLinePayload):
            return payload.model_dump()

        @router.post('/journal')
        def journal(payload: JournalLinePayload):
            return {'amount': str(payload.debit_foreign)}

        app.include_router(router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_numeric_lexeme_not_rounded_before_validation(self):
        payload = '{"item_id":1,"unit_id":1,"quantity":0.12500000000000000001,"unit_price_foreign":2}'
        r = self.client.post('/line', content=payload, headers={'content-type':'application/json'})
        self.assertEqual(r.status_code,422)

    def test_ordinary_numeric_payload_unchanged(self):
        r = self.client.post('/line',json={'item_id':1,'unit_id':1,'quantity':0.125,'unit_price_foreign':137.25})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['unit_price_foreign'],137.25)

    def test_decimal_model_receives_original_lexeme(self):
        r=self.client.post('/journal',content='{"account_id":1,"debit_foreign":99999999999999.9999}',headers={'content-type':'application/json'})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['amount'],'99999999999999.9999')

    def test_malformed_json_still_422(self):
        self.assertEqual(self.client.post('/line',content='{',headers={'content-type':'application/json'}).status_code,422)


class SearchRefreshTests(unittest.TestCase):
    def test_snapshot_isolation(self):
        idx=InvertedPrefixIndex()
        src=[{'id':1,'text':'original'}]
        idx.rebuild(src,lambda r:r['text'])
        src[0]['text']='changed'
        result=idx.search('original')
        result[0]['text']='tampered'
        self.assertEqual(idx.search('original')[0]['text'],'original')

    def test_concurrent_miss_loads_once(self):
        idx=InvertedPrefixIndex()
        ready=Barrier(8)
        loads=[]
        def load():
            loads.append(1)
            return [{'id':1,'text':'one'}]
        def work(_):
            ready.wait(timeout=5)
            idx.ensure(load,lambda r:r['text'])
            return idx.search('one')
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(work,range(8)))
        self.assertEqual(len(loads),1)
        self.assertTrue(all(x==[{'id':1,'text':'one'}] for x in results))

    def test_invalidation_during_refresh_not_lost(self):
        idx=InvertedPrefixIndex()
        started,release=Event(),Event()
        def load():
            started.set()
            if not release.wait(5):
                raise RuntimeError('fixture timeout')
            return [{'id':1,'text':'old'}]
        with ThreadPoolExecutor(max_workers=2) as pool:
            refresh=pool.submit(idx.ensure,load,lambda r:r['text'])
            self.assertTrue(started.wait(5))
            invalidate=pool.submit(idx.invalidate)
            release.set()
            refresh.result(timeout=5)
            invalidate.result(timeout=5)
        self.assertTrue(idx.is_stale())
        idx.ensure(lambda:[{'id':2,'text':'new'}],lambda r:r['text'])
        self.assertEqual(idx.search('new')[0]['id'],2)

    def test_archive_shared_cache_forbidden(self):
        svc=TurboSearchService(None,None,None)
        with self.assertRaises(ValueError):
            svc._ensure_index('archive',can_view_secret=True)
