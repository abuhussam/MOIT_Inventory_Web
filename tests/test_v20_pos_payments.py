import unittest
from decimal import Decimal
from app.pos_payments import prepare_tenders, cash_reconciliation

D=Decimal


class MixedTenderTests(unittest.TestCase):
    def test_cash_bank_credit_and_change_are_exact(self):
        rows=[{"method":"CASH","target_id":1,"amount":"30.0001"},
              {"method":"BANK","target_id":2,"amount":"50.0000"},
              {"method":"CREDIT","target_id":3,"amount":"20.0000"}]
        result=prepare_tenders("100.0001",rows,currency_id=1,exchange_rate="1.234567",
                               credit_allowed=True,cash_received="40.0001")
        self.assertEqual(result["change"],D("10.0000"))
        self.assertEqual(result["paid_foreign"],D("80.0001"))
        self.assertEqual(result["credit_due"],D("20.0000"))
        self.assertEqual(sum(r["amount_base"] for r in result["allocations"]),D("123.4568"))
        self.assertEqual(result["bank_authorization"],"NOT_VERIFIED")
        self.assertEqual(result,prepare_tenders("100.0001",list(reversed(rows)),currency_id=1,
                            exchange_rate="1.234567",credit_allowed=True,cash_received="40.0001"))

    def test_invalid_amounts_and_credit_are_not_coerced(self):
        for bad in ("0.00001","NaN","-1",1.25,True):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    prepare_tenders("1.0000",[{"method":"CASH","target_id":1,"amount":bad}],
                                    currency_id=1,exchange_rate="1")
        for rows in ([{"method":"CREDIT","target_id":1,"amount":"1"}],
                     [{"method":"CASH","target_id":1,"amount":"0.5"},{"method":"CASH","target_id":1,"amount":"0.5"}],
                     [{"method":"BANK","target_id":1,"amount":"1","currency_id":2}],
                     [{"method":"BANK","target_id":1,"amount":"0.9999"}]):
            with self.assertRaises(ValueError):
                prepare_tenders("1",rows,currency_id=1,exchange_rate="1")

    def test_no_bank_only_cash_tender_and_short_cash(self):
        for method,received in (("BANK","1"),("CASH","0.99")):
            with self.assertRaises(ValueError):
                prepare_tenders("1",[{"method":method,"target_id":1,"amount":"1"}],
                                currency_id=1,exchange_rate="1",cash_received=received)

    def test_ledger_delta_and_cash_shortage(self):
        out=cash_reconciliation("100.0000","500.0000","680.1234","279.1234")
        self.assertEqual(out["expected"],D("280.1234"))
        self.assertEqual(out["difference"],D("-1.0000"))
        self.assertEqual(cash_reconciliation("0","100","100","0")["difference"],D(0))
