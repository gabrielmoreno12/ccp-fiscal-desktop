"""Wait ceilings for monitor.sqlite3. Synthetic data only."""
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import bridge_control
import bridge_monitor as monitor


class MonitorWaitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        with closing(monitor.connect()) as db:
            db.execute('SELECT 1')
        self.path = bridge_control.root() / 'monitor.sqlite3'

    def hold_exclusive(self):
        holder = sqlite3.connect(self.path, timeout=0)
        holder.execute('BEGIN EXCLUSIVE')
        self.addCleanup(holder.close)
        return holder

    def test_production_ceilings_stay_bounded(self):
        self.assertEqual(monitor.DEFAULT_MAX_WAIT, 10.0)
        self.assertEqual(monitor.UI_MAX_WAIT, 2.0)
        self.assertLessEqual(monitor.DEFAULT_MAX_WAIT, 10.0)
        self.assertLessEqual(monitor.UI_MAX_WAIT, 2.0)

    def test_persistent_lock_respects_default_deadline(self):
        self.hold_exclusive()
        started = time.monotonic()
        with patch.object(monitor, 'DEFAULT_MAX_WAIT', 0.4):
            with self.assertRaises(sqlite3.OperationalError) as raised:
                monitor.connect()
        elapsed = time.monotonic() - started
        self.assertTrue(monitor.is_busy(raised.exception))
        self.assertLessEqual(elapsed, 1.2)
        self.assertGreaterEqual(elapsed, 0.25)

    def test_ui_poll_skips_when_locked(self):
        from PySide6.QtWidgets import QApplication
        from app import Window
        qt = QApplication.instance() or QApplication([])
        with patch.object(Window, 'check_updates'), patch.object(Window, 'start_batch'), patch.object(Window, 'start'), patch.object(Window, 'start_sat'), patch('slate_ui.refresh'):
            window = Window()
            self.addCleanup(window.close)
            window.das_button.setEnabled(True)
            window.last_notes = {'keep': True}
            self.hold_exclusive()
            started = time.monotonic()
            with patch.object(monitor, 'UI_MAX_WAIT', 0.35):
                window.sync_states()
            elapsed = time.monotonic() - started
            self.assertLessEqual(elapsed, 1.2)
            self.assertEqual(window.last_notes, {'keep': True})
            self.assertIn('Monitor ocupado', window.log.toPlainText())

    def test_sync_keeps_table_when_reclassify_hits_lock(self):
        from PySide6.QtWidgets import QApplication
        from app import Window
        qt = QApplication.instance() or QApplication([])
        report = (
            'CNPJ: 12345678000199\nCompetência: 11/2026\n'
            'Receita Domínio: 100\nReceita NFS-e: 100\nDiferença receita: 0\n'
            'DAS Domínio: 10\nDAS calculado: 10\nDiferença DAS: 0'
        )
        changed = {'12345678000199|11/2026': {'label': '', 'state': 'Pendente'}}
        with patch.object(Window, 'check_updates'), patch.object(Window, 'start_batch'), patch.object(Window, 'start'), patch.object(Window, 'start_sat'), patch('slate_ui.refresh'), patch('bridge_job.eligible', side_effect=ValueError('Teste')):
            window = Window()
            self.addCleanup(window.close)
            window.das_button.setEnabled(True)
            window.add_das_row(report, 'Empresa teste', notes={})
            previous_notes = dict(window.last_notes)
            previous_rows = list(window.das_rows)
            previous_count = window.das_table.rowCount()
            self.assertGreaterEqual(previous_count, 1)
            calls = {'n': 0}

            def annotations_then_lock(*_args, **_kwargs):
                calls['n'] += 1
                if calls['n'] == 1:
                    return changed
                raise sqlite3.OperationalError('database is locked')

            with patch.object(monitor, 'annotations', side_effect=annotations_then_lock):
                try:
                    window.sync_states()
                except sqlite3.OperationalError as exc:
                    if not monitor.is_busy(exc):
                        raise
            self.assertEqual(window.das_table.rowCount(), previous_count)
            self.assertEqual(window.das_rows, previous_rows)
            self.assertEqual(window.last_notes, previous_notes)
            self.assertIn('Monitor ocupado', window.log.toPlainText())

    def test_transient_lock_succeeds_because_of_retry(self):
        ready = threading.Event()
        released = threading.Event()

        def hold_then_release():
            holder = sqlite3.connect(self.path, timeout=0)
            try:
                holder.execute('BEGIN EXCLUSIVE')
                ready.set()
                time.sleep(0.2)
                holder.rollback()
            finally:
                holder.close()
                released.set()

        worker = threading.Thread(target=hold_then_release, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.assertTrue(ready.wait(1))
        original = monitor._apply_busy_timeout
        calls = {'n': 0}

        def short_until_release(db, deadline):
            calls['n'] += 1
            if not released.is_set():
                db.execute('PRAGMA busy_timeout=1')
                return
            original(db, deadline)

        started = time.monotonic()
        with patch.object(monitor, '_apply_busy_timeout', short_until_release):
            with closing(monitor.connect(max_wait=1.0)) as db:
                db.execute('SELECT 1')
        elapsed = time.monotonic() - started
        self.assertTrue(released.wait(1))
        self.assertGreaterEqual(calls['n'], 2)
        self.assertLessEqual(elapsed, 1.3)
