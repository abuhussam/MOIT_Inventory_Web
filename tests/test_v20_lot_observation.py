"""Pure FEFO preview invariants; live SQL coverage is in the business lab."""
import unittest
from datetime import date, timedelta
from decimal import Decimal
from app.inventory_lot_observation import normalized_lines, preview_rows

class LotObservationTests(unittest.TestCase):
    def test_expiry_and_deterministic_tie_break(self):
        today=date(2026,12,10)
        entries=[("B",today+timedelta(days=1),Decimal("2.001")),
                 ("A",today+timedelta(days=1),Decimal("1.001")),
                 ("LATE",today+timedelta(days=31),Decimal("5")),
                 ("DUE",today,Decimal("7")),("OLD",today-timedelta(days=1),Decimal("8")),
                 ("NO-DATE",None,Decimal("2")),(None,None,Decimal("9"))]
        rows,available,plan=preview_rows(entries,today,30,Decimal("3.001"))
        self.assertEqual(available,Decimal("8.002"))
        self.assertEqual([(x["batch_code"],Decimal(x["quantity"])) for x in plan],
                         [("A",Decimal("1.001")),("B",Decimal("2.000"))])
        self.assertEqual([x["expiry_status"] for x in rows],
                         ["NEAR_EXPIRY","NEAR_EXPIRY","VALID","EXPIRED_OR_DUE_TODAY",
                          "EXPIRED_OR_DUE_TODAY","UNKNOWN","UNKNOWN"])
        self.assertEqual(preview_rows(entries,today,30,Decimal("8.003"))[2],[])
    def test_validation(self):
        row=dict(batch_code="abc",expiry_date=None,quantity="1.001")
        for invalid in ([row,{**row,"batch_code":" ABC "}],
                        [{**row,"quantity":"1.0001"}],
                        [{**row,"quantity":"0"}],
                        [{**row,"batch_code":None,"expiry_date":date(2026,12,10)}]):
            with self.assertRaises(ValueError): normalized_lines(invalid)
        self.assertEqual(normalized_lines([dict(batch_code=None,expiry_date=None,quantity="2")]),
                         [(None,None,Decimal("2"))])
