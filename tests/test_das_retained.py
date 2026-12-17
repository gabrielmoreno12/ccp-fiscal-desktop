import unittest
from decimal import Decimal
from das_tax import calculate

class RetainedTests(unittest.TestCase):
    def test_first_band(self):
        regular=calculate(10000,100000,2026)
        retained=calculate(10000,100000,2026,iss_retained=True)
        self.assertEqual(retained['total'],Decimal('399.00'))
        self.assertEqual(retained['amounts']['ISS'],0)
        for tax in ('IRPJ','CSLL','COFINS','PIS','CPP'):
            self.assertEqual(regular['amounts'][tax],retained['amounts'][tax])
    def test_mixed(self):
        self.assertEqual(calculate(5000,100000,2026)['total']+calculate(5000,100000,2026,iss_retained=True)['total'],Decimal('499.50'))
