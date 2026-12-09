import unittest
from decimal import Decimal
from app.amounts import cumulative_return_cost


class ExactReturnCostTests(unittest.TestCase):
    def test_cumulative_allocation_preserves_cost(self):
        total=Decimal(0)
        amounts=[]
        for i in range(3):
            value=cumulative_return_cost('3.3334',3,i,1,total)
            amounts.append(value)
            total+=value
        self.assertEqual(amounts,[Decimal('1.1111'),Decimal('1.1112'),Decimal('1.1111')])
        self.assertEqual(total,Decimal('3.3334'))

    def test_one_full_return_preserves_original_residual(self):
        self.assertEqual(cumulative_return_cost('3.3334',3,0,3,0),Decimal('3.3334'))

    def test_legacy_ahead_of_target_does_not_post_negative(self):
        self.assertEqual(cumulative_return_cost('0.0001',3,1,1,'0.0001'),Decimal('0.0000'))

    def test_invalid_history_blocks(self):
        for args in [('1',3,1,1,'1.0001'),('1',3,2,2,0),('1',3,0,0,0)]:
            with self.subTest(args=args),self.assertRaises(ValueError):
                cumulative_return_cost(*args)
