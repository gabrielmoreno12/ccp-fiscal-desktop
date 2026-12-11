"""Atualizações do CCP Fiscal: somente releases estáveis do canal oficial público."""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

APP_VERSION = "0.24"
REPO = "gabrielmoreno12/ccp-fiscal-releases"
LATEST_URL = "https://api.github.com/repos/" + REPO + "/releases/latest"
INSTALLER = "CCP_Fiscal_Setup.exe"
HASHFILE = "CCP_Fiscal_Setup.sha256"
MAX_BYTES = 250 * 1024 * 1024


def version_tuple(value):
    """Versões numéricas, sem executar dados de terceiros."""
    if not re.fullmatch(r"v?\d+(?:\.\d+){1,3}", str(value)):
        raise ValueError("Versão inválida")
    return tuple(int(p) for p in str(value).lstrip("v").split("."))


def _fetch(url, limit=65536, timeout=12):
    request = Request(url, headers={"User-Agent": "CCP-Fiscal/" + APP_VERSION, "Accept": "application/vnd.github+json"})
    with urlopen(request, timeout=timeout) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Resposta excede o limite permitido")
    return data


def _asset_url(release, name):
    assets = release.get("assets") or []
    match = next((a for a in assets if a.get("name") == name), None)
    if not match:
        raise ValueError("Instalador ou checksum ausente na release")
    url = match.get("browser_download_url", "")
    parsed = urlparse(url)
    prefix = "/" + REPO + "/releases/download/"
    if parsed.scheme != "https" or parsed.hostname != "github.com" or not parsed.path.startswith(prefix) or parsed.username or parsed.password:
        raise ValueError("Endereço de atualização não autorizado")
    return url


def check_latest():
    """Retorna release oficial mais recente, ou None quando não há versão superior."""
    try:
        release = json.loads(_fetch(LATEST_URL).decode("utf-8"))
    except Exception as exc:
        # Repositório novo sem release publicada: não é erro de atualização.
        from urllib.error import HTTPError
        if isinstance(exc, HTTPError) and exc.code == 404:
            return None
        raise
    if release.get("draft") or release.get("prerelease"):
        return None
    tag = release.get("tag_name", "")
    if version_tuple(tag) <= version_tuple(APP_VERSION):
        return None
    return {"tag": tag, "notes": str(release.get("body") or "")[:1200],
            "installer": _asset_url(release, INSTALLER),
            "hash": _asset_url(release, HASHFILE)}


def download_installer(info, destination):
    """Baixa e valida SHA-256 antes de autorizar a execução do instalador."""
    expected_text = _fetch(info["hash"], limit=4096).decode("utf-8").strip()
    expected = expected_text.split()[0].lower() if expected_text else ""
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("Checksum inválido")
    root = Path(destination)
    root.mkdir(parents=True, exist_ok=True)
    target = root / (str(info["tag"]) + "-" + INSTALLER)
    fd, tmp_name = tempfile.mkstemp(prefix=".ccp-", suffix=".tmp", dir=str(root))
    digest = hashlib.sha256()
    total = 0
    try:
        with os.fdopen(fd, "wb") as out:
            req = Request(info["installer"], headers={"User-Agent": "CCP-Fiscal/" + APP_VERSION})
            with urlopen(req, timeout=30) as response:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise ValueError("Instalador excede o tamanho permitido")
                    digest.update(chunk)
                    out.write(chunk)
        if total < 1024 or digest.hexdigest() != expected:
            raise ValueError("Falha na verificação SHA-256 do instalador")
        os.replace(tmp_name, target)
        return str(target)
    finally:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
