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
