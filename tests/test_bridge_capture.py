import tempfile,os,unittest,sys,base64,json
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bridge_monitor
import importlib.util
spec=importlib.util.spec_from_file_location('native',Path(__file__).resolve().parents[1]/'chrome-bridge'/'native_host.py')
native=importlib.util.module_from_spec(spec);spec.loader.exec_module(native)

class CaptureTest(unittest.TestCase):
    def test_annotations(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'LOCALAPPDATA':d}):
            bridge_monitor.annotate('12345678000190|11/2026','Revisar','Refazer')
            self.assertEqual(bridge_monitor.annotations()['12345678000190|11/2026']['state'],'Refazer')
    def test_chunk_offsets(self):
        job={'id':'a'*32}
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'LOCALAPPDATA':d}),patch.object(native.bridge_job,'active',return_value=job),patch.object(native.bridge_job,'lock_path',return_value=Path(d)):
            msg=dict(action='pdf-chunk',id=job['id'],kind='receipt',offset=0,data=base64.b64encode(b'%PDF-test').decode())
            self.assertTrue(native.handle(msg)['ok'])
            with self.assertRaises(ValueError):native.handle(msg)
            self.assertTrue(native.handle(dict(action='pdf-finish',id=job['id'],kind='receipt'))['ok'])
            self.assertEqual(len(list((Path(d)/'CCP-NFSe'/'bridge-inbox').glob('*.json'))),1)
if __name__=='__main__':unittest.main()
