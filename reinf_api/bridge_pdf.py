"""Desktop side of the official Reinf PDF job. Does not generate PDFs."""
import base64
import json
import time
import uuid

from bridge_control import root, write

DEFAULT_PDF_TIMEOUT = 150
CAPABILITY_TIMEOUT = 8
BRIDGE_PDF_MIN_VERSION = '0.13.0'
OLD_BRIDGE_UI = 'Atualize a Bridge para 0.13.0 para baixar os PDFs'


def version_tuple(value):
    parts = []
    for item in str(value or '').split('.'):
        try:
            parts.append(int(item))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def capability_ok(payload):
    if not isinstance(payload, dict):
        return False
    if payload.get('ok') is False:
        return False
    if not payload.get('reinfPdf'):
        return False
    return version_tuple(payload.get('version')) >= version_tuple(BRIDGE_PDF_MIN_VERSION)


class FileBridge:
    """Talks to the Chrome Bridge through local job files. Protocol 12 stays."""

    def __init__(self, timeout=None, capability_timeout=None):
        self.timeout = DEFAULT_PDF_TIMEOUT if timeout is None else float(timeout)
        self.capability_timeout = (
            CAPABILITY_TIMEOUT if capability_timeout is None else float(capability_timeout)
        )
        self._capability = None

    def probe_reinf_pdf(self):
        token = uuid.uuid4().hex
        result_path = root() / 'reinf-pdf-capability-result.json'
        result_path.unlink(missing_ok=True)
        write(root() / 'reinf-pdf-capability.json', {'id': token, 'done': False})
        deadline = time.time() + self.capability_timeout
        while time.time() < deadline:
            try:
                result = json.loads(result_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                time.sleep(0.1)
                continue
            if result.get('id') != token:
                time.sleep(0.1)
                continue
            self._capability = result
            return result
        self._capability = {'ok': False, 'reinfPdf': False, 'error': 'sem resposta'}
        return self._capability

    def supports_reinf_pdf(self):
        payload = self._capability if self._capability is not None else self.probe_reinf_pdf()
        return capability_ok(payload)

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
