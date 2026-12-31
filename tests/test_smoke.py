import unittest
from core import valid_cnpj

class SmokeTests(unittest.TestCase):
    def test_invalid_cnpj(self):
        self.assertFalse(valid_cnpj('00000000000000'))
    def test_imports(self):
        import app, batch, company, credentials, report, sat_batch, das_sat, pgdas_timer, reinf_api, reinf_ui

if __name__ == '__main__':
    unittest.main()
