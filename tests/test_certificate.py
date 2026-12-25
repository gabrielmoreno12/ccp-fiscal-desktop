import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization.pkcs12 import serialize_key_and_certificates
from cryptography.x509.oid import NameOID

import certificate
import credentials
from certificate import (
    ExpiredCertificateError,
    InvalidPasswordError,
    InvalidPfxError,
    available_password,
    checked_pfx,
    format_profile_status,
    clear_status_cache,
    inspect_pfx,
    status_for_certificate,
    validity_level,
)


PASSWORD = 'test-password'


def _synthetic_pfx(path, password, not_before, not_after):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Synthetic test')])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .sign(key, hashes.SHA256())
    )
    encryption = (
        serialization.BestAvailableEncryption(password.encode('utf-8'))
        if password
        else serialization.NoEncryption()
    )
    data = serialize_key_and_certificates(b'test', key, cert, None, encryption)
    Path(path).write_bytes(data)
    return data


class CertificateTests(unittest.TestCase):
    def setUp(self):
        clear_status_cache()
        credentials.clear_password_cache()

    def tearDown(self):
        clear_status_cache()
        credentials.clear_password_cache()

    def test_valid_and_expired(self):
        now = datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.pfx'
            for expired in (False, True):
                _synthetic_pfx(
                    path,
                    PASSWORD,
                    now - timedelta(days=3),
                    now + timedelta(days=-1 if expired else 1),
                )
                if expired:
                    with self.assertRaises(ExpiredCertificateError):
                        checked_pfx(path, PASSWORD)
                else:
                    self.assertEqual(checked_pfx(path, PASSWORD), path.read_bytes())
                    with self.assertRaises(InvalidPasswordError):
                        checked_pfx(path, 'wrong')

    def test_warning_thresholds_and_valid_window(self):
        now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
        before = now - timedelta(days=10)
        cases = (
            (timedelta(days=31), 'valid'),
            (timedelta(days=30), 'warning_30'),
            (timedelta(days=15), 'warning_15'),
            (timedelta(days=7), 'warning_7'),
            (timedelta(days=1), 'warning_7'),
            (timedelta(days=-1), 'expired'),
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'threshold.pfx'
            for delta, expected in cases:
                _synthetic_pfx(path, PASSWORD, before, now + delta)
                info = inspect_pfx(path, PASSWORD, now=now)
                self.assertEqual(info['level'], expected)
                self.assertEqual(validity_level(info['not_valid_before'], info['not_valid_after'], now), expected)
                status = status_for_certificate(path, PASSWORD, now=now)
                self.assertEqual(status['state'], 'ok')
                self.assertEqual(status['level'], expected)
                text = format_profile_status('CCP', status)
                self.assertIn('CCP:', text)
                if expected == 'valid':
                    self.assertIn('válido até', text)
                elif expected == 'expired':
                    self.assertIn('expirado', text)
                else:
                    self.assertIn('aviso ' + expected.split('_')[1] + ' dias', text)

    def test_expired_wrong_password_and_invalid_pfx_are_distinct(self):
        now = datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            expired = Path(tmp) / 'expired.pfx'
            valid = Path(tmp) / 'valid.pfx'
            garbage = Path(tmp) / 'garbage.pfx'
            _synthetic_pfx(expired, PASSWORD, now - timedelta(days=10), now - timedelta(days=1))
            data = _synthetic_pfx(valid, PASSWORD, now - timedelta(days=1), now + timedelta(days=40))
            garbage.write_bytes(b'not-a-pkcs12-file')

            with self.assertRaises(ExpiredCertificateError) as expired_err:
                checked_pfx(expired, PASSWORD)
            with self.assertRaises(InvalidPasswordError) as password_err:
                checked_pfx(valid, 'wrong-password')
            with self.assertRaises(InvalidPfxError) as pfx_err:
                checked_pfx(garbage, PASSWORD)

            self.assertEqual(str(expired_err.exception), 'Certificado A1: expirado')
            self.assertEqual(str(password_err.exception), 'Certificado A1: senha incorreta')
            self.assertEqual(str(pfx_err.exception), 'Certificado A1: PFX inválido ou incompatível')
            self.assertNotEqual(type(expired_err.exception), type(password_err.exception))
            self.assertNotEqual(type(password_err.exception), type(pfx_err.exception))
            for err in (expired_err.exception, password_err.exception, pfx_err.exception):
                self.assertNotIn(PASSWORD, str(err))
                self.assertNotIn('wrong-password', str(err))
            self.assertEqual(checked_pfx(valid, PASSWORD), data)
            inspected = inspect_pfx(expired, PASSWORD, now=now)
            self.assertEqual(inspected['level'], 'expired')

    def test_profile_status_password_sources_and_missing_password(self):
        now = datetime.now(timezone.utc)
        vault = _Vault()
        with tempfile.TemporaryDirectory() as tmp, patch.object(credentials, 'vault', return_value=vault):
            ccp = Path(tmp) / 'ccp.pfx'
            wilson = Path(tmp) / 'wilson.pfx'
            _synthetic_pfx(ccp, 'ccp-secret', now - timedelta(days=1), now + timedelta(days=40))
            _synthetic_pfx(wilson, 'wilson-secret', now - timedelta(days=1), now + timedelta(days=10))
            settings = {
                'profiles': {
                    'CCP': {'cert': str(ccp), 'remember_password': True},
                    'WILSON': {'cert': str(wilson), 'remember_password': False},
                }
            }
            profiles = credentials.profiles(settings)
            vault.set_password(credentials.SERVICE, credentials.profile_account('CCP', profiles['CCP']), 'ccp-secret')

            stored = credentials.profile_password_or_empty('CCP', profiles['CCP'])
            password = available_password('', stored, True)
            ccp_status = status_for_certificate(profiles['CCP']['cert'], password, now=now)
            self.assertEqual(ccp_status['state'], 'ok')
            self.assertEqual(ccp_status['level'], 'valid')

            missing = available_password('', credentials.profile_password_or_empty('WILSON', profiles['WILSON']), False)
            wilson_missing = status_for_certificate(profiles['WILSON']['cert'], missing, now=now)
            self.assertEqual(wilson_missing['state'], 'password_unavailable')
            self.assertIn('senha não disponível', format_profile_status('WILSON', wilson_missing))

            session = available_password('wilson-secret', '', False)
            wilson_session = status_for_certificate(profiles['WILSON']['cert'], session, now=now)
            self.assertEqual(wilson_session['state'], 'ok')
            self.assertEqual(wilson_session['level'], 'warning_15')

            self.assertEqual(status_for_certificate('', 'ccp-secret')['state'], 'unconfigured')
            self.assertEqual(status_for_certificate(str(Path(tmp) / 'missing.pfx'), 'ccp-secret')['state'], 'missing_file')
            self.assertEqual(status_for_certificate(str(ccp), 'wrong')['state'], 'wrong_password')

    def test_validity_stays_in_memory_only(self):
        now = datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'memory.pfx'
            _synthetic_pfx(path, PASSWORD, now - timedelta(days=1), now + timedelta(days=20))
            env_home = root / 'appdata'
            env_home.mkdir()
            before = {p.name: (p.stat().st_mtime_ns, p.stat().st_size) for p in root.iterdir()}
            with patch.dict(os.environ, LOCALAPPDATA=str(env_home)):
                info = inspect_pfx(path, PASSWORD, now=now)
                status = status_for_certificate(path, PASSWORD, now=now)
            after = {p.name: (p.stat().st_mtime_ns, p.stat().st_size) for p in root.iterdir()}
            self.assertEqual(before, after)
            self.assertEqual(list(env_home.iterdir()), [])
            self.assertEqual(info['level'], 'warning_30')
            self.assertEqual(status['expires_on'], info['expires_on'])
            self.assertNotIn('password', info)
            self.assertNotIn(PASSWORD, str(info))
            self.assertNotIn(PASSWORD, str(status))

    def test_user_messages_do_not_include_secrets(self):
        from certificate import certificate_user_message
        mapping = {
            ExpiredCertificateError('Certificado A1: expirado'): 'Certificado A1: expirado',
            InvalidPasswordError('Certificado A1: senha incorreta'): 'Certificado A1: senha incorreta',
            InvalidPfxError('Certificado A1: PFX inválido ou incompatível'): 'Certificado A1: PFX inválido ou incompatível',
            OSError('disk'): 'Certificado A1: arquivo indisponível; verifique sincronização local',
        }
        for exc, expected in mapping.items():
            message = certificate_user_message(exc)
            self.assertEqual(message, expected)
            self.assertNotIn(PASSWORD, message)

    def test_sat_loader_differentiates_certificate_errors(self):
        from sat import _pkcs12_session_data
        now = datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            expired = Path(tmp) / 'expired.pfx'
            valid = Path(tmp) / 'valid.pfx'
            garbage = Path(tmp) / 'garbage.pfx'
            _synthetic_pfx(expired, PASSWORD, now - timedelta(days=4), now - timedelta(hours=1))
            _synthetic_pfx(valid, PASSWORD, now - timedelta(days=1), now + timedelta(days=40))
            garbage.write_bytes(b'invalid-pfx')
            with self.assertRaises(RuntimeError) as expired_err:
                _pkcs12_session_data(expired, PASSWORD)
            with self.assertRaises(RuntimeError) as password_err:
                _pkcs12_session_data(valid, 'wrong-password')
            with self.assertRaises(RuntimeError) as pfx_err:
                _pkcs12_session_data(garbage, PASSWORD)
            self.assertEqual(str(expired_err.exception), 'Certificado A1: expirado')
            self.assertEqual(str(password_err.exception), 'Certificado A1: senha incorreta')
            self.assertEqual(str(pfx_err.exception), 'Certificado A1: PFX inválido ou incompatível')
            for err in (expired_err.exception, password_err.exception, pfx_err.exception):
                self.assertNotIn(PASSWORD, str(err))
                self.assertNotIn('wrong-password', str(err))

    def test_core_query_reports_distinct_certificate_errors(self):
        from core import run
        now = datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            expired = Path(tmp) / 'expired.pfx'
            valid = Path(tmp) / 'valid.pfx'
            garbage = Path(tmp) / 'garbage.pfx'
            _synthetic_pfx(expired, PASSWORD, now - timedelta(days=4), now - timedelta(hours=1))
            _synthetic_pfx(valid, PASSWORD, now - timedelta(days=1), now + timedelta(days=40))
            garbage.write_bytes(b'invalid-pfx')
            base = {
                'format': 'CONSULTA',
                'env': 'Produção',
                'cnpj': '11222333000181',
                'nsu': '0',
                'year': '2026',
                'month': '1',
            }
            cases = (
                (expired, PASSWORD, 'Certificado A1: expirado'),
                (valid, 'wrong-password', 'Certificado A1: senha incorreta'),
                (garbage, PASSWORD, 'Certificado A1: PFX inválido ou incompatível'),
            )
            for path, password, expected in cases:
                with self.assertRaises(RuntimeError) as err:
                    run(dict(base, cert=str(path), password=password), lambda *_: None, None)
                self.assertEqual(str(err.exception), expected)
                self.assertNotIn(PASSWORD, str(err.exception))
                self.assertNotIn('wrong-password', str(err.exception))


class CertificateCacheTests(unittest.TestCase):
    def setUp(self):
        clear_status_cache()
        credentials.clear_password_cache()

    def tearDown(self):
        clear_status_cache()
        credentials.clear_password_cache()

    def test_cache_hit_avoids_reparse_when_path_stat_and_password_are_unchanged(self):
        now = datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cache-hit.pfx'
            _synthetic_pfx(path, PASSWORD, now - timedelta(days=1), now + timedelta(days=40))
            with patch.object(certificate, 'inspect_pfx', wraps=certificate.inspect_pfx) as mocked:
                first = status_for_certificate(path, PASSWORD, now=now)
                second = status_for_certificate(path, PASSWORD, now=now)
            self.assertEqual(mocked.call_count, 1)
            self.assertEqual(first['state'], 'ok')
            self.assertEqual(second['level'], first['level'])
            self.assertEqual(second['expires_on'], first['expires_on'])
            cached = str(certificate._STATUS_CACHE)
            self.assertNotIn(PASSWORD, cached)
            self.assertNotIn('password', first)
            self.assertNotIn(PASSWORD, str(first))

    def test_cache_invalidates_on_path_mtime_password_and_explicit_clear(self):
        now = datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            first_path = Path(tmp) / 'first.pfx'
            second_path = Path(tmp) / 'second.pfx'
            _synthetic_pfx(first_path, PASSWORD, now - timedelta(days=1), now + timedelta(days=40))
            _synthetic_pfx(second_path, PASSWORD, now - timedelta(days=1), now + timedelta(days=10))
            with patch.object(certificate, 'inspect_pfx', wraps=certificate.inspect_pfx) as mocked:
                original = status_for_certificate(first_path, PASSWORD, now=now)
                moved = status_for_certificate(second_path, PASSWORD, now=now)
                self.assertEqual(mocked.call_count, 2)
                self.assertEqual(original['level'], 'valid')
                self.assertEqual(moved['level'], 'warning_15')

                _synthetic_pfx(first_path, PASSWORD, now - timedelta(days=1), now + timedelta(days=5))
                stat = first_path.stat()
                os.utime(first_path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
                rewritten = status_for_certificate(first_path, PASSWORD, now=now)
                self.assertEqual(mocked.call_count, 3)
                self.assertEqual(rewritten['level'], 'warning_7')

                wrong = status_for_certificate(first_path, 'other-password', now=now)
                self.assertEqual(mocked.call_count, 4)
                self.assertEqual(wrong['state'], 'wrong_password')

                clear_status_cache()
                refreshed = status_for_certificate(first_path, PASSWORD, now=now)
                self.assertEqual(mocked.call_count, 5)
                self.assertEqual(refreshed['state'], 'ok')

            first_path.unlink()
            self.assertEqual(status_for_certificate(first_path, PASSWORD, now=now)['state'], 'missing_file')
            _synthetic_pfx(first_path, PASSWORD, now - timedelta(days=1), now + timedelta(days=40))
            with patch.object(certificate, 'inspect_pfx', wraps=certificate.inspect_pfx) as mocked:
                restored = status_for_certificate(first_path, PASSWORD, now=now)
            self.assertEqual(mocked.call_count, 1)
            self.assertEqual(restored['state'], 'ok')

    def test_password_cache_avoids_repeated_keyring_reads_until_cleared(self):
        vault = _Vault()
        profile = {'cert': 'ccp.pfx', 'remember_password': True}
        account = credentials.profile_account('CCP', profile)
        vault.set_password(credentials.SERVICE, account, 'stored-secret')
        with patch.object(credentials, 'vault', return_value=vault):
            with patch.object(vault, 'get_password', wraps=vault.get_password) as mocked:
                first = credentials.profile_password_or_empty('CCP', profile)
                second = credentials.profile_password_or_empty('CCP', profile)
            self.assertEqual(first, 'stored-secret')
            self.assertEqual(second, 'stored-secret')
            self.assertEqual(mocked.call_count, 1)
            credentials.clear_password_cache()
            vault.set_password(credentials.SERVICE, account, 'rotated-secret')
            self.assertEqual(credentials.profile_password_or_empty('CCP', profile), 'rotated-secret')


class CertificateUiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=self.tmp, QT_QPA_PLATFORM='offscreen'))
        self.vault = _Vault()
        self.enterContext(patch.object(credentials, 'vault', return_value=self.vault))
        from PySide6.QtWidgets import QApplication
        from app import Window
        self.qt = QApplication.instance() or QApplication([])
        for name in ('check_updates', 'start_batch', 'start', 'start_sat'):
            self.enterContext(patch.object(Window, name))
        self.enterContext(patch('slate_ui.refresh'))
        clear_status_cache()
        credentials.clear_password_cache()
        self.w = Window()
        self.qt.processEvents()

    def tearDown(self):
        from PySide6.QtCore import QEvent
        self.w.close()
        self.w.deleteLater()
        self.qt.sendPostedEvents(self.w, QEvent.Type.DeferredDelete)
        clear_status_cache()
        credentials.clear_password_cache()

    def _install_certificate(self, password=PASSWORD):
        now = datetime.now(timezone.utc)
        path = Path(self.tmp) / 'ui.pfx'
        _synthetic_pfx(path, password, now - timedelta(days=1), now + timedelta(days=40))
        self.w.fields['cert'].blockSignals(True)
        self.w.fields['password'].blockSignals(True)
        self.w.fields['cert'].setText(str(path))
        self.w.fields['password'].setText(password)
        self.w.fields['cert'].blockSignals(False)
        self.w.fields['password'].blockSignals(False)
        self.w.session_passwords[self.w.active_profile] = password
        self.w._flush_cert_status_refresh()
        self.qt.processEvents()
        return path

    def test_cert_text_edited_is_connected_once(self):
        import app
        source = Path(app.__file__).read_text(encoding='utf-8')
        self.assertEqual(source.count("self.fields['cert'].textEdited.connect"), 1)
        self.assertEqual(self.w.fields['cert'].receivers('2textEdited(QString)'), 1)

    def test_keystrokes_debounce_pkcs12_and_keyring_reads(self):
        from PySide6.QtTest import QTest
        from app import CERT_STATUS_DEBOUNCE_MS

        path = self._install_certificate()
        self.w.profiles[self.w.active_profile]['remember_password'] = True
        self.w.profiles['WILSON'] = {'cert': str(path), 'remember_password': True}
        account = credentials.profile_account('WILSON', self.w.profiles['WILSON'])
        self.vault.set_password(credentials.SERVICE, account, PASSWORD)
        self.w.session_passwords.pop('WILSON', None)
        clear_status_cache()
        credentials.clear_password_cache()

        with patch.object(certificate, 'inspect_pfx', wraps=certificate.inspect_pfx) as inspect_mock, \
             patch.object(self.vault, 'get_password', wraps=self.vault.get_password) as keyring_mock:
            for char in 'xyz':
                self.w.fields['password'].insert(char)
                self.qt.processEvents()
            self.assertEqual(inspect_mock.call_count, 0)
            self.assertEqual(keyring_mock.call_count, 0)
            self.assertTrue(self.w._cert_status_timer.isActive())
            QTest.qWait(CERT_STATUS_DEBOUNCE_MS + 80)
            self.qt.processEvents()
            self.assertGreaterEqual(inspect_mock.call_count, 1)
            self.assertGreaterEqual(keyring_mock.call_count, 1)
            after_debounce = inspect_mock.call_count
            keyring_after = keyring_mock.call_count
            self.w._flush_cert_status_refresh()
            self.assertEqual(inspect_mock.call_count, after_debounce)
            self.assertEqual(keyring_mock.call_count, keyring_after)

            inspect_mock.reset_mock()
            keyring_mock.reset_mock()
            self.w.fields['cert'].insert('a')
            self.qt.processEvents()
            self.assertEqual(inspect_mock.call_count, 0)
            self.assertEqual(keyring_mock.call_count, 0)
            self.assertTrue(self.w._cert_status_timer.isActive())
            self.w.fields['password'].blockSignals(True)
            self.w.fields['cert'].blockSignals(True)
            self.w.fields['password'].setText(PASSWORD)
            self.w.fields['cert'].setText(str(path))
            self.w.fields['password'].blockSignals(False)
            self.w.fields['cert'].blockSignals(False)
            self.w.session_passwords[self.w.active_profile] = PASSWORD
            clear_status_cache()
            self.w.fields['password'].editingFinished.emit()
            self.qt.processEvents()
            self.assertFalse(self.w._cert_status_timer.isActive())
            self.assertGreaterEqual(inspect_mock.call_count, 1)

    def test_remove_credentials_clears_memory_caches(self):
        from PySide6.QtWidgets import QMessageBox

        path = self._install_certificate()
        status_for_certificate(path, PASSWORD)
        self.assertTrue(certificate._STATUS_CACHE)
        profile = {'remember_password': True}
        self.vault.set_password(credentials.SERVICE, credentials.profile_account('CCP', profile), PASSWORD)
        credentials.profile_password_or_empty('CCP', profile)
        self.assertTrue(credentials._PASSWORD_CACHE)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
            self.w.remove()
        self.assertEqual(certificate._STATUS_CACHE, {})
        self.assertEqual(credentials._PASSWORD_CACHE, {})
        self.assertEqual(self.w.fields['cert'].text(), '')
        self.assertEqual(self.w.fields['password'].text(), '')


class _Vault:
    def __init__(self):
        self.data = {}

    def get_password(self, service, account):
        return self.data.get((service, account))

    def set_password(self, service, account, password):
        self.data[service, account] = password

    def delete_password(self, service, account):
        del self.data[service, account]


if __name__ == '__main__':
    unittest.main()
