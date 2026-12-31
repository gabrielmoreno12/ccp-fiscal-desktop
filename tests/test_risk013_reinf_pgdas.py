"""RISK-013: leftover Reinf PDF requests must not block PGDAS.

Must fail on develop/bridge-estabilidade-012 (5b3f7d83) before the fix.
Clock is injected so NTFS timestamp skew cannot flake expiry checks.
"""
from pathlib import Path
import importlib.util
import json
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from bridge_control import root, write
from reinf_api.bridge_pdf import CAPABILITY_TIMEOUT, DEFAULT_PDF_TIMEOUT, FileBridge

SPEC = importlib.util.spec_from_file_location(
    'native_risk013', Path(__file__).resolve().parents[1] / 'chrome-bridge' / 'native_host.py')
native = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(native)

TOKEN = 'a' * 32
OTHER = 'b' * 32
KEEP = {
    'request.json': {'id': 'c' * 32, 'action': 'ping'},
    'job.json': {'id': 'd' * 32, 'mode': 'pgdas-v2'},
    'response.json': {'id': 'c' * 32},
}


class Clock:
    def __init__(self, start=1_700_000_000.0):
        self.now = float(start)

    def time(self):
        return self.now

    def advance(self, seconds):
        self.now += float(seconds)


class Risk013HostDesktopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, LOCALAPPDATA=self.tmp.name)
        self.env.start()
        self.addCleanup(self.env.stop)
        Path(self.tmp.name, 'CCP-NFSe').mkdir()
        self.clock = Clock()

    def _write_keep(self):
        folder = root()
        for name, payload in KEEP.items():
            write(folder / name, payload)
        return folder

    def test_host_marks_capability_done_when_writing_result(self):
        write(root() / 'reinf-pdf-capability.json', {
            'id': TOKEN, 'done': False, 'created': self.clock.time(),
            'timeout': CAPABILITY_TIMEOUT,
        })
        native.handle({
            'action': 'reinf-pdf-capability-result',
            'result': {'id': TOKEN, 'ok': True, 'protocol': 12, 'reinfPdf': True, 'version': '0.13.1'},
        })
        request_path = root() / 'reinf-pdf-capability.json'
        self.assertTrue(request_path.exists())
        request = json.loads(request_path.read_text(encoding='utf-8'))
        self.assertTrue(request.get('done') is True and request.get('id') == TOKEN)
        self.assertEqual(request.get('answered'), TOKEN)
        polled = native.handle({'action': 'reinf-pdf-capability-poll'})
        self.assertIsNone(polled.get('request'))
        result = json.loads((root() / 'reinf-pdf-capability-result.json').read_text(encoding='utf-8'))
        self.assertEqual(result['id'], TOKEN)

    def test_host_marks_job_done_when_writing_result(self):
        write(root() / 'reinf-pdf-job.json', {
            'id': TOKEN, 'done': False, 'created': self.clock.time(),
            'timeout': DEFAULT_PDF_TIMEOUT, 'cnpj': '00000000000191',
            'period': '11/2026', 'recibo': '10000-03-2099-2612-10000',
        })
        native.handle({
            'action': 'reinf-pdf-result',
            'result': {'id': TOKEN, 'ok': False, 'error': 'relatório indisponível'},
        })
        job_path = root() / 'reinf-pdf-job.json'
        self.assertTrue(job_path.exists())
        job = json.loads(job_path.read_text(encoding='utf-8'))
        self.assertTrue(job.get('done') is True and job.get('id') == TOKEN)
        self.assertEqual(job.get('answered'), TOKEN)
        self.assertIsNone(native.handle({'action': 'reinf-pdf-poll'}).get('job'))

    def test_host_hides_answered_and_expired_capability(self):
        write(root() / 'reinf-pdf-capability.json', {
            'id': TOKEN, 'done': True, 'created': self.clock.time(),
            'timeout': CAPABILITY_TIMEOUT,
        })
        with patch.object(native, 'time', self.clock, create=True), \
                patch('time.time', self.clock.time):
            self.assertIsNone(native.handle({'action': 'reinf-pdf-capability-poll'}).get('request'))

        write(root() / 'reinf-pdf-capability.json', {
            'id': OTHER, 'done': False, 'created': self.clock.time(),
            'timeout': CAPABILITY_TIMEOUT,
        })
        write(root() / 'reinf-pdf-capability-result.json', {
            'id': OTHER, 'ok': True, 'reinfPdf': True,
        })
        with patch.object(native, 'time', self.clock, create=True), \
                patch('time.time', self.clock.time):
            self.assertIsNone(native.handle({'action': 'reinf-pdf-capability-poll'}).get('request'))

        write(root() / 'reinf-pdf-capability.json', {
            'id': TOKEN, 'done': False, 'created': self.clock.time(),
            'timeout': CAPABILITY_TIMEOUT,
        })
        (root() / 'reinf-pdf-capability-result.json').unlink(missing_ok=True)
        # NTFS can report mtime slightly ahead of time.time(); expiry uses the
        # request timestamp plus injected clock, with a 2s skew window.
        self.clock.advance(CAPABILITY_TIMEOUT + 2.5)
        with patch.object(native, 'time', self.clock, create=True), \
                patch('time.time', self.clock.time):
            self.assertIsNone(native.handle({'action': 'reinf-pdf-capability-poll'}).get('request'))

        self.clock.now = 1_700_000_000.0
        write(root() / 'reinf-pdf-capability.json', {
            'id': TOKEN, 'done': False, 'created': self.clock.time() + 1.5,
            'timeout': CAPABILITY_TIMEOUT,
        })
        with patch.object(native, 'time', self.clock, create=True), \
                patch('time.time', self.clock.time):
            request = native.handle({'action': 'reinf-pdf-capability-poll'}).get('request')
        self.assertIsNotNone(request)
        self.assertEqual(request['id'], TOKEN)

    def test_desktop_deletes_capability_request_after_probe_and_timeout(self):
        def host():
            path = root() / 'reinf-pdf-capability.json'
            for _ in range(50):
                if path.exists():
                    req = json.loads(path.read_text(encoding='utf-8'))
                    write(root() / 'reinf-pdf-capability-result.json', {
                        'id': req['id'], 'ok': True, 'protocol': 12,
                        'reinfPdf': True, 'version': '0.13.1',
                    })
                    return
                time.sleep(0.05)

        thread = threading.Thread(target=host)
        thread.start()
        result = FileBridge(capability_timeout=5).probe_reinf_pdf()
        thread.join(2)
        self.assertTrue(result.get('reinfPdf'))
        self.assertFalse((root() / 'reinf-pdf-capability.json').exists())

        with self.assertRaises(TimeoutError):
            FileBridge(timeout=0.3).fetch_reinf_pdf({
                'cnpj': '00000000000191', 'competencia': '2026-11',
                'recibo': '10000-03-2099-2612-10000',
            })
        self.assertFalse((root() / 'reinf-pdf-job.json').exists())

        bridge = FileBridge(capability_timeout=0.3)
        payload = bridge.probe_reinf_pdf()
        self.assertFalse(payload.get('ok'))
        self.assertFalse((root() / 'reinf-pdf-capability.json').exists())

    def test_desktop_deletes_job_request_after_success(self):
        def host():
            job_path = root() / 'reinf-pdf-job.json'
            for _ in range(50):
                if job_path.exists():
                    job = json.loads(job_path.read_text(encoding='utf-8'))
                    write(root() / 'reinf-pdf-result.json', {
                        'id': job['id'], 'ok': False, 'error': 'relatório indisponível',
                    })
                    return
                time.sleep(0.05)

        thread = threading.Thread(target=host)
        thread.start()
        result = FileBridge(timeout=5).fetch_reinf_pdf({
            'cnpj': '00000000000191', 'competencia': '2026-11',
            'recibo': '10000-03-2099-2612-10000',
        })
        thread.join(2)
        self.assertEqual(result.get('error'), 'relatório indisponível')
        self.assertFalse((root() / 'reinf-pdf-job.json').exists())

    def test_startup_cleanup_removes_only_reinf_orphans(self):
        folder = self._write_keep()
        write(folder / 'reinf-pdf-capability.json', {'id': TOKEN, 'done': False})
        write(folder / 'reinf-pdf-capability-result.json', {'id': TOKEN, 'ok': True})
        write(folder / 'reinf-pdf-job.json', {'id': OTHER, 'done': False})
        write(folder / 'reinf-pdf-result.json', {'id': OTHER, 'ok': False})
        (folder / 'reinf-pdf-deadbeef.pdf').write_bytes(b'%PDF-keep')
        from reinf_api.bridge_pdf import cleanup_reinf_orphans
        removed = cleanup_reinf_orphans(folder)
        self.assertGreaterEqual(removed, 4)
        for name in (
            'reinf-pdf-capability.json', 'reinf-pdf-capability-result.json',
            'reinf-pdf-job.json', 'reinf-pdf-result.json',
        ):
            self.assertFalse((folder / name).exists(), name)
        for name in KEEP:
            self.assertTrue((folder / name).exists(), name)
        self.assertTrue((folder / 'reinf-pdf-deadbeef.pdf').exists())

    def test_native_host_startup_cleans_reinf_orphans_only(self):
        folder = self._write_keep()
        write(folder / 'reinf-pdf-capability.json', {'id': TOKEN, 'done': False})
        write(folder / 'reinf-pdf-job.json', {'id': OTHER, 'done': False})
        native.cleanup_reinf_on_startup()
        self.assertFalse((folder / 'reinf-pdf-capability.json').exists())
        self.assertFalse((folder / 'reinf-pdf-job.json').exists())
        for name in KEEP:
            self.assertTrue((folder / name).exists(), name)

    def test_cleanup_preserves_fresh_reinf_job_during_reload(self):
        folder = self._write_keep()
        write(folder / 'reinf-pdf-job.json', {
            'id': TOKEN, 'done': False, 'created': self.clock.time(),
            'timeout': 150, 'cnpj': '00000000000191',
        })
        write(folder / 'reinf-pdf-capability.json', {
            'id': OTHER, 'done': False, 'created': self.clock.time() - 200,
            'timeout': 8,
        })
        native.cleanup_reinf_on_startup(folder, now=self.clock.time())
        self.assertTrue((folder / 'reinf-pdf-job.json').exists())
        self.assertFalse((folder / 'reinf-pdf-capability.json').exists())
        from reinf_api.bridge_pdf import cleanup_reinf_orphans
        cleanup_reinf_orphans(folder, clock=self.clock.time)
        self.assertTrue((folder / 'reinf-pdf-job.json').exists())
        for name in KEEP:
            self.assertTrue((folder / name).exists(), name)

    def test_pgdas_command_poll_still_served_with_pending_capability_file(self):
        write(root() / 'reinf-pdf-capability.json', {
            'id': TOKEN, 'done': False, 'created': time.time(),
            'timeout': CAPABILITY_TIMEOUT,
        })
        token = __import__('bridge_control').request('ping')
        polled = native.handle({'action': 'poll'})
        self.assertEqual(polled.get('command'), 'ping')
        self.assertEqual(polled.get('id'), token)
