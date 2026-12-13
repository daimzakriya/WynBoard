@echo off
wsl -d Ubuntu -u root -- bash -c "tr -d '\r' < /mnt/d/obsidian/push-to-github.sh > /tmp/push.sh && bash /tmp/push.sh"
type push-log.txt
pause
