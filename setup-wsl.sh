#!/usr/bin/env bash
# WynBoard setup inside WSL2 (Ubuntu). Started by run-setup-wsl.bat on Windows.
# Hermes runs here because Windows Smart App Control blocks its native Python.
# Safe to run again. Cost: $0.
set -uo pipefail
ROOT=/mnt/d/obsidian
VAULT="$ROOT/vault"
BOARD=wynboard
HUMAN=Daim
TARGET_REPO=https://github.com/daimzakriya/RFP-Triage-Agent-v2.git
WORK="$HOME/wynboard-work"
AGENTS=(builder reviewer user-voice)

step() { printf '\n\033[36m[%s] %s\033[0m\n' "$1" "$2"; }
ok()   { printf '    \033[32mOK\033[0m  %s\n' "$1"; }
warn() { printf '    \033[33m!!\033[0m  %s\n' "$1"; }
die()  { printf '\n\033[31mSTOPPED: %s\033[0m\n' "$1"; exit 1; }

step 1 "Linux tools (git, curl, GitHub CLI, Node.js). (running as root inside WSL, no password needed)"
need=()
for c in git curl gh node; do command -v $c >/dev/null || need+=($c); done
if ((${#need[@]})); then
  sudo apt-get update -y || die "apt update failed"
  sudo apt-get install -y git curl ca-certificates gnupg || die "apt install failed"
  if ! command -v gh >/dev/null; then
    curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg | sudo dd of=/usr/share/keyrings/githubcli-archive-keyring.gpg status=none
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | sudo tee /etc/apt/sources.list.d/github-cli.list >/dev/null
    sudo apt-get update -y && sudo apt-get install -y gh || die "GitHub CLI install failed"
  fi
  if ! command -v node >/dev/null || [ "$(node -v | cut -c2- | cut -d. -f1)" -lt 20 ]; then
    curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt-get install -y nodejs || die "Node.js install failed"
  fi
fi
git config --global core.autocrlf input
ok "git $(git --version | cut -d' ' -f3), gh, node $(node -v)"

step 2 "GitHub sign-in (reusing the Windows GitHub CLI login)"
if ! gh auth status >/dev/null 2>&1; then
  WINGH="/mnt/c/Program Files/GitHub CLI/gh.exe"
  if [ -x "$WINGH" ] && TOKEN=$("$WINGH" auth token 2>/dev/null | tr -d '\r') && [ -n "$TOKEN" ]; then
    echo "$TOKEN" | gh auth login --with-token || die "gh login with Windows token failed"
  else
    warn "Open https://github.com/login/device in your browser and enter the code shown."
    gh auth login --hostname github.com --git-protocol https --web </dev/tty || die "GitHub sign-in failed"
  fi
fi
gh auth setup-git >/dev/null 2>&1
git config --global user.name  >/dev/null || git config --global user.name  "$(gh api user -q .login)"
git config --global user.email >/dev/null || git config --global user.email "$(gh api user -q .id)+$(gh api user -q .login)@users.noreply.github.com"
ok "signed in as $(gh api user -q .login)"

step 3 "Hermes Agent (free, open source, MIT)"
export PATH="$HOME/.local/bin:$PATH"
if ! command -v hermes >/dev/null; then
  curl -fsSL https://hermesagent.com/install.sh | bash -s -- --non-interactive || die "Hermes install failed"
  hash -r
  export PATH="$HOME/.local/bin:$HOME/.hermes/bin:$PATH"
fi
command -v hermes >/dev/null || die "hermes not on PATH after install; close this window and run run-setup-wsl.bat again"
ok "$(hermes --version 2>/dev/null | head -1)"
HH="${HERMES_HOME:-$HOME/.hermes}"

step 4 "Cloning the repo the agents work on (inside Linux, for speed)"
mkdir -p "$WORK"
REPO="$WORK/RFP-Triage-Agent-v2"
if [ -d "$REPO/.git" ]; then git -C "$REPO" pull --ff-only -q; else git clone -q "$TARGET_REPO" "$REPO" || die "clone failed"; fi
ok "$REPO"

step 5 "Hermes Kanban board '$BOARD'"
hermes kanban init >/dev/null 2>&1
if hermes kanban boards list 2>/dev/null | grep -qw "$BOARD"; then
  hermes kanban boards set-default-workdir "$BOARD" "$REPO" >/dev/null
else
  hermes kanban boards create "$BOARD" --name WynBoard --icon W \
    --description "Obsidian-driven agent project board" --default-workdir "$REPO" || die "board create failed"
fi
ok "board '$BOARD' -> tasks get a git worktree of $REPO"

step 6 "Installing the three agents as Hermes profiles"
for a in "${AGENTS[@]}"; do
  rm -rf "/tmp/wynboard-$a" && cp -r "$ROOT/agents/$a" "/tmp/wynboard-$a"
  find "/tmp/wynboard-$a" -type f \( -name '*.md' -o -name '*.yaml' \) -exec sed -i 's/\r$//' {} +
  hermes profile install "/tmp/wynboard-$a" --yes --force || die "installing agent $a failed"
  ok "agent $a"
done

step 7 "Free API keys -> each agent's own .env (never committed)"
KEYFILE="$ROOT/gemini-key.txt"
if [ -z "${GEMINI_API_KEY:-}" ] && [ -s "$KEYFILE" ]; then
  GEMINI_API_KEY=$(tr -d ' \r\n' < "$KEYFILE"); ok "read Gemini key from gemini-key.txt"
fi
if [ -z "${GEMINI_API_KEY:-}" ]; then
  read -rsp "    Paste your Gemini API key (hidden) and press Enter: " GEMINI_API_KEY </dev/tty; echo
fi
OPENROUTER_API_KEY=""
GHT=$(gh auth token)
for a in "${AGENTS[@]}"; do
  f="$HH/profiles/$a/.env"; mkdir -p "$(dirname "$f")"
  { echo "GEMINI_API_KEY=$GEMINI_API_KEY"
    [ -n "$OPENROUTER_API_KEY" ] && echo "OPENROUTER_API_KEY=$OPENROUTER_API_KEY"
    [ "$a" != user-voice ] && echo "GH_TOKEN=$GHT"; } > "$f"
  chmod 600 "$f"; ok "$a/.env"
done
# the key now lives only in the agents' .env files inside WSL; blank the Windows copy
[ -f "$KEYFILE" ] && : > "$KEYFILE" && ok "cleared gemini-key.txt"

step 8 "Obsidian plugins (Kanban + Dataview, MIT)"
for spec in "obsidian-kanban mgmeyers/obsidian-kanban" "dataview blacksmithgu/obsidian-dataview"; do
  set -- $spec; d="$VAULT/.obsidian/plugins/$1"; mkdir -p "$d"
  for f in main.js manifest.json styles.css; do
    curl -fsSL "https://github.com/$2/releases/latest/download/$f" -o "$d/$f" || [ $f = styles.css ] || die "plugin $1 download failed"
  done; ok "$1"
done

step 9 "Vault bridge as a script-only Hermes cron job (no LLM, 0 tokens)"
mkdir -p "$HH/scripts"
tr -d '\r' < "$ROOT/bridge/wynboard_bridge.py" > "$HH/scripts/wynboard_bridge.py"
cat > "$HH/scripts/wynboard.json" <<JSON
{"vault": "$VAULT", "board": "$BOARD", "human": "$HUMAN", "default_assignee": "builder", "reviewer": "reviewer", "user_voice": "user-voice"}
JSON
hermes cron list 2>/dev/null | grep -q wynboard-bridge || \
  hermes cron create "every 1m" --no-agent --script wynboard_bridge.py --name wynboard-bridge || die "cron create failed"
ok "bridge runs every minute: Obsidian <-> Hermes Kanban"

printf '\n\033[32mWynBoard is ready.\033[0m Starting the Hermes gateway now (dispatcher + scheduler).\n'
printf 'Keep this window open while the board runs. Next time, double-click start-board.bat.\n\n'
exec hermes gateway run
