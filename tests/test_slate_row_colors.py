"""Exercise real rendered row colors under the application stylesheet."""
import os
import tempfile
import unittest
from unittest.mock import patch

class SlateRowColors(unittest.TestCase):
    def test_rendered_rows(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCALAPPDATA=temp, QT_QPA_PLATFORM='offscreen'):
            from PySide6.QtWidgets import QApplication
            from PySide6.QtGui import QIcon
            from PySide6.QtCore import Qt
            from PySide6.QtTest import QTest
            from pathlib import Path
            from app import Window
            import slate_ui as slate
            from xp_style import THEMES, is_dark, BLACK
            qt=QApplication.instance() or QApplication([])
            qt.setStyle("Fusion")
            self.assertFalse(QIcon(str(Path(__file__).resolve().parents[1]/'ccp.ico')).isNull())
            with patch.object(Window,'check_updates'), patch('bridge_job.eligible',side_effect=ValueError('Teste')), patch('bridge_monitor.annotations',return_value={}), patch('bridge_monitor.audit_row'), patch('slate_ui.refresh'):
                window=Window()
                try:
                    window.resize(1640,900)
                    window.show()
                    for name,difference,retained in [('Divergente','-10','5'),('Retido','0','5'),('Igual','0','0')]:
                        report='\n'.join(['Receita Domínio: 1234.56','Receita NFS-e: 1234.56','Diferença receita: 0','DAS Domínio: 10','DAS calculado: '+('0' if difference!='0' else '10'),'Diferença DAS: '+difference,'Receita com ISS retido (SN): '+retained,'Faixa: 2','Alíquota efetiva: 6,4555%','IRPJ: CCP 1.25 | Domínio 1.25 | Diferença 0.00'])
                        window.add_das_row(report,name)
                    window.result=dict(rows=[
                        dict(number=1,date='2026-11-10',classification='NORMAL',amount=100,taker='Empresa teste',retentions=['ISS'],iss_retention='SIM'),
                        dict(number=2,date='2026-11-10',classification='CANCELADA',amount=100,taker='Empresa teste',retentions=['ISS']),
                        dict(number=3,date='2026-11-10',classification='NORMAL',amount=100,taker='Empresa teste',retentions=[])],
                        totals={'NORMAL':200,'CANCELADA':100},counts={'NORMAL':2,'CANCELADA':1},company='Teste',cnpj='123',month=11,year=2026,imported=0,complete=True)
                    window.render()
                    def assert_cell(table,row,col,expected):
                        item=table.item(row,col)
                        self.assertEqual(item.background().color().name(),expected)
                        view=table.frozen if hasattr(table,'frozen') and col in (0,7) else table
                        if view is table:table.scrollToItem(item)
                        qt.processEvents()
                        rect=view.visualRect(table.model().index(row,col))
                        self.assertTrue(rect.isValid())
                        pix=view.viewport().grab()
                        image=pix.toImage()
                        x,y=round((rect.left()+5)*pix.devicePixelRatio()),round((rect.top()+4)*pix.devicePixelRatio())
                        self.assertTrue(image.valid(x,y),f'Cell not visible: {row},{col}, {rect}, {image.size()}')
                        if item.data(Qt.ItemDataRole.UserRole)=='match' and theme==BLACK:
                            expected='#252830'  # match text uses the table surface
                        self.assertEqual(image.pixelColor(x,y).name(),expected,f'row={row}, col={col}')
                    for theme in THEMES:
                        dark=is_dark(theme)
                        window.theme.setCurrentText(theme)
                        window.navigate(6)
                        window.das_table.clearSelection()
                        qt.processEvents()
                        for row,kind in [(0,'divergence'),(1,'retained')]:
                            for col in range(8):
                                assert_cell(window.das_table,row,col,slate.tint_colors(kind,dark)[1])
                        for col in (4,5):
                            assert_cell(window.das_table,2,col,slate.tint_colors('match',dark)[1])
                            self.assertEqual(window.das_table.item(2,col).foreground().color().name(),'#a9f0bc' if dark else '#075521')
                        window.das_table.selectRow(0)
                        qt.processEvents()
                        assert_cell(window.das_table,0,0,slate.tint_colors('divergence',dark)[1])
                        # Single-click all six amount columns, including negative and zero.
                        for col in range(1,7):
                            item=window.das_table.item(0,col)
                            window.das_table.scrollToItem(item)
                            qt.processEvents()
                            QTest.mouseClick(window.das_table.viewport(),Qt.MouseButton.LeftButton,pos=window.das_table.visualItemRect(item).center())
                            self.assertNotIn('R$',item.text())
                            self.assertEqual(qt.clipboard().text(),item.text())
                        self.assertEqual(window.das_table.item(0,1).text(),'1.234,56')
                        self.assertEqual(window.das_table.item(0,3).text(),'0,00')
                        self.assertEqual(window.das_table.item(0,6).text(),'-10,00')
                        window.das_shares.cellClicked.emit(0,1)
                        self.assertEqual(qt.clipboard().text(),'1.25')
                        window.copy_number('—')
                        self.assertEqual(qt.clipboard().text(),'1.25')
                        window.copy_number('6,4555%')
                        self.assertEqual(qt.clipboard().text(),'6,4555%')
                        window.navigate(0)
                        window.table.clearSelection()
                        qt.processEvents()
                        for row,kind in [(0,'retained'),(1,'cancelled')]:
                            for col in range(7):
                                assert_cell(window.table,row,col,slate.tint_colors(kind,dark)[1])
                        self.assertTrue(window.table.item(2,4).text().startswith('R$'))
                        self.assertEqual(window.table.item(2,3).foreground().color().name(),'#86efac' if dark else '#075521')
                finally:
                    window.close()
                    import backup_ui
                    backup_ui.release(window)
                    window.deleteLater()
                    qt.processEvents()
