[Setup]
AppId=CCP-Fiscal-Desktop
AppName=CCP Fiscal
AppVersion=0.35-beta.34
VersionInfoVersion=0.35.0.34
DefaultDirName={localappdata}\CCP-NFSe\Desktop\dist\CCP-NFSe
DefaultGroupName=CCP Fiscal
PrivilegesRequired=lowest
OutputDir=..\release
OutputBaseFilename=CCP_Fiscal_Setup
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
UninstallDisplayIcon={app}\CCP-NFSe.exe
[Files]
Source: "..\dist\CCP-NFSe\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\chrome-bridge\CCP-Bridge-Host.exe"; DestDir: "{app}\bridge"; Flags: ignoreversion
Source: "..\chrome-bridge\register-host.ps1"; DestDir: "{app}\bridge"; Flags: ignoreversion
Source: "..\chrome-bridge\manifest.json"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\background.js"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\popup.html"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\popup.js"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\monitor.html"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\monitor.js"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
[Icons]
Name: "{autoprograms}\CCP Fiscal"; Filename: "{app}\CCP-NFSe.exe"
Name: "{userdesktop}\CCP NFS-e"; Filename: "{app}\CCP-NFSe.exe"
[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\bridge\register-host.ps1"" -ExtensionId gmahcldhgmealkkmlomhdpinadjejiih"; Flags: runhidden waituntilterminated

Filename: "{app}\CCP-NFSe.exe"; Description: "Abrir CCP Fiscal"; Flags: nowait postinstall skipifsilent

[Registry]
Root: HKCU; Subkey: "Software\Google\Chrome\NativeMessagingHosts\br.com.ccp.fiscal_bridge"; Flags: uninsdeletekey
[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
begin
  if (CurStep = ssDone) and (CompareText(ExpandConstant('{param:CCPRESTART|0}'), '1') = 0) then
    Exec(ExpandConstant('{app}\CCP-NFSe.exe'), '', ExpandConstant('{app}'), SW_SHOWNORMAL, ewNoWait, ResultCode);
end;
