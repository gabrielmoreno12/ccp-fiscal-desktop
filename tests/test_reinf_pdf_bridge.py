"""FileBridge polling against a simulated native-host result. No e-CAC."""
import base64
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge_control import root, write
from reinf_api.bridge_pdf import FileBridge

MINI_PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'


class FileBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, LOCALAPPDATA=self.tmp.name)
        self.env.start()
        self.addCleanup(self.env.stop)
        Path(self.tmp.name, 'CCP-NFSe').mkdir()

    def test_caminho_feliz_le_pdf_e_recibo(self):
        def host():
            job_path = root() / 'reinf-pdf-job.json'
            for _ in range(50):
                if job_path.exists():
                    job = json.loads(job_path.read_text(encoding='utf-8'))
                    write(root() / 'reinf-pdf-result.json', {
                        'id': job['id'], 'ok': True, 'recibo': job['recibo'],
                        'pdf_base64': base64.b64encode(MINI_PDF).decode('ascii'),
                    })
                    return
                time.sleep(0.05)

        thread = threading.Thread(target=host)
        thread.start()
        result = FileBridge(timeout=5).fetch_reinf_pdf({
            'cnpj': '00000000000191', 'competencia': '2026-11',
            'recibo': '10000-03-2099-2612-10000', 'profile': 'CCP',
        })
        thread.join(2)
        self.assertTrue(result['ok'])
        self.assertEqual(result['recibo'], '10000-03-2099-2612-10000')
        self.assertTrue(result['pdf'].startswith(b'%PDF-'))

    def test_pdf_path_fora_do_staging_e_recusado(self):
        outside = Path(self.tmp.name) / 'fora.pdf'
        outside.write_bytes(MINI_PDF)

        def host():
            job_path = root() / 'reinf-pdf-job.json'
            for _ in range(50):
                if job_path.exists():
                    job = json.loads(job_path.read_text(encoding='utf-8'))
                    write(root() / 'reinf-pdf-result.json', {
                        'id': job['id'], 'ok': True, 'recibo': job['recibo'],
                        'pdf_path': str(outside),
                    })
                    return
                time.sleep(0.05)

        thread = threading.Thread(target=host)
        thread.start()
        with self.assertRaises(RuntimeError):
            FileBridge(timeout=5).fetch_reinf_pdf({
                'cnpj': '00000000000191', 'competencia': '2026-11',
                'recibo': '10000-03-2099-2612-10000',
            })
        thread.join(2)

    def test_timeout_quando_bridge_nao_responde(self):
        with self.assertRaises(TimeoutError):
            FileBridge(timeout=0.4).fetch_reinf_pdf({
                'cnpj': '00000000000191', 'competencia': '2026-11',
                'recibo': '10000-03-2099-2612-10000',
            })
