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
$initial = $setup
$migrate = $tag -in @('v0.99-beta.1','v0.99-beta.2','v0.99-beta.3','v0.99-beta.4')
if ($migrate) {
    $initial = Join-Path $env:RUNNER_TEMP 'CCP beta42.exe'
    Invoke-WebRequest -Uri 'https://github.com/gabrielmoreno12/ccp-fiscal-releases/releases/download/v0.42-beta.1/CCP_Fiscal_Setup.exe' -OutFile $initial -MaximumRetryCount 2 -TimeoutSec 120
    $previous = Invoke-RestMethod -Uri 'https://api.github.com/repos/gabrielmoreno12/ccp-fiscal-releases/releases/tags/v0.42-beta.1' -MaximumRetryCount 2 -TimeoutSec 30
    $digest = ($previous.assets | Where-Object name -eq 'CCP_Fiscal_Setup.exe').digest
    if ($previous.body -notlike '*8da81abaf5af8ae28305180cf4255bef4617c9f2*' -or $digest -ne ('sha256:' + (Get-FileHash -LiteralPath $initial).Hash)) {
        throw 'Unexpected previous installer digest'
    }
    Write-Host 'Verified official v0.42-beta.1 installer'
}
function Test-BridgeInstallation([switch]$Previous) {
    $manifest = (Get-Item $key).GetValue('')
    $hostData = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
    if (!(Test-Path -LiteralPath $hostData.path) -or $hostData.allowed_origins -notcontains 'chrome-extension://gmahcldhgmealkkmlomhdpinadjejiih/') {
        throw 'Host not registered'
    }
    $installed = Get-Content -LiteralPath (Join-Path $dir 'bridge/extension-update/manifest.json') -Raw | ConvertFrom-Json
    if ($Previous) {
        if ($installed.version -ne '0.10.1') { throw 'Unexpected baseline Bridge' }
        Write-Host 'Installed v0.42-beta.1 with Bridge 0.10.1'
        return
    }
    $probe = @'
import json,struct,subprocess,sys
query=json.dumps({'action':'installed-version'}).encode()
out=subprocess.run([sys.argv[1]], input=struct.pack('<I',len(query))+query, stdout=subprocess.PIPE, check=True, timeout=30).stdout
assert len(out)>4 and struct.unpack('<I',out[:4])[0]==len(out)-4
info=json.loads(out[4:])
assert info['version']==sys.argv[2] and not info['active']
print('Native messaging OK, Bridge', info['version'])
'@
    & python -c $probe $hostData.path $installed.version
    if ($LASTEXITCODE -ne 0) { throw 'Bridge receiver did not respond' }
    foreach ($file in Get-ChildItem 'chrome-bridge' -File | Where-Object { $_.Extension -in '.css','.html','.js','.json' }) {
        $dest = Join-Path $dir ('bridge/extension-update/'+$file.Name)
        if ((Get-FileHash $dest).Hash -ne (Get-FileHash $file.FullName).Hash) { throw $file.Name }
    }
}
function Test-OfflineSuite {
    $work = Join-Path $env:RUNNER_TEMP ('RC-' + [guid]::NewGuid().ToString('N'))
    New-Item -Type Directory -Path $work | Out-Null
    $test = Start-Process -FilePath $exe -WorkingDirectory $work -ArgumentList '--homologacao-offline' -Wait -PassThru
    $cases = @(Get-Content -LiteralPath (Join-Path $work 'homologacao.jsonl') -Encoding utf8 | ForEach-Object { $_ | ConvertFrom-Json })
    foreach ($case in $cases) {
        Write-Host "RC1 $($case.module) | OK=$($case.ok) | $($case.ms) ms | $($case.evidence)"
        if ($case.ok -ne $true -or $case.version -ne $tag) { throw 'Offline module failed' }
    }
    if ($test.ExitCode -ne 0 -or $cases.Count -ne 11 -or @($cases.module | Sort-Object -Unique).Count -ne 11) {
        throw 'Incomplete offline suite'
    }
}
if ($migrate) {
    $fresh = Start-Process -FilePath $setup -ArgumentList ('/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR="'+$dir+'"') -PassThru -Wait
    if ($fresh.ExitCode -ne 0 -or !(Test-Path $exe)) { throw 'Clean installation failed' }
    Test-BridgeInstallation
    Test-OfflineSuite
    $remove = Start-Process -FilePath (Join-Path $dir 'unins000.exe') -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -PassThru -Wait
    if ($remove.ExitCode -ne 0 -or (Test-Path $exe) -or (Test-Path $key)) { throw 'Uninstall failed' }
    Write-Host "Clean install, offline suite and uninstall OK $tag"
}
$install = Start-Process -FilePath $initial -ArgumentList ('/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR="'+$dir+'"') -PassThru -Wait
if ($install.ExitCode -ne 0 -or !(Test-Path $exe)) { throw "Install failed $($install.ExitCode)" }
Test-BridgeInstallation -Previous:$migrate
New-Item -ItemType Directory $root -Force | Out-Null
$marker = Join-Path $root 'synthetic.txt'
Set-Content $marker 'fixture'
$registry = Join-Path $root 'empresas.json'
& python -c "import registry,sys; from pathlib import Path; registry.save(Path(sys.argv[1]),[registry.entry('1','Exemplo','00000000001082')])" $registry
if ($LASTEXITCODE -ne 0) { throw 'Synthetic registry failed' }
$registryHash = (Get-FileHash -LiteralPath $registry).Hash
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
            if ((Get-FileHash -LiteralPath $registry).Hash -ne $registryHash) { throw 'Changed synthetic registry' }
            Write-Host "Install, local host, extension files, update and relaunch OK $tag"
            return
        }
    } while ((Get-Date) -lt $end)
    throw 'Ready signal not confirmed'
} finally {
    if (Test-Path $log) { Get-Content $log }
    Get-Process -Name CCP-NFSe -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe } | ForEach-Object { $_.CloseMainWindow() | Out-Null }
}
