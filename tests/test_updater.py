import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import updater


class UpdaterTests(unittest.TestCase):
    def test_numeric_version_compare(self):
        self.assertLess(updater.version_tuple('v0.22'), updater.version_tuple('0.23'))
        self.assertGreater(updater.version_tuple('1.0'), updater.version_tuple('0.99'))
        with self.assertRaises(ValueError):
            updater.version_tuple('v0.22-beta.1')

    def test_beta_upgrade_only_in_beta_channel(self):
        tag = updater.APP_TAG
        self.assertGreater(updater.release_key(tag), updater.release_key('v0.36-beta.8'))
        prefix = f'https://github.com/{updater.REPO}/releases/download/{tag}/'
        release = dict(tag_name=tag, draft=False, prerelease=True,
                       assets=[dict(name=k,browser_download_url=prefix+k)
                               for k in (updater.INSTALLER,updater.HASHFILE)])
        with patch.object(updater, '_fetch', return_value=json.dumps([release]).encode()):
            with patch.object(updater, 'APP_TAG', 'v0.36-beta.8'):
                self.assertIsNone(updater.check_latest(False))
                self.assertEqual(updater.check_latest(True)['tag'],tag)
            self.assertIsNone(updater.check_latest(True))

    def test_no_new_release(self):
        release = {'tag_name': 'v0.29-beta.1', 'draft': False, 'prerelease': True}
        with patch.object(updater, '_fetch', return_value=json.dumps(release).encode()):
            self.assertIsNone(updater.check_latest())

    def test_reject_untrusted_asset_domain(self):
        release = {'assets': [{'name': updater.INSTALLER, 'browser_download_url': 'https://evil.example/a.exe'}]}
        with self.assertRaises(ValueError):
            updater._asset_url(release, updater.INSTALLER)

    def test_download_checks_hash(self):
        binary = b'Windows-installer-fixture' * 100
        expected = hashlib.sha256(binary).hexdigest().encode()
        info = {'tag': 'v0.23', 'installer': 'https://github.com/example.exe', 'hash': 'https://github.com/hash'}
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(updater, 'urlopen', side_effect=lambda req, timeout: io.BytesIO(expected if 'hash' in req.full_url else binary)):
                result = updater.download_installer(info, folder)
            self.assertEqual(Path(result).read_bytes(), binary)

    def test_download_rejects_corrupted_data(self):
        binary = b'bad' * 1000
        info = {'tag': 'v0.23', 'installer': 'https://github.com/example.exe', 'hash': 'https://github.com/hash'}
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(updater, 'urlopen', side_effect=lambda req, timeout: io.BytesIO((b'0' * 64) if 'hash' in req.full_url else binary)):
                with self.assertRaises(ValueError):
                    updater.download_installer(info, folder)
            self.assertFalse(list(Path(folder).glob('*.exe')))


if __name__ == '__main__':
    unittest.main()
