@echo off
title WynBoard - Hermes gateway (keep this window open)
echo Starting WynBoard (Hermes gateway in WSL). Keep this window open.
wsl -d Ubuntu -u root -- bash -c "tr -d '\r' < /mnt/d/obsidian/start-board.sh > /tmp/start-board.sh && bash /tmp/start-board.sh"
pause
