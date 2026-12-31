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
        from PySide6.QtCore import QEvent
        self.qt.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.qt.processEvents()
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
        import backup_ui
        backup_ui.release(self.w)
        from PySide6.QtCore import QEvent
        self.w.deleteLater()
        self.qt.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.qt.processEvents()

    def tearDown(self):
        self.close_window()

    def test_all_pages_and_palette(self):
        from xp_style import BLACK, LUNA
        w = self.w
        self.assertEqual([w.theme.itemText(i) for i in range(w.theme.count())],
                         [LUNA,BLACK])
        for theme, background in [(BLACK,'#1e2025'),(LUNA,'#ece9d8')]:
            w.theme.setCurrentText(theme)
            self.assertTrue(w.xp_bar.isVisible())
            self.assertFalse(w.xp_bar.toggle_theme.icon().isNull())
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
        w.xp_bar.toggle_theme.click()
        self.assertEqual(w.theme.currentText(),BLACK)
        w.xp_bar.density.activated.emit(1)
        w.navigate(3)
        w.batch_input.setPlainText('00.000.000/0000-00')
        w.batch_progress.setRange(0,5)
        w.batch_update('00.000.000/0000-00','Falha — diagnóstico',None,2)
        w.batch_table.selectRow(0)
        for name in (LUNA,BLACK):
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
        w.xp_bar.toggle_theme.click()
        self.assertEqual(w.theme.currentText(),LUNA)
        self.assertTrue(w.xp_bar.isVisible())
        self.assertTrue(w.slate_bar.isHidden())

    def test_retro_defaults_selection_and_navigation(self):
        from PySide6.QtWidgets import QProgressBar, QComboBox, QAbstractItemView, QTabWidget
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from xp_style import LUNA,BLACK,migrate_theme
        from xp_ui import Progress
        w=self.w
        self.assertEqual([migrate_theme(t) for t in ('Claro','Escuro','?',BLACK)],[LUNA,BLACK,LUNA,BLACK])
        self.assertEqual(w.xp_bar.findChildren(QComboBox),[w.xp_bar.density])
        for bar in w.findChildren(QProgressBar):
            self.assertIsInstance(bar,Progress)
            self.assertEqual(bar.height(),18)
        for table in (w.monthly.table,w.documents.table,w.analytics.table,w.registry_table,w.batch_table,w.das_table):
            self.assertEqual(table.selectionMode(),QAbstractItemView.SelectionMode.ExtendedSelection)
            self.assertEqual(table.selectionBehavior(),QAbstractItemView.SelectionBehavior.SelectRows)
        ctrl=Qt.KeyboardModifier.ControlModifier
        sequence=list(w.nav)
        for i in sequence[1:]+sequence[:1]:
            QTest.keyClick(w,Qt.Key.Key_Tab,ctrl)
            self.qt.processEvents()
            self.assertEqual(w.stack.currentIndex(),i)
        QTest.keyClick(w,Qt.Key.Key_Tab,ctrl|Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(w.stack.currentIndex(),sequence[-1])
        w.navigate(4)
        tabs=w.stack.currentWidget().findChild(QTabWidget)
        QTest.keyClick(tabs,Qt.Key.Key_Tab,ctrl)
        self.assertEqual(w.stack.currentIndex(),3)
        w.start_batch.assert_not_called()

    def test_filtered_selection_red_and_loading(self):
        from PySide6.QtWidgets import QPushButton
        from PySide6.QtGui import QPalette
        from xp_style import BLACK,LUNA,DIVERGENCE
        w=self.w
        w.navigate(13)
        monthly=w.monthly
        monthly.populate([(name,str(i)*14,'1','2','Divergência','0','0','Revisar')
                          for i,name in enumerate(('Alfa','Beta','Gama'))])
        def click(text):
            next(b for b in monthly.findChildren(QPushButton) if b.text()==text).click()
        click('Selecionar todas')
        monthly.search.setText('Beta')
        self.assertEqual([r.row() for r in monthly.table.selectionModel().selectedRows()],[1])
        click('Limpar seleção')
        click('Selecionar todas')
        self.assertEqual([r.row() for r in monthly.table.selectionModel().selectedRows()],[1])
        for theme,bg,fg in [(BLACK,'#51252a','#ffc9c5'),(LUNA,'#b31910','#ffffff')]:
            w.theme.setCurrentText(theme)
            self.qt.processEvents()
            for col in range(monthly.table.columnCount()):
                cell=monthly.table.item(1,col)
                self.assertEqual(cell.background().color().name(),bg)
                self.assertEqual(cell.foreground().color().name(),fg)
        self.assertEqual(monthly.values[3].palette().color(QPalette.ColorRole.WindowText).name(),DIVERGENCE)
        w.navigate(0)
        w.progress.setRange(0,0)
        self.qt.processEvents()
        image=w.progress.grab().toImage()
        self.assertTrue(w.progress.timer.isActive())
        self.assertGreater(image.pixelColor(5,9).green(),image.pixelColor(5,9).red())
        w.navigate(3)
        self.assertFalse(w.progress.timer.isActive())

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
