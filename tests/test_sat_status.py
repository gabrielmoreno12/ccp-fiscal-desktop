import unittest
from sat import sat_status

class SatStatusTests(unittest.TestCase):
    def test_error(self):
        ref='00000000-0000-0000-0000-000000000001'
        self.assertIn(ref,sat_status(9999,'Erro '+ref))
        self.assertIn('cache',sat_status(9999,'Erro'))
        self.assertNotIn('segredo',sat_status(9999,'segredo'))
