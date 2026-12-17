[Setup]
AppId=CCP-Fiscal-Desktop
AppName=CCP Fiscal
AppVersion=0.33-beta.11
VersionInfoVersion=0.33.0.11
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
[Icons]
Name: "{autoprograms}\CCP Fiscal"; Filename: "{app}\CCP-NFSe.exe"
Name: "{userdesktop}\CCP NFS-e"; Filename: "{app}\CCP-NFSe.exe"
[Run]
Filename: "{app}\CCP-NFSe.exe"; Description: "Abrir CCP Fiscal"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
begin
  if (CurStep = ssDone) and (CompareText(ExpandConstant('{param:CCPRESTART|0}'), '1') = 0) then
    Exec(ExpandConstant('{app}\CCP-NFSe.exe'), '', ExpandConstant('{app}'), SW_SHOWNORMAL, ewNoWait, ResultCode);
end;
