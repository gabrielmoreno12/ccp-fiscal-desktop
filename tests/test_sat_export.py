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
            self.assertEqual(export_xml(rows,tmp,'12345678000195','2026-12',folders={'12345678000195':'1-EMPRESA'}),1)
            path=Path(tmp)/'1-EMPRESA'/(key+'.xml')
            self.assertEqual(path.read_bytes(),b'<xml/>')
            self.assertEqual(export_xml(rows,tmp,'12345678000195','2026-12',folders={'12345678000195':'1-EMPRESA'}),1)
            with self.assertRaises(OSError):
                export_xml([(row[:7]+(b'<other/>',0),'Recebida')],tmp,'12345678000195','2026-12',folders={'12345678000195':'1-EMPRESA'})
            self.assertEqual(path.read_bytes(),b'<xml/>')

    def test_skip_cancelled_and_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            row=('Entradas','2'*44,'2','2026-12-01','Empresa','1102',0,b'<xml/>',0)
            for status in ('CANCELADA','SUBSTITUIDA','A CONFERIR'):
                self.assertEqual(export_xml([(row,status)],tmp,'12345678000195','2026-12',folders={'12345678000195':'1-EMPRESA'}),0)
            self.assertEqual(list(Path(tmp).rglob('*.xml')),[])
