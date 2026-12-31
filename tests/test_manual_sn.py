"""Offline Anexo I, using the real report parser and local SAT database."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bridge_job as jobs
import pgdas_history
import pgdas_manual as manual
import registry
from pgdas_assisted import candidate
from test_das_sat import CNPJ,seed,nfe_xml

SN="""Período: 11/2026
CNPJ: 12.345.678/0001-95
Regime de Competência 1.000,00 0,00 1.000,00
ao período de apuração (RBT12) 100.000,00 0,00 100.000,00
Simples Nacional a recolher: 40,00
Início das atividades: 01/01/2020
Outros Acréscimos: 0,00
Outras Deduções: 0,00
Valor Diferido: 0,00
Valor Fixo ICMS: 0,00
Valor Fixo ISS: 0,00
Anexo: Anexo I - Comércio
Tabela: Tabela 1 - Sem substituição tributária
Receita Tributada Total: 1.000,00
Valor: 2,20 1,40 5,10 1,10 16,60 13,60"""


class ManualTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=tmp.name,QT_QPA_PLATFORM='offscreen'))
        self.base=Path(tmp.name)/'CCP-NFSe'
        self.base.mkdir()
        self.register()

    def register(self,flag='sim'):
        registry.save(self.base/'empresas.json',[registry.entry('7','Exemplo',CNPJ,manual_sn=flag)])

    def report(self,notes=()):
        from app import Window
        from das_report import parse
        with patch('das_report.read_pdf',return_value=parse(SN)):
            return Window.audit_das_file(self,'sn.pdf',None,notes,set(),(2026,11),CNPJ)

    def test_accept_then_cancel(self):
        report=self.report()
        self.assertIn('SAT-SC manual: ausente',report)
        self.assertNotIn('Receita SAT-SC: 0',report)
        with self.assertRaises(ValueError):jobs.eligible(report,test_mode=True)
        with self.assertRaises(ValueError):manual.review(report,True)
        manual.review(report,True,confirm_no_notes=True)
        self.assertTrue(jobs.eligible(report)['manualSN'])
        with self.assertRaises(ValueError):jobs.eligible(report.replace('11/2026','10/2026'))
        with self.assertRaises(ValueError):jobs.eligible(report.replace('100000.00','101000.00'))
        manual.review(report,False)
        with self.assertRaises(ValueError):jobs.dispatch(report)
        manual.review(report,True,confirm_no_notes=True)
        job=jobs.dispatch(report)
        self.assertTrue(job['manualSN'])
        self.assertFalse(job['noMovement'])
        self.assertEqual((job['revenue'],job['das'],job['icms']),('1000.00','40.00','13.60'))
        jobs.progress(job['id'],'summary','40.00')
        seed(self.base,CNPJ,[nfe_xml('1'*44,CNPJ)])
        self.assertFalse(jobs.reserve(job['id'],'40.00'))
        jobs.cancel()
        self.assertNotIn('SAT-SC manual:',self.report())

    def test_empty_sat_and_registration(self):
        seed(self.base,CNPJ,[])
        report=self.report()
        self.assertIn('SAT-SC manual: zerado',report)
        manual.review(report,True)
        self.assertTrue(jobs.eligible(report))
        self.register('')
        self.assertNotIn('SAT-SC manual:',self.report())
        with self.assertRaises(ValueError):jobs.eligible(report)
        self.register()
        pgdas_history.clear('results')
        self.assertFalse(manual.approved(candidate(report)))

    def test_errors_and_incomplete_cache(self):
        report=self.report()
        for invalid in [report.replace('Anexo: I','Anexo: III'),report.replace('13.60','13.59'),
                        self.report([dict(cnpj=CNPJ,env='Produção',year=2026,month=11,counts={'NORMAL':1})])]:
            with self.assertRaises(ValueError):manual.review(invalid,True,confirm_no_notes=True)
        seed(self.base,CNPJ,[],status='Erro')
        self.assertNotIn('SAT-SC manual:',self.report())

    def test_commerce_receipt_and_guide(self):
        from reportlab.pdfgen.canvas import Canvas
        from bridge_archive import archive,scan_period
        from test_pgdas_documents import RECEIPT
        report=self.report()
        manual.review(report,True,confirm_no_notes=True)
        c=jobs.eligible(report)
        folders={CNPJ:'7-Exemplo'}
        (self.base/'7-Exemplo'/'2026'/'11-2026').mkdir(parents=True)
        path=self.base/'documento.pdf'
        def store(text):
            canvas=Canvas(str(path))
            for i,line in enumerate(text.splitlines()):canvas.drawString(20,780-i*18,line)
            canvas.save()
            return archive(path,c,self.base,folders)[0]
        receipt=RECEIPT.replace('0001-99','0001-95').replace('8.400,00','1.000,00').replace('504,00','40,00')
        self.assertEqual(store(receipt),'receipt')
        self.assertEqual(next(scan_period([c],self.base,folders))[5],'Ausente')
        taxes=[('1001 IRPJ','2,20'),('1002 CSLL','1,40'),('1004 COFINS','5,10'),
               ('1005 PIS','1,10'),('1006 INSS','16,60'),('1007 ICMS','13,60')]
        guide='Simples Nacional\n12.345.678/0001-95\nnovembro/2026\nComposição do Documento de Arrecadação\n'
        guide+='\n'.join(f'{name} - SIMPLES NACIONAL {value} {value}\n11/2026' for name,value in taxes)
        guide+='\nTotais 40,00 40,00\nSENDA'
        self.assertEqual(store(guide),'guide')
        self.assertEqual(next(scan_period([c],self.base,folders))[-1],'Documentação completa')
