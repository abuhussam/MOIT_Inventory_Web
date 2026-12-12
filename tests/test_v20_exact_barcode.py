import unittest
from types import SimpleNamespace
from app.ops_store import OperationsService


class ExactBarcodeTests(unittest.TestCase):
    def test_leading_zero_and_ambiguous_codes(self):
        svc = OperationsService.__new__(OperationsService)
        svc.is_demo = True
        svc.store = SimpleNamespace(
            items=[dict(item_id=1,item_code="000123",item_name="A",unit_id=1,is_active=True),
                   dict(item_id=2,item_code="123",item_name="B",unit_id=1,is_active=True)],
            units=[dict(unit_id=1,unit_name="Unit")],item_units=[])
        self.assertEqual(svc.get_item_by_code("000123")["item_id"],1)
        self.assertEqual(svc.get_item_by_code("123")["item_id"],2)
        svc.store.items.append(dict(item_id=3,item_code=" 000123 ",item_name="C",unit_id=1,is_active=True))
        with self.assertRaises(ValueError):
            svc.get_item_by_code("000123")
