"""Regression coverage for sorted fiscal row identity and frozen table selection."""
import os
import tempfile
import unittest
from unittest.mock import patch

class DasTableTests(unittest.TestCase):
    def test_sort_filter_totals_and_frozen_columns(self):
        from PySide6.QtCore import Qt, QItemSelectionModel
        from PySide6.QtWidgets import QApplication, QMessageBox
        from PySide6.QtTest import QTest
        from app import Window, DAS_RECORD, DAS_NUMBER
        qt=QApplication.instance() or QApplication([])
        qt.setStyle('Fusion')
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCALAPPDATA=temp, QT_QPA_PLATFORM='offscreen'), patch.object(Window,'check_updates'), patch('bridge_job.eligible',side_effect=ValueError('Teste')), patch('bridge_monitor.annotations',return_value={}), patch('bridge_monitor.audit_row'), patch('slate_ui.refresh'):
            w=Window()
            try:
                w.resize(1300,850); w.show(); w.navigate(6)
                t=w.das_table
                def add(name,num,diff):
                    report=f'Receita Domínio: {num}\nReceita NFS-e: {num}\nDiferença receita: 0\nDAS Domínio: {num}\nDAS calculado: {num}\nDiferença DAS: {diff}\nReferência: {name}'
                    w.add_das_row(report,name)
                add('Zeta empresa', '1000','-10')
                add('Alfa empresa', '20','0')
                add('Beta empresa', '300','0')
                qt.processEvents()
                w.sort_das(1)
                self.assertEqual([t.item(i,0).text() for i in range(3)],['Alfa empresa','Beta empresa','Zeta empresa'])
                w.sort_das(1)
                self.assertEqual([t.item(i,0).text() for i in range(3)],['Zeta empresa','Beta empresa','Alfa empresa'])
                add('Delta empresa','90','0')
                self.assertEqual([t.item(i,0).text() for i in range(4)],['Zeta empresa','Beta empresa','Delta empresa','Alfa empresa'])
                for i,(report,status) in enumerate(w.das_rows):
                    self.assertEqual(tuple(t.item(i,0).data(DAS_RECORD)),(report,status))
                t.clearSelection()
                for r in (0,2):
                    t.selectionModel().select(t.model().index(r,0),QItemSelectionModel.SelectionFlag.Select|QItemSelectionModel.SelectionFlag.Rows)
                self.assertIn('Selecionadas: 2',w.das_totals.text())
                self.assertIn('Receita SN: 1.090,00',w.das_totals.text())
                self.assertIn('Dif. DAS: -10,00',w.das_totals.text())
                self.assertIs(t.frozen.selectionModel(),t.selectionModel())
                # Filters exclude hidden selections from the totals and mirror hidden rows.
                w.das_search.setText('Delta')
                qt.processEvents()
                self.assertIn('Selecionadas: 1',w.das_totals.text())
                self.assertIn('Receita SN: 90,00',w.das_totals.text())
                self.assertTrue(t.frozen.isRowHidden(0));self.assertFalse(t.frozen.isRowHidden(2))
                w.das_search.clear();t.clearSelection()
                # Force overflow and confirm fixed-column coordinates stay put.
                for col in range(1,7):t.setColumnWidth(col,240)
                qt.processEvents()
                fixed=t.frozen.visualRect(t.model().index(0,7))
                self.assertGreater(t.horizontalScrollBar().maximum(),0)
                t.horizontalScrollBar().setValue(t.horizontalScrollBar().maximum())
                qt.processEvents()
                self.assertEqual(t.frozen.visualRect(t.model().index(0,7)),fixed)
                QTest.mouseClick(t.frozen.viewport(),Qt.MouseButton.LeftButton,pos=t.frozen.visualRect(t.model().index(2,0)).center())
                self.assertTrue(t.item(2,0).isSelected())
                self.assertIn('Referência: Delta empresa',w.das_detail.toPlainText())
                self.assertIn('Selecionadas: 1',w.das_totals.text())
                # Deleting in sorted order must remove the intended fiscal record.
                with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
                    w.remove_das_rows()
                self.assertEqual(len(w.das_rows),3)
                self.assertFalse(any('Delta empresa' in report for report,_ in w.das_rows))
                t.frozen.horizontalHeader().sectionClicked.emit(7)
                self.assertEqual([t.item(i,7).text() for i in range(3)],['Divergência','Pendente','Pendente'])
                for i,(report,status) in enumerate(w.das_rows):
                    self.assertEqual(tuple(t.item(i,0).data(DAS_RECORD)),(report,status))
                w.add_das_row('CNPJ: 12345678000199\nCompetência: 11/2026\nReceita Domínio: 100','Perfil fictício')
                idx=next(i for i,(r,_) in enumerate(w.das_rows) if '12345678000199' in r)
                t.selectionModel().select(t.model().index(idx,0),QItemSelectionModel.SelectionFlag.ClearAndSelect|QItemSelectionModel.SelectionFlag.Rows)
                self.assertEqual({i.row() for i in t.selectedIndexes()},{idx})
                with patch.object(w,'refresh_das_table',wraps=w.refresh_das_table) as refreshed:
                    w.reclassify_das_tests(False)
                    refreshed.assert_called_once()
                self.assertEqual({t.item(i.row(),0).text() for i in t.selectedIndexes()},{'Perfil fictício'})
                t.clearSelection()
                # Enough records to test pixel-based vertical synchronization.
                for i in range(30):add(f'Empresa {i:02d}',str(200+i),'0')
                qt.processEvents()
                t.verticalScrollBar().setValue(t.verticalScrollBar().maximum())
                qt.processEvents()
                self.assertEqual(t.verticalScrollBar().value(),t.frozen.verticalScrollBar().value())
                last=t.rowCount()-1
                self.assertEqual(t.visualRect(t.model().index(last,1)).top(),t.frozen.visualRect(t.model().index(last,0)).top())
                w.theme.setCurrentText('Windows XP – Retro Black');qt.processEvents()
                self.assertTrue(t.alternatingRowColors());self.assertTrue(t.frozen.alternatingRowColors())
            finally:
                w.close();w.deleteLater();qt.processEvents()
