import os,tempfile,unittest
from decimal import Decimal
from unittest.mock import patch
import bridge_job as b

class JobTests(unittest.TestCase):
    def test_lifecycle(self):
        c={'annex':'III','retained':Decimal(0),'cnpj':'12345678000199','period':'11/2026','revenue':Decimal(100),'das':Decimal(6)}
        shares={k:(Decimal(1),Decimal(1)) for k in ('IRPJ','CSLL','COFINS','PIS','CPP','ISS')}
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'LOCALAPPDATA':d}),patch.object(b,'tax_shares',return_value=shares):
            with self.assertRaises(ValueError):b.create(c,'caixa')
            j=b.create(c,'competencia')
            self.assertEqual(b.active(),j)
            with self.assertRaises(ValueError):b.create(c,'competencia')
            self.assertFalse(b.progress(j['id'],'transmitted'))
            self.assertTrue(b.progress(j['id'],'received'))
            self.assertEqual(b.status(j['id'])['stage'],'received')
            b.cancel()
            self.assertIsNone(b.active())
            self.assertFalse(b.progress(j['id'],'received'))
