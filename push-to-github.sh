#!/usr/bin/env bash
export PATH="/root/.local/bin:/usr/local/bin:/usr/bin:/bin"
cd /mnt/d/obsidian || exit 1
{
echo "=== $(date '+%F %T') push WynBoard"
git config --global --add safe.directory /mnt/d/obsidian
git config --global core.autocrlf input
[ -d .git ] || git init -q -b main
git add -A
git commit -qm "WynBoard: Obsidian agent project board run by Hermes (Builder, Reviewer, User Voice)" || echo "(nothing new to commit)"
gh repo view daimzakriya/WynBoard >/dev/null 2>&1 || gh repo create daimzakriya/WynBoard --public \
  --description "Agent project board in Obsidian, run by Hermes Agent: Builder + Reviewer + User Voice. Cost: \$0." 
git remote get-url origin >/dev/null 2>&1 || git remote add origin https://github.com/daimzakriya/WynBoard.git
git push -u origin main 2>&1 | tail -3
echo "--- files in repo:"; git ls-files | head -60
} > /mnt/d/obsidian/push-log.txt 2>&1
