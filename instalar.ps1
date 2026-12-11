$ErrorActionPreference = 'Stop'
$base = Join-Path $env:LOCALAPPDATA 'CCP-NFSe'
$install = Join-Path $base 'Desktop'
New-Item -ItemType Directory -Force $install | Out-Null
$log = Join-Path $base 'instalacao.log'
Start-Transcript -Path $log -Force | Out-Null
function Run($exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "Etapa falhou: $exe (codigo $LASTEXITCODE)" }
}
function FindPython {
    $ErrorActionPreference = "Continue"
    $candidates = @()
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        foreach ($v in @('-3.13','-3.12','-3.11','-3.10')) {
            $p = & $launcher.Source $v -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $p) { $candidates += $p }
        }
    }
    $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe')
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike '*WindowsApps*') { $candidates += $cmd.Source }
    foreach ($p in $candidates) {
        if (Test-Path -LiteralPath $p) {
            & $p -c 'import sys, tkinter, venv, ensurepip; assert (3,10) <= sys.version_info[:2] <= (3,13)' 2>$null
            if ($LASTEXITCODE -eq 0) { return $p }
        }
    }
    return $null
}
try {
    Write-Host '[1/5] Verificando Python...'
    $python = FindPython
    if (-not $python) {
        if (-not [Environment]::Is64BitOperatingSystem) { throw 'Instalacao automatica requer Windows 64 bits.' }
        $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
        if (-not $winget) { throw 'Python compativel ausente e Windows Package Manager indisponivel. Instale ou atualize o App Installer da Microsoft Store e tente novamente.' }
        Write-Host 'Instalando Python 3.13 pelo Windows Package Manager...'
        Run $winget.Source @('install','--id','Python.Python.3.13','--exact','--source','winget','--scope','user','--silent','--accept-package-agreements','--accept-source-agreements','--disable-interactivity')
        $python = FindPython
        if (-not $python) { throw 'Python instalado mas nao localizado. Execute o instalador novamente.' }
    }
    Write-Host '[2/5] Preparando arquivos...'
    foreach ($f in @('app.py','core.py','credentials.py','report.py','batch.py','company.py','requirements.txt','ccp.ico')) { Copy-Item -LiteralPath (Join-Path $PSScriptRoot $f) -Destination $install -Force }
    Set-Location $install
    $venv = Join-Path $install '.venv'
    Run $python @('-m','venv','--clear',$venv)
    $vp = Join-Path $venv 'Scripts\python.exe'
    Write-Host '[3/5] Instalando dependencias...'
    Run $vp @('-m','pip','install','--disable-pip-version-check','-r','requirements.txt','pyinstaller>=6,<7')
    Write-Host '[4/5] Criando aplicativo...'
    Run $vp @('-m','PyInstaller','--noconfirm','--clean','--windowed','--hidden-import','keyring.backends.Windows','--onedir','--name','CCP-NFSe','--icon','ccp.ico','app.py')
    $exe = Join-Path $install 'dist\CCP-NFSe\CCP-NFSe.exe'
    if (-not (Test-Path $exe)) { throw 'Executavel nao encontrado.' }
    Write-Host '[5/5] Criando atalho...'
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'CCP NFS-e.lnk'))
    $shortcut.TargetPath = $exe
    $shortcut.WorkingDirectory = Split-Path $exe
    $shortcut.Save()
    Start-Process -FilePath $exe
    Write-Host 'Instalacao concluida.'
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host "Relatorio de instalacao: $log"
    exit 1
} finally { Stop-Transcript | Out-Null }
