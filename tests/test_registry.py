import unittest
import tempfile
from pathlib import Path
import registry

class RegistryTests(unittest.TestCase):
    def test_bulk_and_save(self):
        rows=registry.parse_bulk('001-EMPRESA - A\n002-EMPRESA B')
        rows[0]['cnpj']='12345678000195'
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'empresas.json'
            registry.save(p,rows)
            self.assertEqual(registry.load(p),rows)
            self.assertEqual(registry.target(tmp,rows[0]['cnpj'],registry.folder_map(rows)),Path(tmp)/'001-EMPRESA - A')
    def test_invalid(self):
        for raw in ('001-A\n1-B','001-../x','abc-A'):
            with self.assertRaises(ValueError):registry.parse_bulk(raw)
        with self.assertRaises(ValueError):registry.target('x','12345678000195',{})
