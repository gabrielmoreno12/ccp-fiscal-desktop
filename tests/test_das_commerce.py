import unittest
from decimal import Decimal
from das_tax import calculate_commerce

class CommerceTests(unittest.TestCase):
    def test_normal(self):
        r=calculate_commerce(10000,100000,2026)
        self.assertEqual(r['total'],Decimal('400.00'))
        self.assertEqual(r['amounts']['ICMS'],Decimal('136.00'))
    def test_exclusions(self):
        r=calculate_commerce(10000,100000,2026,icms_st=True,monophase=True)
        self.assertEqual(r['total'],Decimal('202.00'))
    def test_sublimit(self):
        with self.assertRaises(ValueError):calculate_commerce(10000,3600001,2026)
