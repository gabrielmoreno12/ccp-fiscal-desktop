import unittest
from pgdas_browser import portal_status, ECAC, PGDAS

class BrowserTests(unittest.TestCase):
    def test_portals(self):
        self.assertIn('e-CAC aberto',portal_status(ECAC))
        self.assertIn('Simples Nacional',portal_status(PGDAS))
    def test_unknown(self):
        for url in ('http://cav.receita.fazenda.gov.br','https://gov.br.example.com','https://user@gov.br'):
            self.assertEqual(portal_status(url),'Página não reconhecida')
