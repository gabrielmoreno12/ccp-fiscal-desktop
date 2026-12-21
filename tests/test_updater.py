import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import updater


class UpdaterTests(unittest.TestCase):
    def info(self):
        tag = 'v9.42-beta.1'
        prefix = f'https://github.com/{updater.REPO}/releases/download/{tag}/'
        return dict(tag=tag, installer=prefix+updater.INSTALLER, hash=prefix+updater.HASHFILE)

    def test_channel_and_unique_asset_per_tag(self):
        info = self.info()
        assets = [dict(name=name, browser_download_url=info[field])
                  for name,field in [(updater.INSTALLER,'installer'),(updater.HASHFILE,'hash')]]
        release = dict(tag_name=info['tag'], prerelease=False, assets=assets)
        def check(beta=True):
            with patch.object(updater, '_fetch', return_value=json.dumps([None,release]).encode()):
                return updater.check_latest(beta)
        self.assertIsNone(check(False))
        self.assertEqual(check()['tag'],info['tag'])
        assets.append(assets[0])
        self.assertIsNone(check())
        assets.pop()
        assets[0]['digest']='broken'
        self.assertIsNone(check())
        assets[0]['digest']='sha256:'+'a'*64
        self.assertEqual(check()['digest'],assets[0]['digest'])
        release['tag_name']='v10.00'
        self.assertIsNone(check())

    def test_rechecks_origin_and_digest_before_download(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(updater,'urlopen') as fetch:
            with self.assertRaises(ValueError):
                updater.download_installer(dict(self.info(),installer=self.info()['hash']),folder)
            fetch.assert_not_called()
            fetch.return_value = io.BytesIO(b'a'*64)
            with self.assertRaises(ValueError):
                updater.download_installer(dict(self.info(),digest='sha256:'+'b'*64),folder)
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(list(Path(folder).iterdir()),[])

    def test_content_length_and_cleanup(self):
        data = b't'*2048
        for length in (0,1024,4096,updater.MAX_BYTES+1,'invalid'):
            response = io.BytesIO(data)
            response.headers = {'Content-Length':str(length)}
            checksum = io.BytesIO(hashlib.sha256(data).hexdigest().encode())
            with tempfile.TemporaryDirectory() as folder, patch.object(updater,'urlopen',side_effect=[checksum,response]):
                with self.assertRaises(ValueError):
                    updater.download_installer(self.info(),folder)
                self.assertEqual(list(Path(folder).iterdir()),[])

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
        info = self.info()
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(updater, 'urlopen', side_effect=lambda req, timeout: io.BytesIO(expected if req.full_url.endswith(updater.HASHFILE) else binary)):
                result = updater.download_installer(info, folder)
            self.assertEqual(Path(result).read_bytes(), binary)

    def test_download_rejects_corrupted_data(self):
        binary = b'bad' * 1000
        info = self.info()
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(updater, 'urlopen', side_effect=lambda req, timeout: io.BytesIO((b'0' * 64) if req.full_url.endswith(updater.HASHFILE) else binary)):
                with self.assertRaises(ValueError):
                    updater.download_installer(info, folder)
            self.assertFalse(list(Path(folder).glob('*.exe')))


if __name__ == '__main__':
    unittest.main()
