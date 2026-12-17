import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from das_scan import discover

class Control:
    def checkpoint(self): pass

class ScanTests(unittest.TestCase):
    def test_code_and_exact_period(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            company=root/'0014 - Nome diferente'
            for period in ('2026/11-2026','2026/12-2026','2025/11-2025'):
                folder=company/period
                folder.mkdir(parents=True)
                (folder/'RELATORIO SN.pdf').touch()
                (folder/'OUTRO.pdf').touch()
            selected,issues=discover(root,{'123':'14-APELIDO'},(2026,11),Control())
            self.assertEqual(issues,[])
            self.assertEqual(selected,[(company/'2026/11-2026/RELATORIO SN.pdf','123')])
    def test_duplicate_company_code(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'14 - A').mkdir()
            (root/'014 - B').mkdir()
            selected,issues=discover(root,{'123':'14-A'},(2026,11),Control())
            self.assertFalse(selected)
            self.assertIn('múltiplas pastas',issues[0])
