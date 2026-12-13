@echo off
cd /d "%~dp0"
title WynBoard setup (keep open)
echo WynBoard setup (Hermes inside WSL Ubuntu)...
wsl -d Ubuntu -u root -- echo WSLOK 2>nul | find "WSLOK" >nul
if errorlevel 1 (
  echo.
  echo Installing Ubuntu for WSL ^(free, about 5-10 minutes^)...
  wsl --install -d Ubuntu --no-launch
  wsl -d Ubuntu -u root -- echo WSLOK 2>nul | find "WSLOK" >nul
  if errorlevel 1 (
    echo.
    echo Ubuntu did not finish installing. If Windows asked to restart, restart and run this file again.
    pause
    exit /b
  )
)
echo Ubuntu is ready.
wsl -d Ubuntu -u root -- bash -lc "tr -d '\r' < /mnt/d/obsidian/setup-wsl.sh > /tmp/wynboard-setup.sh && bash /tmp/wynboard-setup.sh 2>&1 | tee /mnt/d/obsidian/setup-wsl-log.txt"
echo.
echo Setup stopped. Press any key to close.
pause >nul
