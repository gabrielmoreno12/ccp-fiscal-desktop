"""Atualizações do CCP Fiscal: somente releases estáveis do canal oficial público."""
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

APP_VERSION = '0.35'
APP_TAG = "v0.35-beta.24"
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
        if release.get("draft") or (release.get("prerelease") and not include_beta):
            continue
        tag = release.get("tag_name", "")
        try:
            key = release_key(tag)
            if key <= release_key(APP_TAG):
                continue
            candidates.append((key, {"tag": tag, "notes": str(release.get("body") or "")[:1200],
                "installer": _asset_url(release, INSTALLER), "hash": _asset_url(release, HASHFILE)}))
        except ValueError:
            continue
    return max(candidates, key=lambda x:x[0])[1] if candidates else None


def download_installer(info, destination, progress=None):
    """Baixa e valida SHA-256 antes de autorizar a execução do instalador."""
    expected_text = _fetch(info["hash"], limit=4096).decode("utf-8").strip()
    expected = expected_text.split()[0].lower() if expected_text else ""
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("Checksum inválido")
    release_key(info['tag'])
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
                length = int(getattr(response, 'headers', {}).get('Content-Length', 0) or 0)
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
        if total < 1024 or digest.hexdigest() != expected:
            raise ValueError("Falha na verificação SHA-256 do instalador")
        if target.exists():
            target = root / (str(info["tag"]) + "-" + next(tempfile._get_candidate_names()) + "-" + INSTALLER)
        os.replace(tmp_name, target)
        return str(target)
    finally:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)

def launch_update(installer):
    """Run installation after this process exits, then reopen the installed app."""
    import base64
    import subprocess
    import sys
    if os.name != 'nt':
        raise OSError('Atualização disponível no Windows')
    exe = Path(sys.executable).resolve()
    logdir = Path(os.environ['LOCALAPPDATA']) / 'CCP-NFSe' / 'Atualizacoes'
    logdir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update(CCP_UPDATE_PID=str(os.getpid()), CCP_UPDATE_INSTALLER=str(Path(installer).resolve()),
               CCP_UPDATE_EXE=str(exe), CCP_UPDATE_LOG=str(logdir))
    script = r"""
$ErrorActionPreference = 'Stop'
$log = Join-Path $env:CCP_UPDATE_LOG 'update-restart.log'
try {
    $parent = Get-Process -Id ([int]$env:CCP_UPDATE_PID) -ErrorAction SilentlyContinue
    if ($parent) {
        if (!$parent.WaitForExit(120000)) { throw 'Aplicativo não encerrou em 120 segundos.' }
    }
    $dir = Split-Path -Parent $env:CCP_UPDATE_EXE
    $installLog = Join-Path $env:CCP_UPDATE_LOG 'installer.log'
    $arguments = '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR="' + $dir + '" /LOG="' + $installLog + '"'
    $p = Start-Process -FilePath $env:CCP_UPDATE_INSTALLER -ArgumentList $arguments -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw ('Instalador retornou ' + $p.ExitCode) }
    if (!(Test-Path -LiteralPath $env:CCP_UPDATE_EXE -PathType Leaf)) { throw 'Executável não encontrado.' }
    Start-Process -FilePath $env:CCP_UPDATE_EXE -WorkingDirectory $dir
    Add-Content -LiteralPath $log -Value ((Get-Date).ToString() + ' Instalação concluída e aplicativo iniciado.')
} catch {
    Add-Content -LiteralPath $log -Value ((Get-Date).ToString() + ' ' + $_.Exception.Message)
    try { Start-Process -FilePath 'notepad.exe' -ArgumentList ('"' + $log + '"') } catch {}
    exit 1
}
"""
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    subprocess.Popen(['powershell.exe','-NoProfile','-NonInteractive','-EncodedCommand',encoded],
                     env=env, cwd=str(logdir), close_fds=True,
                     creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
