"""Real offscreen Desktop, disposable profile and no live fiscal requests."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch


class XPTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=tmp, QT_QPA_PLATFORM='offscreen'))
        from PySide6.QtWidgets import QApplication
        from app import Window
        self.qt = QApplication.instance() or QApplication([])
        self.qt.setStyle('Fusion')
        for name in ('check_updates','start_batch','start','start_sat'):
            self.enterContext(patch.object(Window, name))
        self.enterContext(patch('slate_ui.refresh'))
        self.w = self.open_window()

    def open_window(self):
        from app import Window
        w = Window()
        w.resize(1460,870)
        w.show()
        self.qt.processEvents()
        return w

    def close_window(self):
        self.w.close()
        from PySide6.QtCore import QEvent
        self.w.deleteLater()
        self.qt.sendPostedEvents(self.w, QEvent.Type.DeferredDelete)

    def tearDown(self):
        self.close_window()

    def test_all_pages_and_palette(self):
        from xp_style import BLACK, LUNA
        w = self.w
        self.assertEqual([w.theme.itemText(i) for i in range(w.theme.count())],
                         ['Claro','Escuro',LUNA,BLACK])
        for theme, background in [(BLACK,'#1e2025'),(LUNA,'#ece9d8')]:
            w.theme.setCurrentText(theme)
            self.assertTrue(w.xp_bar.isVisible())
            self.assertEqual(w.xp_bar.theme.currentText(),theme)
            for i, button in w.nav.items():
                button.click()
                self.qt.processEvents()
                self.assertEqual(w.stack.currentIndex(),i)
                self.assertEqual(w.xp_bar.location.text(),w.nav_names[i])
                self.assertFalse(button.icon().isNull())
                self.assertEqual(w.stack.grab().toImage().pixelColor(3,3).name(),background)
            w.navigate(3)
            self.qt.processEvents()
            self.assertEqual(w.batch_console.viewport().grab().toImage().pixelColor(3,3).name(),'#0c0c0c')
            self.assertGreater(w.batch_panel.console.x(),w.batch_panel.inputs.x())
        w.start_batch.assert_not_called()
        w.start.assert_not_called()
        w.start_sat.assert_not_called()

    def test_appearance_persistence_and_shortcuts(self):
        from PySide6.QtCore import Qt, QPoint, QPointF
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import QToolBar
        from xp_style import LUNA, BLACK
        w = self.w
        w.theme.setCurrentText(LUNA)
        w.xp_bar.theme.activated.emit(w.theme.findText(BLACK))
        w.xp_bar.density.activated.emit(1)
        w.navigate(3)
        w.batch_input.setPlainText('00.000.000/0000-00')
        w.batch_progress.setRange(0,5)
        w.batch_update('00.000.000/0000-00','Falha — diagnóstico',None,2)
        w.batch_table.selectRow(0)
        for name in ('Escuro',LUNA,'Claro',BLACK):
            w.theme.setCurrentText(name)
            self.qt.processEvents()
            self.assertTrue(w.batch_go.isVisible())
            self.assertEqual(w.batch_input.toPlainText(),'00.000.000/0000-00')
            self.assertEqual(w.batch_table.item(0,2).text(),'Falha — diagnóstico')
            self.assertTrue(w.batch_table.item(0,2).isSelected())
            self.assertEqual(w.batch_progress.value(),2)
        self.assertIn('40%',w.batch_panel.progress.text())
        image = w.batch_progress.grab().toImage()
        y = image.height()//2
        green = [image.pixelColor(x,y).green()>160 for x in range(image.width())]
        self.assertGreater(sum(green),image.width()//5)
        self.assertFalse(any(green[image.width()//2:]))
        self.assertGreater(sum(a and not b for a,b in zip(green,green[1:])),5)
        toolbar = w.xp_bar.findChild(QToolBar)
        group = w.groups[1]
        group.toggle.click()
        self.assertTrue(w.nav[3].isHidden())
        next(action for action in toolbar.actions() if action.text()=='Lote').trigger()
        self.assertFalse(w.nav[3].isHidden())
        group.toggle.click()
        w.toggle_sidebar()
        self.assertFalse(w.nav[3].isHidden())
        w.toggle_sidebar()
        self.assertTrue(w.nav[3].isHidden())
        w.navigate(3)
        wheel = QWheelEvent(QPointF(),QPointF(),QPoint(),QPoint(0,120),
                            Qt.MouseButton.NoButton,Qt.KeyboardModifier.ControlModifier,
                            Qt.ScrollPhase.ScrollUpdate,False)
        self.qt.sendEvent(w.batch_input.viewport(),wheel)
        self.assertEqual(w.size.currentText(),'11')
        self.assertEqual(json.loads(w.appearance.read_text(encoding='utf-8'))['theme'],BLACK)
        self.close_window()
        self.w = w = self.open_window()
        self.assertEqual(w.theme.currentText(),BLACK)
        self.assertEqual(w.density.currentText(),'Confortável')
        self.assertEqual(w.size.currentText(),'11')
        w.theme.setCurrentText('Claro')
        self.assertTrue(w.slate_bar.isVisible())
        self.assertTrue(w.xp_bar.isHidden())
        self.assertTrue(all(not button.isHidden() for button in w.nav.values()))
        w.night.click()
        self.assertEqual(w.theme.currentText(),'Escuro')

    def test_late_history_never_resets_monthly_panel(self):
        import slate_ui
        w = self.w
        w.navigate(13)
        slate_ui.refresh.reset_mock()
        w.incoming.put((8,[],None))
        slate_ui.consume(w)
        slate_ui.refresh.assert_not_called()
        w.navigate(9)
        slate_ui.refresh.reset_mock()
        w.incoming.put((8,[],None))
        slate_ui.consume(w)
        slate_ui.refresh.assert_called_once_with(w)

    def test_existing_sat_rows_and_status(self):
        from xp_style import BLACK, LUNA
        w = self.w
        row = ('Saídas','1'*44,'1','01/11/2026','Exemplo','5102',100,0,100)
        w.q.put(('sat_done',True,('118',0,[(row,'CANCELADA')])))
        w.poll()
        for theme, expected in [(BLACK,'#492b35'),(LUNA,'#fde8e8')]:
            w.theme.setCurrentText(theme)
            self.assertEqual(w.sat_tables['Saídas'].item(0,0).background().color().name(),expected)
            self.assertFalse(w.sat_tables['Saídas'].cellWidget(0,7).icon().isNull())
            w.statusBar().showMessage('Zoom')
            w.statusBar().clearMessage()
            self.qt.processEvents()
            self.assertTrue(w.xp_bar.status.isVisible())
            self.assertIn('não configurado',w.xp_bar.status.text())
