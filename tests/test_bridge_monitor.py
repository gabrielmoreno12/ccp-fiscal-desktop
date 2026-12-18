import os,tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
from bridge_monitor import event,events,pending
class MonitorTests(unittest.TestCase):
    def test_history_and_queue(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'LOCALAPPDATA':d}):
            event('received','test','job')
            event('received','test','job')
            event('blocked','reason','job')
            self.assertEqual([r[2] for r in events()],['blocked','received'])
            inbox=Path(d)/'CCP-NFSe'/'bridge-inbox';inbox.mkdir()
            source=Path(d)/'sample.pdf';source.write_bytes(b'%PDF-')
            (inbox/'a.json').write_text(json.dumps({'path':str(source)}))
            self.assertEqual(pending()[0][3],'Pendente')
            source.unlink()
            self.assertEqual(pending()[0][3],'Origem indisponível')
