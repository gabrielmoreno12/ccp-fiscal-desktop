param([ValidatePattern('^[a-p]{32}$')][string]$ExtensionId = 'gmahcldhgmealkkmlomhdpinadjejiih')
$ErrorActionPreference = 'Stop'
$exe = Join-Path $PSScriptRoot 'CCP-Bridge-Host.exe'
if (!(Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Componente local não encontrado.' }
$manifest = Join-Path $PSScriptRoot 'native-manifest.json'
$origins = @("chrome-extension://gmahcldhgmealkkmlomhdpinadjejiih/", "chrome-extension://$ExtensionId/")
# Preserve previously registered valid IDs for existing installations.
if (Test-Path -LiteralPath $manifest) {
    try {
        $previous = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
        foreach ($origin in $previous.allowed_origins) {
            if ($origin -match '^chrome-extension://[a-p]{32}/$') { $origins += $origin }
        }
    } catch {}
}
$json = @{name='br.com.ccp.fiscal_bridge';description='CCP Fiscal Bridge';path=$exe;type='stdio';allowed_origins=@($origins | Select-Object -Unique)} | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText($manifest, $json, (New-Object System.Text.UTF8Encoding($false)))
$key='HKCU:\Software\Google\Chrome\NativeMessagingHosts\br.com.ccp.fiscal_bridge'
New-Item -Path $key -Force | Out-Null
Set-Item -Path $key -Value $manifest
Write-Host 'Bridge registrada automaticamente.'
