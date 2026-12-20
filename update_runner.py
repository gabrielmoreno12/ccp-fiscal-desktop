"""Wait outside the install directory, verify setup and confirm GUI startup."""
import os, subprocess, base64, hashlib
from pathlib import Path

SCRIPT=r"""
$ErrorActionPreference='Stop'
$root=Join-Path $env:LOCALAPPDATA 'CCP-NFSe'
$log=Join-Path $root 'update.log'
function Write-UpdateLog($line) { Add-Content -LiteralPath $log -Value "$(Get-Date -Format s) $line" }
try {
    Write-UpdateLog "Aguardando Desktop PID $env:CCP_PID"
    $old=Get-Process -Id $env:CCP_PID -ErrorAction SilentlyContinue
    if ($old -and !$old.WaitForExit(60000)) { throw 'Desktop ainda aberto' }
    # A Windows PowerShell child can inherit a module path without Get-FileHash.
    # Keep the verified file open for reading until setup has finished.
    $stream=[IO.File]::Open($env:CCP_SETUP,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try {
        $sha=[System.Security.Cryptography.SHA256]::Create()
        try { $digest=[BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','') }
        finally { $sha.Dispose() }
        if ($digest -ne $env:CCP_HASH) { throw 'Instalador alterado' }
        $exe=Join-Path $env:CCP_DIR 'CCP-NFSe.exe'
        $argsSetup='/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR="'+$env:CCP_DIR+'" /LOG="'+$root+'\setup.log"'
        $setup=Start-Process -FilePath $env:CCP_SETUP -ArgumentList $argsSetup -Wait -PassThru
    } finally { $stream.Dispose() }
    Write-UpdateLog "Instalador retornou $($setup.ExitCode)"
    if ($setup.ExitCode -ne 0) { throw "Falha de instalacao $($setup.ExitCode)" }
    $app=Start-Process -FilePath $exe -WorkingDirectory $env:CCP_DIR -PassThru
    for($i=0;$i -lt 90;$i++){
        Start-Sleep -Milliseconds 500
        $app.Refresh()
        if ($app.HasExited) {throw 'Desktop encerrou durante a abertura'}
        if ($app.MainWindowHandle -ne 0 -and (Test-Path -LiteralPath $env:CCP_READY)) {
            $tag=Get-Content -LiteralPath $env:CCP_READY -Raw
            if ($tag -ne $env:CCP_TAG) {throw "Versao inesperada $tag"}
            Remove-Item -LiteralPath $env:CCP_READY
            Write-UpdateLog "Desktop iniciado $tag"
            exit 0
        }
    }
    throw 'Abertura nao confirmada'
} catch {
    $reason=$_.Exception.Message
    Write-UpdateLog $reason
    (New-Object -ComObject WScript.Shell).Popup("$reason. Consulte $log",0,'CCP Fiscal',16)
    exit 1
}
"""
def launch(path,tag,base,expected):
    with Path(path).open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=expected:
            raise OSError('Instalador alterado após a verificação')
    import sys,uuid
    env=dict(os.environ,CCP_PID=str(os.getpid()),CCP_DIR=str(Path(sys.executable).parent),
             CCP_SETUP=str(path),CCP_TAG=tag,CCP_READY=str(base/('ready-'+uuid.uuid4().hex)),
             CCP_HASH=expected)
    ps=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    subprocess.Popen([str(ps),'-NoProfile','-NonInteractive','-EncodedCommand',base64.b64encode(SCRIPT.encode('utf-16le')).decode()],cwd=str(base),env=env,close_fds=True,creationflags=subprocess.CREATE_NO_WINDOW)
