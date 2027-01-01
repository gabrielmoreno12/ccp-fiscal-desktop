"""Atualizações do CCP Fiscal: releases estáveis e beta do canal oficial público."""
import hashlib
import json
import os
import re
import tempfile
import shutil
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler

class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        p=urlparse(newurl)
        if p.scheme!='https' or p.hostname not in {'github.com','api.github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'} or p.username or p.password or p.port not in (None,443):
            raise ValueError('Redirecionamento de atualização não autorizado')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def urlopen(req,timeout):
    p=urlparse(req.full_url)
    if p.scheme!='https' or p.hostname not in {'github.com','api.github.com'} or p.username or p.password or p.port not in (None,443): raise ValueError('Origem de atualização não autorizada')
    return build_opener(ReleaseRedirect()).open(req,timeout=timeout)

APP_VERSION = '0.99'
APP_TAG = "v0.99-beta.16"
APP_LABEL = 'v0.99 Beta 16' if APP_TAG == 'v0.99-beta.16' else APP_TAG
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


def _check_url(url, tag, name):
    release_key(tag)
    if url != f"https://github.com/{REPO}/releases/download/{tag}/{name}":
        raise ValueError("Endereço de atualização não autorizado")
    return url


def _asset(release, name):
    assets = release.get("assets")
    matches = [a for a in assets if isinstance(a, dict) and a.get("name") == name] if isinstance(assets, list) else []
    if len(matches) != 1:
        raise ValueError("Arquivo ausente ou duplicado na release")
    return matches[0]


def _asset_url(release, name):
    return _check_url(_asset(release, name).get("browser_download_url"), release.get("tag_name"), name)


def release_key(tag):
    match = re.fullmatch(r"v?(\d+(?:\.\d+){1,3})(?:-beta\.(\d+))?", str(tag))
    if not match:
        raise ValueError("Versão inválida")
    parts = version_tuple(match.group(1))
    return (parts + (0,) * (4-len(parts)), match.group(2) is None, int(match.group(2) or 0))


def check_latest(include_beta=False):
    from urllib.error import HTTPError
    url = LATEST_URL.replace('/latest', '?per_page=30') if include_beta else LATEST_URL
    try:
        payload = json.loads(_fetch(url, limit=1024*1024).decode("utf-8"))
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    releases = payload if isinstance(payload, list) else [payload]
    candidates = []
    for release in releases:
        if not isinstance(release, dict) or release.get("draft") or (release.get("prerelease") and not include_beta):
            continue
        tag = release.get("tag_name", "")
        try:
            key = release_key(tag)
            if key <= release_key(APP_TAG) or (not include_beta and not key[1]):
                continue
            digest = _asset(release, INSTALLER).get("digest")
            if digest is not None and not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", str(digest)):
                continue
            candidates.append((key, {"tag": tag, "digest": digest, "notes": str(release.get("body") or "")[:1200],
                "installer": _asset_url(release, INSTALLER), "hash": _asset_url(release, HASHFILE)}))
        except ValueError:
            continue
    return max(candidates, key=lambda x:x[0])[1] if candidates else None


def download_installer(info, destination, progress=None, *, with_digest=False):
    """Baixa e valida SHA-256 antes de autorizar a execução do instalador."""
    _check_url(info.get("hash"), info.get("tag"), HASHFILE)
    _check_url(info.get("installer"), info.get("tag"), INSTALLER)
    expected_text = _fetch(info["hash"], limit=4096).decode("utf-8").strip()
    expected = expected_text.split()[0].lower() if expected_text else ""
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("Checksum inválido")
    if info.get("digest") is not None and str(info["digest"]).lower() != "sha256:" + expected:
        raise ValueError("SHA-256 da release difere do arquivo de verificação")
    root = Path(destination)
    root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root).free < MAX_BYTES:raise OSError('Espaço insuficiente para atualização')
    target = root / (str(info["tag"]) + "-" + INSTALLER)
    fd, tmp_name = tempfile.mkstemp(prefix=".ccp-", suffix=".tmp", dir=str(root))
    digest = hashlib.sha256()
    total = 0
    try:
        with os.fdopen(fd, "wb") as out:
            req = Request(info["installer"], headers={"User-Agent": "CCP-Fiscal/" + APP_VERSION})
            with urlopen(req, timeout=90) as response:
                declared = getattr(response, 'headers', {}).get('Content-Length')
                length = int(declared) if declared is not None else 0
                if declared is not None and not 1024 <= length <= MAX_BYTES:
                    raise ValueError("Tamanho de instalador inválido")
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise ValueError("Instalador excede o tamanho permitido")
                    digest.update(chunk)
                    out.write(chunk)
                    if progress: progress(total, length)
            if length and total != length:
                raise ValueError("Download incompleto ou de tamanho divergente")
            out.flush()
            os.fsync(out.fileno())
        if total < 1024 or digest.hexdigest() != expected:
            raise ValueError("Falha na verificação SHA-256 do instalador")
        if target.exists():
            target = root / (str(info["tag"]) + "-" + next(tempfile._get_candidate_names()) + "-" + INSTALLER)
        os.replace(tmp_name, target)
        return (str(target),expected) if with_digest else str(target)
    finally:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
