# Update only shortcuts whose executable is exactly the installed CCP desktop.
param(
    [Parameter(Mandatory=$true)][string]$InstallDir,
    [string[]]$ShortcutDirs,
    [switch]$SkipShellNotify
)
$ErrorActionPreference = 'Stop'
$exe = [IO.Path]::GetFullPath((Join-Path $InstallDir 'CCP-NFSe.exe'))
$icon = [IO.Path]::GetFullPath((Join-Path $InstallDir 'icons\ccp-fiscal-brand-v2.ico'))
if (!(Test-Path -LiteralPath $exe -PathType Leaf) -or !(Test-Path -LiteralPath $icon -PathType Leaf)) {
    Write-Warning 'CCP icon or executable not found.'
    return
}
if (!$ShortcutDirs) {
    $ShortcutDirs = @(
        [Environment]::GetFolderPath('DesktopDirectory'),
        [Environment]::GetFolderPath('Programs'),
        (Join-Path $env:APPDATA 'Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar')
    )
}
$changed = @()
$shell = New-Object -ComObject WScript.Shell
foreach ($dir in ($ShortcutDirs | Select-Object -Unique)) {
    if (!$dir -or !(Test-Path -LiteralPath $dir -PathType Container)) { continue }
    # Recurse only inside the Programs folder (not the user's Desktop).
    $recursive = $dir -eq [Environment]::GetFolderPath('Programs')
    $links = Get-ChildItem -LiteralPath $dir -Filter '*.lnk' -File -Recurse:$recursive -ErrorAction SilentlyContinue
    foreach ($link in $links) {
        try {
            $shortcut = $shell.CreateShortcut($link.FullName)
            if (!$shortcut.TargetPath) { continue }
            $target = [IO.Path]::GetFullPath([Environment]::ExpandEnvironmentVariables($shortcut.TargetPath))
            if (![String]::Equals($target, $exe, [StringComparison]::OrdinalIgnoreCase)) { continue }
            $shortcut.IconLocation = "$icon,0"
            $shortcut.Save()
            $changed += $link.FullName
        } catch {
            Write-Warning ('Could not refresh CCP shortcut: ' + $link.Name)
        }
    }
}
if (!$SkipShellNotify) {
    try {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class CcpShellIconNotify {
    [DllImport("shell32.dll", CharSet=CharSet.Unicode)]
    public static extern void SHChangeNotify(int eventId, uint flags, IntPtr item1, IntPtr item2);
    public static void Update(string path) {
        IntPtr value = Marshal.StringToHGlobalUni(path);
        try { SHChangeNotify(0x00002000, 0x00002005, value, IntPtr.Zero); }
        finally { Marshal.FreeHGlobal(value); }
    }
}
'@
        foreach ($item in ($changed + @($exe,$icon))) { [CcpShellIconNotify]::Update($item) }
        # Tell Explorer to refresh cached icon associations without clearing files or restarting Explorer.
        [CcpShellIconNotify]::SHChangeNotify(0x08000000, 0x00002000, [IntPtr]::Zero, [IntPtr]::Zero)
    } catch { Write-Warning 'Windows shell icon refresh is unavailable.' }
}
