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
CLOCK_SKEW_SECONDS = 2
REINF_REQUEST_FILES = (
    'reinf-pdf-capability.json',
    'reinf-pdf-job.json',
)
REINF_RESULT_FILES = (
    'reinf-pdf-capability-result.json',
    'reinf-pdf-result.json',
)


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


def _read_json(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _reinf_request_fresh(request, result, now):
    if not isinstance(request, dict) or request.get('done') or not request.get('id'):
        return False
    if result and result.get('id') == request.get('id'):
        return False
    created = request.get('created')
    if created is None:
        return False
    try:
        created = float(created)
        now = float(now)
    except (TypeError, ValueError):
        return False
    if created - now > CLOCK_SKEW_SECONDS:
        return True
    return now <= created + DEFAULT_PDF_TIMEOUT + CLOCK_SKEW_SECONDS


def cleanup_reinf_orphans(folder=None, clock=None):
    """Remove answered or stale Reinf files. Keep in-flight requests."""
    folder = root() if folder is None else folder
    now = time.time() if clock is None else float(clock())
    pairs = (
        ('reinf-pdf-capability.json', 'reinf-pdf-capability-result.json'),
        ('reinf-pdf-job.json', 'reinf-pdf-result.json'),
    )
    removed = 0
    for request_name, result_name in pairs:
        request_path = folder / request_name
        result_path = folder / result_name
        if _reinf_request_fresh(_read_json(request_path), _read_json(result_path), now):
            continue
        for path in (request_path, result_path):
            try:
                if path.is_file() and not path.is_symlink():
                    path.unlink()
                    removed += 1
            except OSError:
                continue
    return removed


def request_expired(payload, default_timeout, now, skew=CLOCK_SKEW_SECONDS):
    if not isinstance(payload, dict):
        return True
    created = payload.get('created')
    if created is None:
        return False
    try:
        created = float(created)
        timeout = float(payload.get('timeout') if payload.get('timeout') is not None else default_timeout)
        now = float(now)
    except (TypeError, ValueError):
        return True
    # NTFS/clock skew: a timestamp slightly ahead of now is still current.
    if created - now > skew:
        return False
    return now > created + timeout + skew


def _safe_staging_pdf(raw):
    import os
    from pathlib import Path
    text = str(raw or '')
    if not text or '..' in Path(text).parts:
        raise RuntimeError('Caminho de PDF inválido')
    staging = root()
    staging_real = Path(os.path.realpath(staging))
    candidate = Path(text)
    if not candidate.is_absolute():
        candidate = staging / candidate
    current = Path(candidate.anchor) if candidate.anchor else Path('.')
    for part in candidate.parts[1:] if candidate.anchor else candidate.parts:
        current = current / part
        if current.exists() and current.is_symlink():
            raise RuntimeError('PDF em link não é aceito')
    resolved = Path(os.path.realpath(candidate))
    try:
        resolved.relative_to(staging_real)
    except ValueError:
        raise RuntimeError('PDF fora da pasta de staging')
    if resolved.suffix.lower() != '.pdf' or not resolved.is_file() or resolved.is_symlink():
        raise RuntimeError('PDF inválido')
    with resolved.open('rb') as stream:
        if stream.read(5) != b'%PDF-':
            raise RuntimeError('PDF inválido')
    return resolved


def _unlink_request(path):
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


class FileBridge:
    """Talks to the Chrome Bridge through local job files. Protocol 12 stays."""

    def __init__(self, timeout=None, capability_timeout=None, clock=None, sleeper=None):
        self.timeout = DEFAULT_PDF_TIMEOUT if timeout is None else float(timeout)
        self.capability_timeout = (
            CAPABILITY_TIMEOUT if capability_timeout is None else float(capability_timeout)
        )
        self.clock = time.time if clock is None else clock
        self.sleeper = time.sleep if sleeper is None else sleeper
        self._capability = None

    def probe_reinf_pdf(self):
        token = uuid.uuid4().hex
        request_path = root() / 'reinf-pdf-capability.json'
        result_path = root() / 'reinf-pdf-capability-result.json'
        result_path.unlink(missing_ok=True)
        write(request_path, {
            'id': token, 'done': False,
            'created': self.clock(), 'timeout': self.capability_timeout,
        })
        try:
            deadline = self.clock() + self.capability_timeout
            while self.clock() < deadline:
                try:
                    result = json.loads(result_path.read_text(encoding='utf-8'))
                except (OSError, ValueError):
                    self.sleeper(0.1)
                    continue
                if result.get('id') != token:
                    self.sleeper(0.1)
                    continue
                self._capability = result
                return result
            self._capability = {'ok': False, 'reinfPdf': False, 'error': 'sem resposta'}
            return self._capability
        finally:
            _unlink_request(request_path)

    def supports_reinf_pdf(self):
        payload = self._capability if self._capability is not None else self.probe_reinf_pdf()
        return capability_ok(payload)

    def fetch_reinf_pdf(self, request):
        token = uuid.uuid4().hex
        request_path = root() / 'reinf-pdf-job.json'
        job = {
            'id': token,
            'cnpj': request['cnpj'],
            'period': request['competencia'],
            'recibo': request['recibo'],
            'profile': request.get('profile') or 'CCP',
            'done': False,
            'created': self.clock(),
            'timeout': self.timeout,
        }
        result_path = root() / 'reinf-pdf-result.json'
        result_path.unlink(missing_ok=True)
        write(request_path, job)
        try:
            deadline = self.clock() + self.timeout
            while self.clock() < deadline:
                try:
                    result = json.loads(result_path.read_text(encoding='utf-8'))
                except (OSError, ValueError):
                    self.sleeper(0.2)
                    continue
                if result.get('id') != token:
                    self.sleeper(0.2)
                    continue
                if result.get('pdf_path'):
                    result = dict(result, pdf=_safe_staging_pdf(result['pdf_path']).read_bytes())
                elif result.get('pdf_base64'):
                    result = dict(result, pdf=base64.b64decode(result['pdf_base64']))
                if not result.get('ok'):
                    error = result.get('error') or 'Bridge não capturou o PDF oficial'
                    if error == 'relatório indisponível':
                        return result
                    raise RuntimeError(error)
                return result
            raise TimeoutError('Tempo esgotado na captura do PDF oficial')
        finally:
            _unlink_request(request_path)
