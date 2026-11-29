@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup-Wizard.ps1"
set "EXITCODE=%ERRORLEVEL%"
echo.
pause
exit /b %EXITCODE%
