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

    def _arm_thread(self, target):
        thread = threading.Thread(target=target, daemon=False)
        self.window.backup_running = True
        self.window.backup_thread = thread
        self.window.backup_cancel = threading.Event()
        thread.start()
        return thread

    def test_close_offers_cancel_on_first_notice(self):
        from PySide6.QtWidgets import QMessageBox
        started = threading.Event()
        release = threading.Event()
        notices = []

        def slow():
            started.set()
            release.wait(5)

        thread = self._arm_thread(slow)
        self.assertTrue(started.wait(1))

        def confirm(parent):
            notices.append('confirm')
            return 'cancel'

        def warning(*args, **kwargs):
            notices.append(args[2] if len(args) > 2 else kwargs.get('text', ''))
            return QMessageBox.StandardButton.Ok

        with patch('backup_ui.confirm_close', side_effect=confirm), \
             patch.object(QMessageBox, 'warning', side_effect=warning), \
             patch('backup_ui.CLOSE_WAIT', 5.0), \
             patch('backup_ui.CANCEL_WAIT', 0.2):
            closed = self.window.close()
        self.assertEqual(notices[0], 'confirm')
        self.assertTrue(self.window.backup_cancel.is_set())
        self.assertTrue(closed)
        release.set()
        thread.join(2)

    def test_close_honest_message_when_thread_still_alive(self):
        from PySide6.QtWidgets import QMessageBox
        started = threading.Event()
        release = threading.Event()
        warnings = []

        def slow():
            started.set()
            release.wait(5)

        thread = self._arm_thread(slow)
        self.assertTrue(started.wait(1))
        with patch('backup_ui.confirm_close', return_value='cancel'), \
             patch.object(QMessageBox, 'warning', side_effect=lambda *a, **k: warnings.append(a[2]) or QMessageBox.StandardButton.Ok), \
             patch('backup_ui.CANCEL_WAIT', 0.2):
            self.assertTrue(self.window.close())
        self.assertTrue(thread.is_alive())
        self.assertTrue(warnings)
        self.assertIn('ainda está sendo interrompido', warnings[0])
        self.assertIn('próxima inicialização', warnings[0])
        self.assertNotIn('Nenhum arquivo parcial ficou', warnings[0])
        release.set()
        thread.join(2)

    def test_close_claims_no_partial_only_after_join(self):
        from PySide6.QtWidgets import QMessageBox
        started = threading.Event()
        warnings = []

        def brief():
            started.set()
            self.window.backup_cancel.wait(2)

        thread = self._arm_thread(brief)
        self.assertTrue(started.wait(1))
        with patch('backup_ui.confirm_close', return_value='cancel'), \
             patch.object(QMessageBox, 'warning', side_effect=lambda *a, **k: warnings.append(a[2]) or QMessageBox.StandardButton.Ok), \
             patch('backup_ui.CANCEL_WAIT', 2.0):
            self.assertTrue(self.window.close())
        self.assertFalse(thread.is_alive())
        self.assertTrue(warnings)
        self.assertIn('Nenhum arquivo parcial ficou', warnings[0])

    def test_close_waits_until_backup_thread_finishes(self):
        from PySide6.QtWidgets import QMessageBox
        finished = threading.Event()

        def brief():
            time.sleep(0.25)
            finished.set()

        thread = self._arm_thread(brief)
        with patch('backup_ui.confirm_close', return_value='wait'), \
             patch.object(QMessageBox, 'warning') as warning, \
             patch('backup_ui.CLOSE_WAIT', 2.0), \
             patch('backup_ui.CANCEL_WAIT', 0.2):
            self.assertTrue(self.window.close())
        self.assertTrue(finished.is_set())
        self.assertFalse(thread.is_alive())
        warning.assert_not_called()

    def test_backup_thread_is_not_daemon_and_joinable(self):
        import backup_ui
        started = threading.Event()
        release = threading.Event()

        def slow(*_args, **_kwargs):
            started.set()
            release.wait(3)

        with patch('fiscal_backup.daily', side_effect=slow):
            self.window.daily_timer.timeout.emit()
            self.qt.processEvents()
            self.assertTrue(started.wait(1))
            thread = self.window.backup_thread
            self.assertIsNotNone(thread)
            self.assertFalse(thread.daemon)
            self.assertTrue(thread.is_alive())
            release.set()
            thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertTrue(backup_ui.join_backup(self.window, 0.1))


class BackupOrphanAndFsyncTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=temp.name, QT_QPA_PLATFORM='offscreen')
        env.start()
        self.addCleanup(env.stop)
        self.base = bridge_control.root().parent
        bridge_monitor.event('sample')
        self.root = backup.folder(self.base)
        self.root.mkdir(parents=True, exist_ok=True)

    def test_cleanup_removes_old_temps_and_keeps_final_and_recent(self):
        final = backup.snapshot(self.base)
        old = self.root / '.diario-20260101-120000-aaaaaaaa.tmp'
        recent = self.root / '.manual-20261231-120000-bbbbbbbb.tmp'
        legacy = self.root / '.criando-abcdef'
        other = self.root / '.diario-bad.tmp'
        for path in (old, recent, legacy, other):
            path.mkdir()
        stale = time.time() - 7200
        os.utime(old, (stale, stale))
        os.utime(legacy, (stale, stale))
        removed = backup.cleanup_orphans(self.base)
        self.assertCountEqual(removed, [old.name, legacy.name])
        self.assertFalse(old.exists())
        self.assertFalse(legacy.exists())
        self.assertTrue(recent.exists())
        self.assertTrue(other.exists())
        self.assertTrue(final.exists())
        self.assertIn(backup.LEDGER, backup.verify(final))

    def test_fsync_uses_writable_handle_and_logs_failure(self):
        modes = []
        original = Path.open

        def tracking_open(path, mode='r', *args, **kwargs):
            modes.append(mode)
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, 'open', tracking_open):
            backup.snapshot(self.base)
        self.assertIn('r+b', modes)

        with patch('fiscal_backup.os.fsync', side_effect=OSError('sync failed')):
            with self.assertLogs('ccp.fiscal_backup', level='WARNING') as captured:
                with self.assertRaises(OSError):
                    backup.snapshot(self.base)
        self.assertTrue(any('Falha ao sincronizar arquivo de backup' in line for line in captured.output))
        leftovers = [p for p in self.root.iterdir() if p.name.startswith('.')]
        finals = [p for p in self.root.iterdir() if not p.name.startswith('.') and (p / backup.MANIFEST).is_file()]
        self.assertEqual(leftovers, [])
        self.assertEqual(len(finals), 1)
