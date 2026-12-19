$ErrorActionPreference = 'Stop'
$root = Join-Path ([IO.Path]::GetTempPath()) ('ccp-shortcut-test-' + [Guid]::NewGuid().ToString('N'))
try {
    $icons = New-Item -ItemType Directory (Join-Path $root 'install\icons') -Force
    $links = New-Item -ItemType Directory (Join-Path $root 'links') -Force
    $install = $icons.Parent.FullName
    $exe = Join-Path $install 'CCP-NFSe.exe'
    $other = Join-Path $install 'other.exe'
    New-Item -ItemType File $exe,$other | Out-Null
    $icon = Join-Path $icons.FullName 'ccp-fiscal-brand-v2.ico'
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot '..\ccp.ico') -Destination $icon
    $shell = New-Object -ComObject WScript.Shell
    foreach ($name in @('CCP NFS-e','Pin CCP','Other')) {
        $lnk = $shell.CreateShortcut((Join-Path $links.FullName "$name.lnk"))
        $lnk.TargetPath = $(if ($name -eq 'Other') { $other } else { $exe })
        $lnk.Arguments = '--preserve'
        $lnk.IconLocation = "$other,0"
        $lnk.Save()
    }
    & (Join-Path $PSScriptRoot '..\installer\update-shortcut-icons.ps1') -InstallDir $install -ShortcutDirs @($links.FullName) -SkipShellNotify
    foreach ($name in @('CCP NFS-e','Pin CCP','Other')) {
        $lnk = $shell.CreateShortcut((Join-Path $links.FullName "$name.lnk"))
        $expected = $(if ($name -eq 'Other') { "$other,0" } else { "$icon,0" })
        if (($lnk.IconLocation -replace ',\s+',',') -ne $expected -or $lnk.Arguments -ne '--preserve') { throw "Incorrect shortcut: $name" }
    }
    Write-Host 'Shortcut icon update passed.'
} finally {
    Remove-Item -LiteralPath $root -Recurse -Force
}
