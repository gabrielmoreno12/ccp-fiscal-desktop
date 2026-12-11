import unittest
from decimal import Decimal
from defusedxml.ElementTree import fromstring
from sat import sales_amount

class SalesTests(unittest.TestCase):
    def test_mixed(self):
        xml='<infNFe><ide><finNFe>1</finNFe><tpNF>1</tpNF></ide><det><prod><CFOP>6108</CFOP><vProd>100</vProd><vDesc>10</vDesc></prod></det><det><prod><CFOP>5915</CFOP><vProd>500</vProd></prod></det></infNFe>'
        self.assertEqual(sales_amount(fromstring(xml)),Decimal('90'))
        self.assertEqual(sales_amount(fromstring(xml.replace('<finNFe>1','<finNFe>4'))),Decimal(0))
