import os,tempfile,unittest
from decimal import Decimal
from unittest.mock import patch
import bridge_job as b

class JobTests(unittest.TestCase):
    def test_lifecycle(self):
        c={'annex':'III','retained':Decimal(0),'cnpj':'12345678000199','period':'11/2026','revenue':Decimal(100),'das':Decimal(6)}
        shares={k:(Decimal(1),Decimal(1)) for k in ('IRPJ','CSLL','COFINS','PIS','CPP','ISS')}
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'LOCALAPPDATA':d}),patch.object(b,'tax_shares',return_value=shares):
            with self.assertRaises(ValueError):b.create(c,'caixa')
            j=b.create(c,'competencia')
            self.assertEqual(b.active(),j)
            with self.assertRaises(ValueError):b.create(c,'competencia')
            self.assertFalse(b.progress(j['id'],'transmitted'))
            self.assertTrue(b.progress(j['id'],'received'))
            self.assertEqual(b.status(j['id'])['stage'],'received')
            b.cancel()
            self.assertIsNone(b.active())
            self.assertFalse(b.progress(j['id'],'received'))

    def test_automatic_review(self):
        from pgdas_assisted import candidate
        report='\n'.join(['CNPJ: 12345678000199','Competência: 11/2026','Anexo: III','Receita Domínio: 100','DAS Domínio: 6','DAS calculado: 6','Diferença DAS: 0','Receita com ISS retido (SN): 0','ISS nos XMLs: Sem retenção explícita','Receita NFS-e: 100','Diferença receita: 0','Receita com ISS retido (NFS-e): 0','Diferença receita retida: 0','Base do DAS Proposto: receita NFS-e; RBT12 informado pelo Domínio.']+[f'{k}: CCP 1 | Domínio 1 | Diferença 0' for k in ('IRPJ','CSLL','COFINS','PIS','CPP','ISS')]+[f'NFS-e {k}: 1' for k in ('IRPJ','CSLL','COFINS','PIS','CPP','ISS')])
        self.assertTrue(b.automatic_review(candidate(report)))
        for modified in (report.replace('NFS-e ISS: 1','NFS-e ISS: 0'),report.replace('ISS nos XMLs: Sem retenção explícita','ISS nos XMLs: Não confirmado'),report.replace('Receita NFS-e: 100','Receita NFS-e: 101'),report+'\nAtenção: competência divergente'):
            with self.assertRaises(ValueError):b.automatic_review(candidate(modified))
