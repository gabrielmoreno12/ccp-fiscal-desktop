import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import bridge_monitor as monitor

class SharedState(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory,patch.object(monitor,'root',return_value=Path(directory)):
            report='CNPJ: 12345678000190\nCompetência: 11/2026'
            key=monitor.key_for(report)
            self.assertEqual(key,'12345678000190|11/2026')
            monitor.audit_row(key,'Empresa','60.00','Pendente')
            monitor.annotate(key,'Teste','Refazer')
            monitor.set_state(report,'Bloqueado')
            self.assertEqual(monitor.annotations()[key],dict(label='Teste',state='Bloqueado'))
            self.assertEqual(monitor.audits()[0]['cnpj'],'12345678000190')
            monitor.audit_row(key)
            self.assertFalse(monitor.audits())
