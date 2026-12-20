import unittest
import tempfile
from unittest.mock import patch
from inconsistencies import collect, matches
import os


class IssueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=tmp.name, QT_QPA_PLATFORM='offscreen')
        env.start()
        self.addCleanup(env.stop)
        self.row = dict(cnpj='00000000000021',name='AÇAO',period='11/2026',status='Disponível para envio de DAS')
        self.rows = {self.row['cnpj']:self.row}
        self.entry = dict(code='1',alias='Ação',cnpj='')

    def test_unique(self):
        f, = collect([self.entry],self.rows,{},None)
        self.assertEqual(f.cnpj,self.row['cnpj'])
        self.assertEqual(f.original,self.entry)
        self.assertFalse(self.entry['cnpj'])
        self.assertTrue(matches('00.000.000/0000-21','',f.cnpj))
        self.assertTrue(matches('acao',f.name,''))

    def test_ambiguous(self):
        alerts = collect([self.entry,dict(self.entry,code='2')],self.rows,{},None)
        self.assertFalse(any(f.original and f.cnpj for f in alerts))
        self.assertEqual(sum('repetido' in f.reason for f in alerts),2)

    def test_parallel_alerts(self):
        self.row.update(status='Divergência',diff=-2,paths={'receipt':'missing.pdf'},das=3,package_das=4)
        alerts = collect([],self.rows,{},None)
        self.assertEqual(sum(f.category=='Documentos' for f in alerts),3)
        self.assertTrue(any('-2,00' in f.reason for f in alerts))
        self.assertFalse(any(f.category=='Documentos' for f in collect([],self.rows,{},self.row)))

    def test_period_suffix(self):
        self.row['name']='AÇAO 11-26'
        f, = collect([self.entry],self.rows,{},None)
        self.assertEqual(f.original,self.entry)
        self.row['name']='AÇAO 10-26'
        self.assertEqual(len(collect([self.entry],self.rows,{},None)),2)

    def test_confirm_and_cancel(self):
        from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
        from app import Window
        import registry
        qt = QApplication.instance() or QApplication([])
        with patch.object(Window,'check_updates'), patch('bridge_job.dispatch') as send:
            w = Window()
            try:
                registry.save(w.registry_path,[self.entry])
                cnpj = '12345678000195'
                f, = collect([self.entry],{cnpj:dict(self.row,cnpj=cnpj)}, {}, None)
                with patch.object(QDialog,'exec',return_value=0):
                    w.edit_registry(False,suggestion=f)
                self.assertEqual(registry.load(w.registry_path),[self.entry])
                with patch.object(QDialog,'exec',return_value=1), patch.object(QMessageBox,'warning') as warn:
                    w.edit_registry(False,suggestion=f)
                    warn.assert_not_called()
                    self.assertEqual(registry.load(w.registry_path),[dict(self.entry,cnpj=cnpj)])
                    w.edit_registry(False,suggestion=f)
                    warn.assert_called_once()
                send.assert_not_called()
            finally:
                w.close()
                w.deleteLater()
                qt.processEvents()

    def test_known(self):
        self.assertFalse(collect([dict(self.entry,cnpj=self.row['cnpj'])],self.rows,{},None))
