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

    def report(self):
        return '\n'.join(['CNPJ: 12345678000199','Competência: 11/2026','Anexo: III','Receita Domínio: 100','RBT12: 100','DAS Domínio: 6','DAS calculado: 6','Diferença DAS: 0','Receita com ISS retido (SN): 0','ISS nos XMLs: Sem retenção explícita','Receita NFS-e: 100','Diferença receita: 0','Receita com ISS retido (NFS-e): 0','Diferença receita retida: 0','Base do DAS Proposto: receita NFS-e; RBT12 informado pelo Domínio.']+[f'{k}: CCP 1 | Domínio 1 | Diferença 0' for k in ('IRPJ','CSLL','COFINS','PIS','CPP','ISS')]+[f'NFS-e {k}: 1' for k in ('IRPJ','CSLL','COFINS','PIS','CPP','ISS')])

    def test_automatic_review(self):
        from pgdas_assisted import candidate
        report=self.report()
        self.assertTrue(b.automatic_review(candidate(report)))
        for modified in (report.replace('NFS-e ISS: 1','NFS-e ISS: 0'),report.replace('ISS nos XMLs: Sem retenção explícita','ISS nos XMLs: Não confirmado'),report.replace('Receita NFS-e: 100','Receita NFS-e: 101'),report+'\nAtenção: competência divergente'):
            with self.assertRaises(ValueError):b.automatic_review(candidate(modified))

    def test_factor_r_service(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'LOCALAPPDATA':d}):
            report = self.report()+'\nFator R: sujeito conforme relatório SN'
            self.assertTrue(b.dispatch(report)['factor'])

    def test_original_once(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'LOCALAPPDATA':d}):
            report=self.report()
            for bad in (report+'\nFator R: sujeito',report+'\nAtividade mista: várias',report.replace('Receita NFS-e: 100','Receita NFS-e: 90')):
                with self.assertRaises(ValueError):b.dispatch(bad)
            job=b.dispatch(report)
            self.assertEqual(job['das'],'6.00')
            self.assertNotIn('shares',job)
            token=job['id']
            self.assertFalse(b.reserve(token,'6.00'))
            self.assertTrue(b.progress(token,'summary','6.00'))
            self.assertFalse(b.reserve('other','6.00'))
            self.assertFalse(b.reserve(token,'6.01'))
            self.assertTrue(b.reserve(token,'6.00'))
            self.assertFalse(b.reserve(token,'6.00'))
            b.cancel()
            with self.assertRaises(ValueError):b.dispatch(report)
            next_job=b.dispatch(report.replace('11/2026','10/2026'))
            self.assertNotEqual(next_job['id'],token)
            b.cancel()
            self.assertFalse(b.reserve(next_job['id'],'6.00'))

    def test_test_mode_requires_individual_confirmation_and_preserves_history(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'LOCALAPPDATA':d}):
            report=self.report()
            job=b.dispatch(report)
            b.progress(job['id'],'summary','6.00')
            self.assertTrue(b.reserve(job['id'],'6.00'))
            b.cancel()
            c=b.eligible(report,test_mode=True)
            self.assertTrue(b.lock_path(c).exists())
            with self.assertRaises(ValueError):b.dispatch(report,test_mode=True)
            again=b.dispatch(report,test_mode=True,confirm_repeat=True)
            self.assertFalse(b.lock_path(c).exists())
            self.assertEqual(len(list(b.root().glob('*-historico-*.json'))),1)
            b.progress(again['id'],'summary','6.00')
            self.assertTrue(b.reserve(again['id'],'6.00'))
            b.cancel()
            with self.assertRaises(ValueError):b.eligible(report)
            with self.assertRaises(ValueError):
                b.eligible(report.replace('Receita NFS-e: 100','Receita NFS-e: 90'),test_mode=True)

    def test_documents_only_reuses_unchanged_receipt_for_same_job_and_folder(self):
        from pathlib import Path
        import bridge_monitor as journal
        import lot_store
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,LOCALAPPDATA=d):
            root=Path(d)
            c=b.eligible(self.report())
            lot_store.create([((c['cnpj'],c['period']),c['fingerprint'])],root)
            original=b.dispatch(self.report(),before_publish=lot_store.claim)
            b.progress(original['id'],'summary',original['das'])
            self.assertTrue(b.reserve(original['id'],original['das']))
            receipt=root/'receipt.pdf'
            receipt.write_bytes(b'%PDF-1.4 original')
            journal.record_document(original,'receipt',receipt)
            b.cancel()
            recovery=b.documents_only(c,'Teste',receipt_folder=root)
            self.assertTrue(recovery['reuseReceipt'])
            self.assertEqual(journal.archived_kinds(recovery),{'receipt'})
            self.assertFalse(b.reserve(recovery['id'],recovery['das']))
            self.assertFalse(b.progress(recovery['id'],'complete'))
            guide=root/'guide.pdf'
            guide.write_bytes(b'%PDF-1.4 guide')
            journal.record_document(recovery,'guide',guide)
            self.assertTrue(b.progress(recovery['id'],'complete'))
            self.assertEqual(lot_store.reconcile(),[])
            b.cancel()
            self.assertTrue(b.lock_path(c).exists())
            self.assertFalse(b.documents_only(c,'Teste',receipt_folder=root/'outra')['reuseReceipt'])
            b.cancel()
            receipt.write_bytes(b'%PDF-1.4 changed')
            self.assertFalse(b.documents_only(c,'Teste',receipt_folder=root)['reuseReceipt'])
            b.cancel()
