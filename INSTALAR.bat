@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1"
if errorlevel 1 (
 echo.
 echo Falha na instalacao. Envie o arquivo instalacao.log para o suporte.
 echo Pasta: %LOCALAPPDATA%\CCP-NFSe
 pause
 exit /b 1
)
exit /b 0
