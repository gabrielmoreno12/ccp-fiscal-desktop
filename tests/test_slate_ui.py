"""Exercise real PySide6 widgets in a temporary, offline Desktop profile."""
import os, tempfile, unittest
from unittest.mock import patch

class SlateTest(unittest.TestCase):
    def test_desktop(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,LOCALAPPDATA=temp,QT_QPA_PLATFORM="offscreen"):
            from PySide6.QtWidgets import QApplication,QMessageBox
            from PySide6.QtTest import QTest
            from app import Window
            from xp_style import LUNA,BLACK
            import backup_ui
            import json
            qt=QApplication.instance() or QApplication([])
            with patch.object(Window,'check_updates'), \
                 patch.object(QMessageBox,'information',return_value=QMessageBox.StandardButton.Ok), \
                 patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes), \
                 patch.object(QMessageBox,'warning',return_value=QMessageBox.StandardButton.Ok), \
                 patch('backup_ui.confirm_close',return_value='wait'):
                window=Window()
                try:
                    window.show()
                    self.assertEqual(window.stack.currentIndex(),8)
                    self.assertEqual(window.theme.currentText(),LUNA)
                    self.assertEqual(window.stack.count(),18)
                    for index,button in window.nav.items():
                        button.click()
                        qt.processEvents()
                        self.assertEqual(window.stack.currentIndex(),index)
                        self.assertFalse(button.icon().isNull())
                    # The old fade mixed pixels even when currentIndex was correct.
                    window.resize(1640,854)
                    window.size.setCurrentText('11')
                    for theme in (BLACK,LUNA):
                        window.theme.setCurrentText(theme)
                        for target in (0,1,0,4,3,6,7,13,10,14,15,6,7,1):
                            window.nav[target].click()
                            qt.processEvents()
                            stack=window.stack
                            visible=[i for i in range(stack.count()) if stack.widget(i).isVisible()]
                            self.assertEqual(visible,[target])
                            self.assertIsNone(stack.graphicsEffect())
                            self.assertTrue(stack.currentWidget().autoFillBackground())
                            image=stack.grab().toImage()
                            self.assertEqual(image.pixelColor(3,3).name(),
                                             '#1e2025' if theme==BLACK else '#ece9d8')
                        # Initial render must match the settled render even in the
                        # first 145 ms where the previous animation was active.
                        QTest.qWait(190)
                        self.assertEqual(image,stack.grab().toImage())
                    window.navigate(6)
                    window.das_metrics['Divergência'].click()
                    self.assertEqual(window.das_filter.currentText(),'Divergência')
                    window.night.click()
                    window.compact.click()
                    window.toggle_sidebar()
                    for _ in range(60):
                        if window.sidebar.width()==64:break
                        QTest.qWait(50)
                    self.assertEqual(window.sidebar.width(),64)
                    self.assertEqual(json.loads(window.appearance.read_text(encoding='utf-8'))['theme'],BLACK)
                    self.assertEqual(window.density.currentText(),'Confortável')
                    self.assertFalse(window.grab().isNull())
                    window.toggle_sidebar()
                    for _ in range(60):
                        if window.sidebar.width()==window.sidebar_expanded_width:break
                        QTest.qWait(50)
                    self.assertEqual(window.sidebar.width(),window.sidebar_expanded_width)
                finally:
                    window.close()
                    backup_ui.release(window)
                    window.deleteLater()
                    qt.processEvents()

