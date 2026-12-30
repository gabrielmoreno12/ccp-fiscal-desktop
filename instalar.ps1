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
        foreach ($v in @('-3.13','-3.12','-3.11')) {
            $p = & $launcher.Source $v -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $p) { $candidates += $p }
        }
    }
    $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe')
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike '*WindowsApps*') { $candidates += $cmd.Source }
    foreach ($p in $candidates) {
        if (Test-Path -LiteralPath $p) {
            & $p -c 'import sys, tkinter, venv, ensurepip; assert (3,11) <= sys.version_info[:2] <= (3,13)' 2>$null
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
    # Build from the current source tree and include the local host.
    $source = $PSScriptRoot
    $bridge = Join-Path $source 'chrome-bridge'
    Copy-Item -LiteralPath (Join-Path $source 'requirements.txt') -Destination $install -Force
    Set-Location $install
    $venv = Join-Path $install '.venv'
    Run $python @('-m','venv','--clear',$venv)
    $vp = Join-Path $venv 'Scripts\python.exe'
    Write-Host '[3/5] Instalando dependencias...'
    Run $vp @('-m','pip','install','--disable-pip-version-check','-r','requirements.txt','pyinstaller>=6,<7')
    Write-Host '[4/5] Criando aplicativo...'
    Set-Location $source
    $dist = Join-Path $install 'dist'
    $work = Join-Path $install 'build'
    Run $vp @('-m','PyInstaller','--distpath',$dist,'--workpath',$work,'--specpath',$install,'--add-data',((Join-Path $source 'ccp.ico')+';.'),'--add-data',((Join-Path $source 'schemas\reinf')+';schemas/reinf'),'--noconfirm','--clean','--windowed','--hidden-import','keyring.backends.Windows','--hidden-import','reinf_api','--hidden-import','lxml','--hidden-import','signxml','--onedir','--name','CCP-NFSe','--icon',(Join-Path $source 'ccp.ico'),(Join-Path $source 'app.py'))
    $exe = Join-Path $install 'dist\CCP-NFSe\CCP-NFSe.exe'
    if (-not (Test-Path $exe)) { throw 'Executavel nao encontrado.' }
    $target = Join-Path (Split-Path $exe) 'bridge'
    $ext = Join-Path $target 'extension-update'
    New-Item -ItemType Directory -Force $ext | Out-Null
    $hostName = 'CCP-Bridge-' + (Get-Date -Format 'yyyyMMddHHmmss')
    Run $vp @('-m','PyInstaller','--distpath',$target,'--workpath',$work,'--specpath',$install,'--clean','--onefile','--console','--paths',$source,'--name',$hostName,(Join-Path $bridge 'native_host.py'))
    foreach ($file in Get-ChildItem -LiteralPath $bridge -File | Where-Object { $_.Extension -in '.js','.css','.html','.json' }) {
        Copy-Item -LiteralPath $file.FullName -Destination $ext -Force
    }
    Copy-Item -LiteralPath (Join-Path $bridge 'register-host.ps1') -Destination $target -Force
    & (Join-Path $target 'register-host.ps1') -HostName ($hostName+'.exe')
    Write-Host '[5/5] Criando atalho...'
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'CCP NFS-e.lnk'))
    $shortcut.TargetPath = $exe
    $shortcut.WorkingDirectory = Split-Path $exe
    $shortcut.IconLocation = "$exe,0"
    $shortcut.Save()
    Start-Process -FilePath $exe
    Write-Host 'Instalacao concluida.'
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host "Relatorio de instalacao: $log"
    exit 1
} finally { Stop-Transcript | Out-Null }
