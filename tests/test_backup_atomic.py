"""Atomic backup publication and close-time wait. Synthetic data only."""
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import bridge_control
import bridge_monitor
import fiscal_backup as backup


class BackupAtomicTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=temp.name, QT_QPA_PLATFORM='offscreen')
        env.start()
        self.addCleanup(env.stop)
        self.base = bridge_control.root().parent
        bridge_monitor.event('sample')
        self.root = backup.folder(self.base)

    def published(self):
        if not self.root.exists():
            return []
        return [p for p in self.root.iterdir()
                if p.is_dir() and not p.name.startswith('.') and (p / backup.MANIFEST).is_file()]

    def leftovers(self):
        if not self.root.exists():
            return []
        return [p for p in self.root.iterdir() if p.name.startswith('.') or p.name.endswith('.tmp')]

    def test_failed_snapshot_leaves_no_partial_final(self):
        original = (bridge_control.root() / backup.MONITOR).read_bytes()
        seen = []

        def boom(src, dst, *args, **kwargs):
            Path(dst).write_bytes(b'partial-backup')
            seen.append(Path(dst))
            raise OSError('simulated backup interrupt')

        with patch.object(backup, 'database_copy', side_effect=boom):
            with self.assertRaises(OSError):
                backup.snapshot(self.base)
        self.assertEqual(self.published(), [])
        self.assertEqual(self.leftovers(), [])
        self.assertTrue(seen)
        dest_dir = seen[0].parent
        self.assertEqual(dest_dir.parent, self.root)
        self.assertTrue(dest_dir.name.startswith('.'))
        self.assertEqual((bridge_control.root() / backup.MONITOR).read_bytes(), original)
        self.assertFalse(any(p.exists() for p in seen))

    def test_success_publishes_verified_copy_via_replace(self):
        calls = []
        real_replace = os.replace

        def tracking_replace(src, dst, *args, **kwargs):
            calls.append((Path(src), Path(dst)))
            return real_replace(src, dst, *args, **kwargs)

        with patch('fiscal_backup.os.replace', side_effect=tracking_replace):
            final = backup.snapshot(self.base)
        self.assertTrue(final.is_dir())
        self.assertIn(backup.MONITOR, backup.verify(final))
        self.assertEqual(self.leftovers(), [])
        self.assertTrue(calls, 'a publicação precisa usar os.replace no mesmo diretório')
        src, dst = calls[-1]
        self.assertEqual(src.parent, dst.parent)
        self.assertEqual(dst, final)
        self.assertTrue(src.name.startswith('.'))
        self.assertFalse(src.exists())

    def test_cancel_during_snapshot_removes_temp_and_keeps_final_absent(self):
        cancel = threading.Event()
        started = threading.Event()

        def slow_copy(src, dst, *args, **kwargs):
            Path(dst).write_bytes(b'partial-backup')
            started.set()
            cancel.wait(2)
            raise backup.BackupCancelled('Backup cancelado')

        with patch.object(backup, 'database_copy', side_effect=slow_copy):
            worker = threading.Thread(target=lambda: self._snapshot_cancelled(cancel))
            worker.start()
            self.assertTrue(started.wait(2))
            cancel.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(self.published(), [])
        self.assertEqual(self.leftovers(), [])
        self.assertFalse(any(p.name.startswith('manual-') or p.name.startswith('diario-') for p in self.root.iterdir()) if self.root.exists() else False)

    def _snapshot_cancelled(self, cancel):
        try:
            backup.snapshot(self.base, cancel=cancel)
        except backup.BackupCancelled:
            return
        raise AssertionError('snapshot deveria cancelar')


class CloseBackupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=temp.name, QT_QPA_PLATFORM='offscreen')
        env.start()
        self.addCleanup(env.stop)
        from PySide6.QtWidgets import QApplication
        from app import Window
        self.qt = QApplication.instance() or QApplication([])
        self.patches = [
            patch.object(Window, 'check_updates'),
            patch('slate_ui.refresh'),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        self.window = Window()
        self.window.show()
        self.qt.processEvents()
        self.addCleanup(self._close)

    def _close(self):
        thread = getattr(self.window, 'backup_thread', None)
        cancel = getattr(self.window, 'backup_cancel', None)
        if cancel is not None:
            cancel.set()
        if thread is not None and thread.is_alive():
            thread.join(3)
        self.window.backup_running = False
        self.window.close()
        self.window.deleteLater()
        self.qt.processEvents()

    def test_close_waits_for_running_backup_and_warns_if_unfinished(self):
        from PySide6.QtWidgets import QMessageBox
        started = threading.Event()
        release = threading.Event()

        def slow():
            started.set()
            release.wait(5)

        thread = threading.Thread(target=slow, daemon=False)
        self.window.backup_running = True
        self.window.backup_thread = thread
        self.window.backup_cancel = threading.Event()
        thread.start()
        self.assertTrue(started.wait(1))

        notices = []

        def information(*args, **kwargs):
            notices.append(('information', args[1] if len(args) > 1 else kwargs.get('title')))
            return QMessageBox.StandardButton.Ok

        def question(*args, **kwargs):
            notices.append(('question', args[1] if len(args) > 1 else kwargs.get('title')))
            return QMessageBox.StandardButton.Yes

        def warning(*args, **kwargs):
            notices.append(('warning', args[1] if len(args) > 1 else kwargs.get('title'),
                            args[2] if len(args) > 2 else kwargs.get('text', '')))
            return QMessageBox.StandardButton.Ok

        with patch.object(QMessageBox, 'information', side_effect=information), \
             patch.object(QMessageBox, 'question', side_effect=question), \
             patch.object(QMessageBox, 'warning', side_effect=warning), \
             patch('backup_ui.CLOSE_WAIT', 0.2), \
             patch('backup_ui.CANCEL_WAIT', 0.2):
            closed = self.window.close()
        self.assertTrue(any(kind == 'information' and title == 'Backup em andamento' for kind, title, *_ in notices))
        self.assertTrue(self.window.backup_cancel.is_set())
        self.assertTrue(any(kind == 'warning' for kind, *_ in notices))
        warning_text = ' '.join(str(part) for item in notices if item[0] == 'warning' for part in item)
        self.assertIn('não foi concluído', warning_text)
        self.assertIn('parcial', warning_text)
        self.assertTrue(closed)
        release.set()
        thread.join(2)

    def test_close_waits_until_backup_thread_finishes(self):
        from PySide6.QtWidgets import QMessageBox
        finished = threading.Event()

        def brief():
            time.sleep(0.25)
            finished.set()

        thread = threading.Thread(target=brief, daemon=False)
        self.window.backup_running = True
        self.window.backup_thread = thread
        self.window.backup_cancel = threading.Event()
        thread.start()
        with patch.object(QMessageBox, 'information', return_value=QMessageBox.StandardButton.Ok), \
             patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.No), \
             patch.object(QMessageBox, 'warning') as warning, \
             patch('backup_ui.CLOSE_WAIT', 2.0), \
             patch('backup_ui.CANCEL_WAIT', 0.2):
            self.assertTrue(self.window.close())
        self.assertTrue(finished.is_set())
        self.assertFalse(thread.is_alive())
        warning.assert_not_called()
