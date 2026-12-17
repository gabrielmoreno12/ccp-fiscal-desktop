import unittest
from decimal import Decimal
from das_tax import calculate

class DasTaxTests(unittest.TestCase):
    def test_rounding(self):
        self.assertEqual(calculate("57250","37250",2026)["total"],Decimal("3435.01"))
    def test_bands(self):
        for i,r in enumerate((180000,360000,720000,1800000,3600000,4800000),1):
            self.assertEqual(calculate(1000,r,2026,iss_outside=i==6)["band"],i)
    def test_zero(self):
        self.assertEqual(calculate(0,0,2026)["total"],0)
    def test_unsupported(self):
        for args in [(100,4000000,2026),(100,1000,2027),(100,4800001,2026)]:
            with self.assertRaises(ValueError):
                calculate(*args)
