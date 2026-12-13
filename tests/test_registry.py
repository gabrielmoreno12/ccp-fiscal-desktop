import unittest
import tempfile
from pathlib import Path
import registry

class RegistryTests(unittest.TestCase):
    def test_bulk_and_save(self):
        rows=registry.parse_bulk('1-EMPRESA - A\n002-EMPRESA B')
        rows[0]['cnpj']='12345678000195'
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'empresas.json'
            registry.save(p,rows)
            self.assertEqual(registry.load(p),rows)
            self.assertEqual(registry.target(tmp,rows[0]['cnpj'],registry.folder_map(rows)),Path(tmp)/'1-EMPRESA - A')
    def test_invalid(self):
        for raw in ('001-A\n1-B','001-../x','abc-A'):
            with self.assertRaises(ValueError):registry.parse_bulk(raw)
        with self.assertRaises(ValueError):registry.target('x','12345678000195',{})

    def test_bulk_cnpj(self):
        incoming=registry.parse_bulk('1-EMPRESA - A;12.345.678/0001-95')
        rows,added,updated=registry.merge_bulk(registry.parse_bulk('1-EMPRESA - A'),incoming)
        self.assertEqual((added,updated),(0,1))
        self.assertEqual(rows[0]['cnpj'],'12345678000195')

    def test_normalize_code(self):
        self.assertEqual(registry.entry('0001','EMPRESA')['code'],'1')
