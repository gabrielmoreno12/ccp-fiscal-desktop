import tempfile
import unittest
from pathlib import Path
from safety import fiscal_status, backup_settings
from report import build_report

class SafetyTests(unittest.TestCase):
    def test_partial_empty(self):
        self.assertEqual(fiscal_status(dict(complete=False,rows=[],counts={})), 'Parcial — conferir')
    def test_empty_complete(self):
        self.assertEqual(fiscal_status(dict(complete=True,rows=[],counts={})), 'Sem notas localizadas')
    def test_review(self):
        self.assertIn('conferir',fiscal_status(dict(complete=True,rows=[{}],counts={'A CONFERIR':1})))
    def test_nonzero_nsu(self):
        self.assertFalse(build_report({}, {}, '123',2026,11,True,0,1)['complete'])
    def test_failed_documents(self):
        self.assertFalse(build_report({}, {}, '123',2026,11,True,1,0)['complete'])
    def test_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            (base/'aparencia.json').write_text('{}')
            (base/'secret.pfx').write_bytes(b'fixture')
            backup=backup_settings(base)
            self.assertEqual(sorted(p.name for p in backup.iterdir()),['aparencia.json'])
