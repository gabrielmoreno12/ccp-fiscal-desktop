"""Desktop side of the official Reinf PDF job. Does not generate PDFs."""
import json
import time
import uuid

from bridge_control import root, write


class FileBridge:
    """Talks to the Chrome Bridge through local job files. Protocol 12 stays."""

    def __init__(self, timeout=8):
        self.timeout = timeout

    def supports_reinf_pdf(self):
        return True

    def fetch_reinf_pdf(self, request):
        token = uuid.uuid4().hex
        job = {
            'id': token,
            'cnpj': request['cnpj'],
            'period': request['competencia'],
            'recibo': request['recibo'],
            'profile': request.get('profile') or 'CCP',
            'done': False,
        }
        result_path = root() / 'reinf-pdf-result.json'
        result_path.unlink(missing_ok=True)
        write(root() / 'reinf-pdf-job.json', job)
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            try:
                result = json.loads(result_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                time.sleep(0.2)
                continue
            if result.get('id') != token:
                time.sleep(0.2)
                continue
            if not result.get('ok'):
                raise RuntimeError(result.get('error') or 'Bridge não capturou o PDF oficial')
            return result
        raise TimeoutError('Bridge antiga ou indisponível para o PDF oficial')
