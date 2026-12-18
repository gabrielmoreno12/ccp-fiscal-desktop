import unittest
from decimal import Decimal
from pgdas_documents import guide, receipt
from pgdas_assisted import candidate

CNPJ='12.345.678/0001-99'
NAMES=('IRPJ','CSLL','COFINS','PIS','CPP','ISS')
C=candidate('CNPJ: 12345678000199\nCompetência: 11/2026\nAnexo: III\nReceita Domínio: 8400.00\nDAS Domínio: 504.00\nDAS calculado: 504.00\n'+'\n'.join(f'{n}: CCP 84.00 | Domínio 84.00 | Diferença 0.00' for n in NAMES))
GUIDE='Simples Nacional\n'+CNPJ+'\nnovembro/2026\nComposição do Documento de Arrecadação\n'+'\n'.join(f'{code} {name} - SIMPLES NACIONAL 84,00 1,00 85,00\n\n11/2026' for code,name in zip(('1001','1002','1004','1005','1006','1010'),('IRPJ','CSLL','COFINS','PIS','INSS','ISS')))+'\nTotais 504,00 6,00 510,00\nSENDA'
RECEIPT='RECIBO DE ENTREGA DA APURAÇÃO NO PGDAS-D\n'+CNPJ+'\nCNPJ das filiais presentes nesta declaração\nNenhuma.\n11/2026 12345678202611001 R$ 8.400,00 R$ 504,00 R$ 0,00 R$ 504,00\nInformações da Recepção da Apuração'
class DocumentTests(unittest.TestCase):
    def test_guide(self):
        g=guide(GUIDE,C)
        self.assertEqual(g['principal'],Decimal('504.00'))
        self.assertEqual(g['acrescimos'],Decimal('6.00'))
        self.assertEqual(g['shares']['CPP'],Decimal('84.00'))
    def test_receipt(self):
        self.assertEqual(receipt(RECEIPT,C)['revenue'],Decimal('8400.00'))
    def test_wrong_identity(self):
        with self.assertRaises(ValueError):guide(GUIDE.replace(CNPJ,'99.999.999/0001-99'),C)
        with self.assertRaises(ValueError):receipt(RECEIPT.replace('11/2026','10/2026'),C)

    def test_continued_guide(self):
        multi=GUIDE.replace('1005 PIS','SENDA Página 1/2\n'+CNPJ+'\nnovembro/2026\nComposição do Documento de Arrecadação\n1005 PIS')
        self.assertEqual(guide(multi,C)['principal'],Decimal('504.00'))
        with self.assertRaises(ValueError):guide(multi.replace('novembro/2026','outubro/2026',1),C)
    def test_read_all_pages(self):
        from unittest.mock import patch, MagicMock
        from pgdas_documents import read_text
        pages=[MagicMock(),MagicMock()]
        pages[0].extract_text.return_value='primeira'
        pages[1].extract_text.return_value='segunda'
        with patch('pdfplumber.open') as op:
            op.return_value.__enter__.return_value.pages=pages
            self.assertEqual(read_text('fake.pdf'),'primeira\nsegunda')
