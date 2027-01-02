#define HostName "CCP-Bridge-" + GetDateTimeString("yyyymmddhhnnss", "", "") + ".exe"
[Setup]
RestartApplications=no
AppId=CCP-Fiscal-Desktop
AppName=CCP Fiscal
AppVersion=0.99-beta.18
VersionInfoVersion=0.99.0.7
DefaultDirName={localappdata}\CCP-NFSe\Desktop\dist\CCP-NFSe
DefaultGroupName=CCP Fiscal
PrivilegesRequired=lowest
OutputDir=..\release
OutputBaseFilename=CCP_Fiscal_Setup
SetupIconFile=..\ccp.ico
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
UninstallDisplayIcon={app}\CCP-NFSe.exe
[Files]
Source: "..\ccp.ico"; DestDir: "{app}\icons"; DestName: "ccp-fiscal-brand-v3.ico"; Flags: ignoreversion
Source: "update-shortcut-icons.ps1"; DestDir: "{app}\icons"; Flags: ignoreversion
Source: "..\dist\CCP-NFSe\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\chrome-bridge\CCP-Bridge-Host.exe"; DestName: "{#HostName}"; DestDir: "{app}\bridge"; Flags: ignoreversion
Source: "..\chrome-bridge\register-host.ps1"; DestDir: "{app}\bridge"; Flags: ignoreversion
Source: "..\chrome-bridge\manifest.json"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\background.js"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\popup.html"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\popup.js"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\monitor.html"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\monitor.js"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\appearance.js"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\monitor.css"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\diagnostic.js"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\check-update.js"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\reinf_pdf.js"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\rba-panel.css"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\rba-panel.js"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
Source: "..\chrome-bridge\rba-panel.html"; DestDir: "{app}\bridge\extension-update"; Flags: ignoreversion
[Icons]
Name: "{autoprograms}\CCP Fiscal"; Filename: "{app}\CCP-NFSe.exe"; IconFilename: "{app}\icons\ccp-fiscal-brand-v3.ico"
Name: "{userdesktop}\CCP NFS-e"; Filename: "{app}\CCP-NFSe.exe"; IconFilename: "{app}\icons\ccp-fiscal-brand-v3.ico"
[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File ""{app}\icons\update-shortcut-icons.ps1"" -InstallDir ""{app}"""; Flags: runhidden waituntilterminated
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\bridge\register-host.ps1"" -HostName {#HostName} -ExtensionId gmahcldhgmealkkmlomhdpinadjejiih"; Flags: runhidden waituntilterminated

Filename: "{app}\CCP-NFSe.exe"; Description: "Abrir CCP Fiscal"; Flags: nowait postinstall skipifsilent

[Registry]
Root: HKCU; Subkey: "Software\Google\Chrome\NativeMessagingHosts\br.com.ccp.fiscal_bridge"; Flags: uninsdeletekey
[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
begin
  if (CurStep = ssDone) and (CompareText(ExpandConstant('{param:CCPRESTART|0}'), '1') = 0) then
    if not Exec(ExpandConstant('{app}\CCP-NFSe.exe'), '', ExpandConstant('{app}'), SW_SHOWNORMAL, ewNoWait, ResultCode) then
      MsgBox('Falha ao abrir CCP Fiscal. Erro ' + IntToStr(ResultCode), mbError, MB_OK);
end;
