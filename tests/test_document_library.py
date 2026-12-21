import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from contextlib import closing

import bridge_monitor as journal
import document_library as lib

CNPJ = '12345678000199'
RECEIPT = """RECIBO DE ENTREGA DA APURAÇÃO NO PGDAS-D
12.345.678/0001-99
CNPJ das filiais presentes nesta declaração Nenhuma.
11/2026 12345678202611001 R$ 8.400,00 R$ 504,00 R$ 0,00 R$ 504,00
Informações da Recepção da Apuração"""
GUIDE = """Simples Nacional
12.345.678/0001-99
novembro/2026
Composição do Documento de Arrecadação
Totais 504,00 6,00 510,00"""


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(os.environ,LOCALAPPDATA=folder.name,QT_QPA_PLATFORM='offscreen')
        env.start()
        self.addCleanup(env.stop)
        self.job = dict(id='x',cnpj=CNPJ,companyName='Ação Teste',das='504.00',period='11/2026')
        self.files = {k:self.root/(k+'.pdf') for k in ('receipt','guide')}
        for k,p in self.files.items():
            p.write_bytes(b'%PDF-1.4 '+k.encode())
        journal.record_documents(self.job,self.files)

    def test_history_no_mixing(self):
        with patch.object(journal.time,'time',return_value=2000000000):
            journal.record_document(dict(self.job,id='y',das='777.00'),'guide',self.files['guide'])
        rows = lib.load()
        self.assertEqual(len(lib.filtered(rows)),1)
        self.assertEqual(len(lib.filtered(rows,history=True)),2)
        self.assertFalse(rows[0].complete)
        self.assertTrue(rows[1].previous)
        self.assertIn('777,00',lib.summary(rows))
        self.assertEqual(lib.filtered(rows,'acao','11/2026','receipt'),[rows[0]])
        self.assertEqual(lib.filtered(rows,'12.345.678/0001-99'),[rows[0]])
        self.assertFalse(lib.filtered(rows,period='10/2026'))
        self.assertFalse(lib.filtered(rows,status='ok'))
        with self.assertRaises(ValueError):
            lib.bundle(self.root/'old.zip',rows[1:])

    def test_beyond_recent_limit(self):
        with closing(journal.connect()) as db, db:
            db.executemany('INSERT INTO documents VALUES (?,?,?,?,?,?,?,?)',
                           [(str(i),'receipt',str(i).zfill(14),'10/2026','0','',1,'Teste') for i in range(420)])
        self.assertEqual(len(lib.filtered(lib.load(),period='10/2026')),420)

    def test_missing_files_and_same_file(self):
        journal.record_document(self.job,'guide',self.files['receipt'])
        self.assertFalse(lib.load()[0].complete)
        self.files['guide'].write_bytes(b'')
        journal.record_documents(self.job,self.files)
        self.assertEqual(lib.load()[0].states[1],'Indisponível')
        self.files['receipt'].unlink()
        self.assertEqual(len(lib.filtered(lib.load(),status='missing')),1)

    def test_csv_and_no_overwrite(self):
        journal.record_documents(dict(self.job,companyName=' =2+2'),self.files)
        self.assertIn("' =2+2;",lib.spreadsheet(lib.load()))
        target = self.files['guide']
        with self.assertRaises(FileExistsError):
            with lib.new_file(target):
                self.fail('overwrite')
        self.assertEqual(target.read_bytes(),b'%PDF-1.4 guide')

    def test_zip(self):
        out = self.root/'test.zip'
        with patch.object(lib.reader,'read_text',side_effect=[RECEIPT,GUIDE]):
            lib.bundle(out,lib.load())
        with zipfile.ZipFile(out) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len(z.namelist()),3)
            self.assertEqual(z.read(f'{CNPJ}/2026/11-2026/GUIA DAS {CNPJ} 11-2026.pdf'),self.files['guide'].read_bytes())
            self.assertIn('504,00',z.read('Documentos.csv').decode('utf-8-sig'))

    def test_zip_reads_actual_pdf_bytes(self):
        from reportlab.pdfgen.canvas import Canvas
        for kind, content in [('receipt',RECEIPT), ('guide',GUIDE)]:
            pdf = Canvas(str(self.files[kind]))
            pdf.setFont('Helvetica',10)
            for i,line in enumerate(content.splitlines()):
                pdf.drawString(24,760-i*24,line)
            pdf.save()
        out = self.root/'real-layout.zip'
        lib.bundle(out,lib.load())
        with zipfile.ZipFile(out) as z:
            self.assertEqual(len(z.namelist()),3)

    def test_wrong_guide_rolls_back(self):
        out = self.root/'test.zip'
        for wrong in (GUIDE.replace('novembro','outubro'),GUIDE.replace('504','505'),GUIDE.replace('12.345','98.765')):
            with patch.object(lib.reader,'read_text',side_effect=[RECEIPT,wrong]), self.assertRaises(ValueError):
                lib.bundle(out,lib.load())
            self.assertFalse(out.exists())
            self.assertFalse(list(self.root.glob('.ccp-*')))

    def test_large_table_formats_on_demand(self):
        from dataclasses import replace
        from PySide6.QtWidgets import QApplication
        from documents_ui import Documents
        app = QApplication.instance() or QApplication([])
        panel = Documents()
        record = lib.load()[0]
        panel.rows = [replace(record, job=str(i), stamp=i) for i in range(5000)]
        panel.render()
        self.assertEqual(panel.model.rowCount(),5000)
        self.assertLess(sum('cells' in vars(r) for r in panel.rows),500)
        self.assertEqual(panel.model.index(4999,0).data(),record.company)
        self.assertEqual(panel.scope_rows()[0].job,'4999')
        panel.deleteLater()
        app.processEvents()

    def test_ui_sort_select_and_pdf(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        from pypdf import PdfReader
        from documents_ui import Documents
        app = QApplication.instance() or QApplication([])
        journal.record_documents(dict(self.job,id='a',period='10/2026',das='80.00'),self.files)
        panel = Documents()
        panel.rows = lib.load()
        panel.render()
        panel.table.sortByColumn(3,Qt.SortOrder.AscendingOrder)
        panel.table.selectRow(0)
        self.assertEqual([r.period for r in panel.scope_rows()],['10/2026'])
        panel.table.sortByColumn(3,Qt.SortOrder.DescendingOrder)
        self.assertEqual([r.period for r in panel.scope_rows()],['10/2026'])
        self.assertEqual(panel.table.selectionModel().selectedRows()[0].row(),1)
        panel.search.setText('11/2026')
        panel.render()
        self.assertFalse(panel.selection())
        self.assertEqual(len(panel.scope_rows()),1)
        self.assertEqual(panel.scope_rows()[0].period,'11/2026')
        target = self.root/'report.pdf'
        lib.report_pdf(target,panel.scope_rows()*60)
        reader = PdfReader(target)
        self.assertGreater(len(reader.pages),1)
        import pdfplumber
        with pdfplumber.open(target) as pdf:
            pages = [p.extract_text() or '' for p in pdf.pages]
        self.assertEqual(sum(''.join(page.split()).count(CNPJ) for page in pages),60,repr(pages[0][:550]))
        self.assertEqual(sum(page.count('11/2026') for page in pages),60,repr(pages[0][:550]))
        self.assertEqual(sum(page.count('504,00') for page in pages),60,repr(pages[0][:550]))
        self.assertTrue(all('CNPJ' in p.extract_text() for p in reader.pages),repr(reader.pages[0].extract_text()[:500]))
        panel.deleteLater()
        app.processEvents()
