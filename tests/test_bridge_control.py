import os, tempfile, unittest
from unittest.mock import patch
import bridge_control as b

class BridgeControlTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'LOCALAPPDATA':d}):
            self.assertIsNone(b.poll()['command'])
            token=b.request()
            self.assertEqual(b.poll(),{'command':'ping','id':token})
            self.assertFalse(b.acknowledge('wrong'))
            self.assertFalse(b.answered(token))
            self.assertTrue(b.acknowledge(token))
            self.assertTrue(b.answered(token))
            second=b.request()
            self.assertFalse(b.answered(second))
            self.assertFalse(b.acknowledge(token))
    def test_expiration(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'LOCALAPPDATA':d}):
            with patch.object(b.time,'time',return_value=100):token=b.request()
            with patch.object(b.time,'time',return_value=221):
                self.assertIsNone(b.poll()['command'])
                self.assertFalse(b.acknowledge(token))

    def test_inspect(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'LOCALAPPDATA':d}):
            token=b.request('inspect')
            self.assertEqual(b.poll()['command'],'inspect')
            self.assertFalse(b.acknowledge(token,'invalid'))
            self.assertTrue(b.acknowledge(token,'pgdas'))
            self.assertEqual(b.response(token)['screen'],'pgdas')
            with self.assertRaises(ValueError):b.request('submit')

    def test_profile_controls(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'LOCALAPPDATA':d}):
            token=b.request('controls')
            self.assertEqual(b.poll()['command'],'controls')
            self.assertFalse(b.acknowledge(token,'pgdas'))
            self.assertTrue(b.acknowledge(token,'profile-found'))
            self.assertEqual(b.response(token)['screen'],'profile-found')

    def test_navigation_commands(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'LOCALAPPDATA':d}):
            for command,screen in [('open-profile','profile-opened'),('profile-form','form-found'),('pgdas-menu','pgdas-found'),('open-pgdas','pgdas-opened'),('documents-menu','docs-both')]:
                token=b.request(command)
                self.assertEqual(b.poll()['command'],command)
                self.assertFalse(b.acknowledge(token,'invalid'))
                self.assertTrue(b.acknowledge(token,screen))
                self.assertEqual(b.response(token)['screen'],screen)
                self.assertIsNone(b.poll()['command'])
            for command in ('submit','pay','fill-cnpj'):
                with self.assertRaises(ValueError):b.request(command)
