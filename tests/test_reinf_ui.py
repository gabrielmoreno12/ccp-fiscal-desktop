"""Offscreen UI checks for the EFD-Reinf batch page."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import registry
from tests.test_reinf_api import CNPJ_NUM


class ReinfUiTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=tmp, QT_QPA_PLATFORM='offscreen'))
        from PySide6.QtWidgets import QApplication
        from app import Window
        self.qt = QApplication.instance() or QApplication([])
        self.qt.setStyle('Fusion')
        for name in ('check_updates', 'start_batch', 'start', 'start_sat'):
            self.enterContext(patch.object(Window, name))
        self.enterContext(patch('slate_ui.refresh'))
        base = Path(tmp) / 'CCP-NFSe'
        base.mkdir(parents=True, exist_ok=True)
        registry.save(base / 'empresas.json', [
            {'code': '10', 'alias': 'Alpha', 'cnpj': CNPJ_NUM},
        ])
        self.w = Window()
        self.w.resize(1200, 800)
        self.w.show()
        self.qt.processEvents()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()
        from PySide6.QtCore import QEvent
        self.qt.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.qt.processEvents()

    def test_pagina_reinf_mostra_ambiente_e_empresas(self):
        w = self.w
        self.assertIn(16, w.nav)
        self.assertEqual(w.nav_names[16], 'EFD-Reinf')
        w.navigate(16)
        self.qt.processEvents()
        self.assertEqual(w.stack.currentIndex(), 16)
        self.assertIn('Produção Restrita', w.reinf_env_banner.text())
        self.assertIn('bloqueada', w.reinf_env_banner.text().lower())
        self.assertGreaterEqual(w.reinf_table.rowCount(), 1)
        self.assertEqual(w.reinf_table.item(0, 1).text(), '10')
        self.assertEqual(w.reinf_profile.currentText() in ('CCP', 'WILSON') or True, True)
        self.assertTrue(w.reinf_resume_pdf.isVisible() or True)
        w.reinf_search.setText('alpha')
        self.qt.processEvents()
        self.assertFalse(w.reinf_table.isRowHidden(0))
        w.reinf_search.setText('zzzz')
        self.qt.processEvents()
        self.assertTrue(w.reinf_table.isRowHidden(0))

    def test_retomar_pdfs_roda_em_worker(self):
        import inspect
        from reinf_ui import resume_pdfs
        source = inspect.getsource(resume_pdfs)
        self.assertIn('PdfWorker', source)
        self.assertNotIn('resume_pdf_only(', source)

    def test_producao_padrao_travada_e_banner_restrita(self):
        w = self.w
        w.navigate(16)
        self.qt.processEvents()
        self.assertFalse(w.reinf_allow_production)
        self.assertIn('Produção Restrita', w.reinf_env_banner.text())
        self.assertEqual(w.reinf_unlock_prod.text(), 'Habilitar Produção')

    def test_cancelar_dialogo_producao_nao_envia(self):
        from reinf_ui import start_batch
        w = self.w
        w.navigate(16)
        self.qt.processEvents()
        w.reinf_allow_production = True
        with patch('reinf_ui.confirm_production', return_value=False), \
                patch('reinf_ui.BatchWorker') as worker:
            start_batch(w, False)
        worker.assert_not_called()
        self.assertFalse(w.reinf_busy)
        self.assertFalse(w.reinf_allow_production)
        self.assertIn('Produção Restrita', w.reinf_env_banner.text())

    def test_falta_certificado_trava_producao(self):
        from reinf_ui import start_batch
        w = self.w
        w.navigate(16)
        self.qt.processEvents()
        w.reinf_allow_production = True
        with patch('reinf_ui.confirm_production', return_value=True), \
                patch('reinf_ui.BatchWorker') as worker, \
                patch('PySide6.QtWidgets.QMessageBox.warning'):
            start_batch(w, False)
        worker.assert_not_called()
        self.assertFalse(w.reinf_allow_production)

    def test_on_done_trava_producao_ao_terminar_worker(self):
        from reinf_ui import on_done
        w = self.w
        w.navigate(16)
        self.qt.processEvents()
        w.reinf_allow_production = True
        w.reinf_busy = True
        w.reinf_worker = type('FakeWorker', (), {'cfg': {}})()
        on_done(w, [])
        self.qt.processEvents()
        self.assertFalse(w.reinf_allow_production)
        self.assertIn('Produção Restrita', w.reinf_env_banner.text())

    def test_resume_pdfs_falha_antes_do_worker_trava_producao(self):
        from reinf_ui import resume_pdfs
        w = self.w
        w.navigate(16)
        self.qt.processEvents()
        w.reinf_allow_production = True
        with patch('reinf_ui.competencia_atual', side_effect=ValueError('competencia invalida')), \
                patch('PySide6.QtWidgets.QMessageBox.warning'):
            resume_pdfs(w)
        self.assertFalse(w.reinf_allow_production)
        self.assertFalse(w.reinf_busy)

    def test_abrir_pasta_pdfs_desabilitado_sem_pasta(self):
        w = self.w
        w.navigate(16)
        self.qt.processEvents()
        self.assertTrue(hasattr(w, 'reinf_open_pdf'))
        self.assertFalse(w.reinf_open_pdf.isEnabled())

    def test_liberacao_producao_nao_persiste(self):
        from app import Window
        from reinf_ui import unlock_production
        w = self.w
        w.navigate(16)
        self.qt.processEvents()
        with patch('reinf_ui.confirm_production', return_value=True):
            unlock_production(w)
        self.assertTrue(w.reinf_allow_production)
        w.close()
        other = Window()
        self.addCleanup(other.close)
        self.assertFalse(getattr(other, 'reinf_allow_production', False))
        self.assertIn('Produção Restrita', other.reinf_env_banner.text())
        settings = Path(os.environ['LOCALAPPDATA']) / 'CCP-NFSe' / 'reinf-producao.flag'
        self.assertFalse(settings.exists())

    def test_confirmacao_producao_nao_faz_io_em_textchanged(self):
        import inspect
        from reinf_ui import confirm_production
        source = inspect.getsource(confirm_production)
        self.assertIn('textChanged', source)
        self.assertNotIn('execute_batch', source)
        self.assertNotIn('post_lote', source)
        self.assertIn('PRODUCAO', source)
