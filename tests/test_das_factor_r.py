import unittest
from decimal import Decimal
from das_report import parse

class FactorRTests(unittest.TestCase):
    def test_tables(self):
        for table in ('1 - Sujeitos','2 - Não sujeitos'):
            with self.subTest(table=table):
                text=f'''Período: 11/2026
CNPJ: 11.111.111/0001-11
Início das atividades: 01/01/2020
Regime de Competência 1.000,00 0,00 1.000,00
ao período de apuração (RBT12) 100.000,00 0,00 100.000,00
Anexo: Anexo III - Serviços
Tabela: Tabela {table} ao fator "r" - Sem retenção ou substituição tributária, com ISS devido ao próprio Município
Receita Tributada Total: 1.000,00
Valor: 2,40 2,10 7,69 1,67 26,04 20,10
Outros Acréscimos: 0,00
Outras Deduções: 0,00
Valor Diferido: 0,00
Valor Fixo ICMS: 0,00
Valor Fixo ISS: 0,00
Simples Nacional a recolher: 60,00'''
                for conflict in ('CNPJ: 22.222.222/0001-22','Período: 10/2026',
                                 'Valor: 1,00 2,00 3,00 4,00 5,00 6,00',
                                 'Simples Nacional a recolher: 80,00'):
                    with self.subTest(conflict=conflict),self.assertRaises(ValueError):
                        parse(text+'\n'+conflict)
                with self.assertRaises(ValueError):
                    parse(text.replace('1.000,00','1..000,00'))
                from das_simulation import scenario
                profile = parse(text, simulation=True)['calculation']
                profile['due'] = 6000
                base = 10000000
                for fs, expected in [(2800000, 6000), (2799999, 15500 if table.startswith('1') else 6000)]:
                    total, _ = scenario('11/2026', profile, base, 100000, fs, (100000, 0))
                    self.assertLessEqual(abs(total - expected), 2)
                with self.assertRaises(ValueError):
                    scenario('11/2026', profile, base, 99999, 0, (0,0))
                with self.assertRaises(ValueError):
                    scenario('11/2026', profile, None, 100000, 0, (0,0))
                result=parse(text)['calculation']
                self.assertEqual(result['total'],Decimal('60.00'))
                self.assertEqual(result['factor_r'],table.startswith('1'))
                with self.assertRaises(ValueError):
                    parse(text.replace('Sem retenção','Com retenção'))
