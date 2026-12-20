# Only run on a disposable GitHub-hosted Windows VM with no existing installation.
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:RUNNER_OS -ne 'Windows') {
    throw 'Requires a disposable GitHub hosted Windows runner'
}
foreach ($file in 'instalar.ps1','chrome-bridge/register-host.ps1','installer/update-shortcut-icons.ps1') {
    $tokens=$null
    $parseErrors=$null
    [void][Management.Automation.Language.Parser]::ParseFile((Resolve-Path $file).Path,[ref]$tokens,[ref]$parseErrors)
    if ($parseErrors) { throw ($parseErrors | Out-String) }
}
$root = Join-Path $env:LOCALAPPDATA 'CCP-NFSe'
$key = 'HKCU:\Software\Google\Chrome\NativeMessagingHosts\br.com.ccp.fiscal_bridge'
if ((Test-Path $root) -or (Test-Path $key)) { throw 'Existing installation or host registration' }
$setup = (Resolve-Path 'release/CCP_Fiscal_Setup.exe').Path
$dir = Join-Path $env:RUNNER_TEMP 'CCP Fiscal Test'
$exe = Join-Path $dir 'CCP-NFSe.exe'
$tag = (& python -c 'from updater import APP_TAG;print(APP_TAG)').Trim()
$install = Start-Process -FilePath $setup -ArgumentList ('/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR="'+$dir+'"') -PassThru -Wait
if ($install.ExitCode -ne 0 -or !(Test-Path $exe)) { throw "Install failed $($install.ExitCode)" }
function Test-BridgeInstallation {
    $manifest = (Get-Item $key).GetValue('')
    $hostData = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
    if (!(Test-Path -LiteralPath $hostData.path) -or $hostData.allowed_origins -notcontains 'chrome-extension://gmahcldhgmealkkmlomhdpinadjejiih/') {
        throw 'Host not registered'
    }
    foreach ($file in Get-ChildItem 'chrome-bridge' -File | Where-Object { $_.Extension -in '.css','.html','.js','.json' }) {
        $dest = Join-Path $dir ('bridge/extension-update/'+$file.Name)
        if ((Get-FileHash $dest).Hash -ne (Get-FileHash $file.FullName).Hash) { throw $file.Name }
    }
}
Test-BridgeInstallation
New-Item -ItemType Directory $root -Force | Out-Null
$marker = Join-Path $root 'synthetic.txt'
Set-Content $marker 'fixture'
# The short-lived Python caller represents the exiting Desktop. Real setup and relaunch.
$code = @'
import sys
from pathlib import Path
import update_runner
exe,setup,tag,root=sys.argv[1:]
sys.executable=exe
digest=Path('release/CCP_Fiscal_Setup.sha256').read_text('utf-8-sig').strip()
update_runner.launch(setup,tag,Path(root),digest)
'@
$log = Join-Path $root 'update.log'
try {
    & python -c $code $exe $setup $tag $root
    if ($LASTEXITCODE -ne 0) { throw 'Unable to start updater' }
    $end = (Get-Date).AddSeconds(170)
    do {
        Start-Sleep -Milliseconds 350
        if ((Test-Path $log) -and (Select-String -LiteralPath $log -SimpleMatch "Desktop iniciado $tag" -Quiet)) {
            Test-BridgeInstallation
            if ((Get-Content $marker) -ne 'fixture') { throw 'Marker lost' }
            Write-Host "Install, local host, extension files, reinstall and relaunch OK $tag"
            return
        }
    } while ((Get-Date) -lt $end)
    throw 'Ready signal not confirmed'
} finally {
    if (Test-Path $log) { Get-Content $log }
    Get-Process -Name CCP-NFSe -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe } | ForEach-Object { $_.CloseMainWindow() | Out-Null }
}
