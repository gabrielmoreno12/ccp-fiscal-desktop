$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    python -m PyInstaller --noconfirm --clean --paths .. --onefile --console --name CCP-Bridge-Host native_host.py
    if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
    Copy-Item -LiteralPath 'dist/CCP-Bridge-Host.exe' -Destination '.' -Force
} finally { Pop-Location }
