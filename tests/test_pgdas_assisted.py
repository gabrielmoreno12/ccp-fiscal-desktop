import unittest
from decimal import Decimal
from tempfile import TemporaryDirectory
from pathlib import Path
from pgdas_assisted import candidate, parse_money, History

REPORT = """CNPJ: 12345678000199
Competência: 11/2026
Anexo: III
Receita Domínio: 8400.00
DAS Domínio: 504.00
DAS calculado: 504.00
Diferença receita: 0.00
"""
class AssistedTests(unittest.TestCase):
    def test_gate(self):
        self.assertIsNotNone(candidate(REPORT))
        self.assertIsNone(candidate(REPORT.replace('DAS calculado: 504.00','DAS calculado: 504.01')))
        self.assertIsNone(candidate(REPORT.replace('Diferença receita: 0.00','Diferença receita: 1.00')))
    def test_money(self):
        self.assertEqual(parse_money('1.234,56'),Decimal('1234.56'))
        with self.assertRaises(ValueError):parse_money('504.00')
    def test_history(self):
        with TemporaryDirectory() as d:
            h=History(Path(d)/'test.sqlite'); c=candidate(REPORT)
            h.save(c,Decimal('504.00'))
            self.assertEqual(h.get(c)[1],'504.00')
            with self.assertRaises(ValueError):h.save(c,Decimal('505.00'),True)
            h.save(c,Decimal('504.00'),True)
            with self.assertRaises(ValueError):h.save(c,Decimal('504.00'))

    def test_database_released_after_exception(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'test.sqlite'
            h=History(path); c=candidate(REPORT)
            h.save(c,Decimal('504.00'),True)
            with self.assertRaises(ValueError):h.save(c,Decimal('504.00'))
            self.assertEqual(h.get(c)[2],1)
            path.unlink()
            self.assertFalse(path.exists())

    def test_tax_shares(self):
        from pgdas_assisted import tax_shares, shares_match
        report=REPORT+'\n'+ '\n'.join(f'{name}: CCP 84.00 | Domínio 84.00 | Diferença 0.00' for name in ('IRPJ','CSLL','COFINS','PIS','CPP','ISS'))
        c=candidate(report)
        expected=tax_shares(c)
        self.assertEqual(len(expected),6)
        official={k:v[1] for k,v in expected.items()}
        self.assertTrue(shares_match(c,official))
        official['ISS']+=Decimal('0.01')
        official['CPP']-=Decimal('0.01')
        self.assertFalse(shares_match(c,official))
        with TemporaryDirectory() as d:
            h=History(Path(d)/'test.sqlite')
            with self.assertRaises(ValueError):h.save(c,Decimal('504.00'),True,official)
            h.save(c,Decimal('504.00'),False,official)
            self.assertIn('ISS',h.get(c)[3])
