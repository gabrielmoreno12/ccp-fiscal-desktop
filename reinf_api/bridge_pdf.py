"""Desktop side of the official Reinf PDF job. Does not generate PDFs."""
import base64
import json
import time
import uuid

from bridge_control import root, write

DEFAULT_PDF_TIMEOUT = 150


class FileBridge:
    """Talks to the Chrome Bridge through local job files. Protocol 12 stays."""

    def __init__(self, timeout=None):
        self.timeout = DEFAULT_PDF_TIMEOUT if timeout is None else float(timeout)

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
            if result.get('pdf_path'):
                from pathlib import Path
                path = Path(result['pdf_path'])
                if path.is_file():
                    result = dict(result, pdf=path.read_bytes())
            elif result.get('pdf_base64'):
                result = dict(result, pdf=base64.b64decode(result['pdf_base64']))
            if not result.get('ok'):
                error = result.get('error') or 'Bridge não capturou o PDF oficial'
                if error == 'relatório indisponível':
                    return result
                raise RuntimeError(error)
            return result
        raise TimeoutError('Tempo esgotado na captura do PDF oficial')
