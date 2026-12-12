"""G4 explicit opt-in transfer and two-dimensional invoice policy."""
import unittest
from fastapi import HTTPException
from app.record_scope import compile_grants,invoice_allowed,invoice_predicate,require_transfer_payload


class TestExtendedRecordScope(unittest.TestCase):
    def test_invoice_scope_intersection_and_parameters(self):
        for branch,store,ok in ((1,2,True),(1,3,False),(4,2,False),(4,3,False),(None,2,False)):
            self.assertEqual(invoice_allowed((1,),(2,),branch,store),ok)
        self.assertEqual(invoice_predicate(None,None),("",()))
        self.assertEqual(invoice_predicate((),(2,)),(" AND 1=0",()))
        self.assertEqual(invoice_predicate((1,4),(2,3)),(" AND BranchId IN (?,?) AND StoreId IN (?,?)",(1,4,2,3)))

    def test_transfer_write_is_separate_boolean_opt_in(self):
        raw={"username":"tester","branch_ids":[1],"store_ids":[2,3]}
        self.assertFalse(compile_grants({"7":raw})[7].allow_transfer_create)
        self.assertTrue(compile_grants({"7":dict(raw,allow_transfer_create=True)})[7].allow_transfer_create)
        for v in ("true",1,None,[]):
            with self.assertRaises(ValueError):
                compile_grants({"7":dict(raw,allow_transfer_create=v)})

    def test_transfer_payload_both_endpoints_and_only_stock(self):
        good={"trans_type":"TRANSFER","from_store_id":2,"to_store_id":3}
        require_transfer_payload((2,3),good)
        for bad in (dict(good,to_store_id=4),dict(good,from_store_id=4),dict(good,to_store_id=None),dict(good,trans_type="IN"),dict(good,is_oil_change=True),dict(good,vehicle_id=1)):
            with self.assertRaises(HTTPException) as e:
                require_transfer_payload((2,3),bad)
            self.assertEqual(e.exception.status_code,403)
