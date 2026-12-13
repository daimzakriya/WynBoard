@echo off
cd /d "%~dp0"
echo Running WynBoard setup...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Transcript -Path '%~dp0setup-log.txt' -Force | Out-Null; & '%~dp0setup.ps1'; Stop-Transcript | Out-Null"
echo.
echo Setup finished. Press any key to close.
pause >nul
