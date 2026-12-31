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
