param([Parameter(Mandatory=$true)][ValidatePattern('^[a-p]{32}$')][string]$ExtensionId)
$ErrorActionPreference = 'Stop'
$exe = Join-Path $PSScriptRoot 'CCP-Bridge-Host.exe'
if (!(Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Compile CCP-Bridge-Host.exe antes de registrar.' }
$manifest = Join-Path $PSScriptRoot 'native-manifest.json'
@{name='br.com.ccp.fiscal_bridge';description='CCP Fiscal Bridge';path=$exe;type='stdio';allowed_origins=@("chrome-extension://$ExtensionId/")} | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $manifest -Encoding ASCII
$key='HKCU:\Software\Google\Chrome\NativeMessagingHosts\br.com.ccp.fiscal_bridge'
New-Item -Path $key -Force | Out-Null
Set-Item -Path $key -Value $manifest
Write-Host 'Componente registrado. Recarregue a extensao.'
