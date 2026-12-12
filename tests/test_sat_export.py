import unittest
import tempfile
from pathlib import Path
from sat_export import export_xml

class ExportTests(unittest.TestCase):
    def test_export_and_preserve(self):
        with tempfile.TemporaryDirectory() as tmp:
            key='1'*44
            row=('Entradas',key,'1','2026-12-01','Empresa','1102',0,b'<xml/>',0)
            rows=[(row,'Recebida')]
            self.assertEqual(export_xml(rows,tmp,'12345678000199','2026-12'),1)
            path=Path(tmp)/'Produção'/'12345678000199'/'12-26'/'NF-e'/'Entradas'/(key+'.xml')
            self.assertEqual(path.read_bytes(),b'<xml/>')
            self.assertEqual(export_xml(rows,tmp,'12345678000199','2026-12'),1)
            with self.assertRaises(OSError):
                export_xml([(row[:7]+(b'<other/>',0),'Recebida')],tmp,'12345678000199','2026-12')
            self.assertEqual(path.read_bytes(),b'<xml/>')
