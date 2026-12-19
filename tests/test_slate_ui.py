"""Exercise real PySide6 widgets in a temporary, offline Desktop profile."""
import os, tempfile, unittest
from unittest.mock import patch

class SlateTest(unittest.TestCase):
    def test_desktop(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,LOCALAPPDATA=temp,QT_QPA_PLATFORM="offscreen"):
            from PySide6.QtWidgets import QApplication
            from PySide6.QtTest import QTest
            from app import Window
            import json
            qt=QApplication.instance() or QApplication([])
            with patch.object(Window,'check_updates'):
                window=Window()
                try:
                    window.show()
                    self.assertEqual(window.stack.currentIndex(),8)
                    self.assertEqual(window.theme.currentText(),'Claro')
                    self.assertEqual(window.stack.count(),12)
                    for index,button in window.nav.items():
                        button.click()
                        qt.processEvents()
                        self.assertEqual(window.stack.currentIndex(),index)
                        self.assertFalse(button.icon().isNull())
                    window.navigate(6)
                    window.das_metrics['Divergência'].click()
                    self.assertEqual(window.das_filter.currentText(),'Divergência')
                    window.night.click()
                    window.compact.click()
                    window.toggle_sidebar()
                    QTest.qWait(260)
                    self.assertEqual(window.sidebar.width(),64)
                    self.assertEqual(json.loads(window.appearance.read_text(encoding='utf-8'))['theme'],'Escuro')
                    self.assertEqual(window.density.currentText(),'Confortável')
                    self.assertFalse(window.grab().isNull())
                    window.toggle_sidebar()
                    QTest.qWait(240)
                    self.assertGreater(window.sidebar.width(),64)
                finally:
                    window.close()
                    window.deleteLater()
                    qt.processEvents()

