<#
  WynBoard setup for Windows 10/11 (PowerShell). Run from the repo folder:

      powershell -ExecutionPolicy Bypass -File .\setup.ps1

  Safe to run again: every step checks what is already there.
  Cost: $0. Every tool here is free (Hermes Agent: MIT, Obsidian: free for personal
  use, Kanban + Dataview plugins: MIT, Gemini free tier, GitHub free).
#>
param(
  [string]$TargetRepo = "https://github.com/daimzakriya/RFP-Triage-Agent-v2.git",
  [string]$BoardSlug  = "wynboard",
  [string]$Human      = "Daim"
)
# Continue, not Stop: in Windows PowerShell 5.1, Stop turns any stderr line from a native
# tool (gh, git, hermes) into a fatal error. Every step checks $LASTEXITCODE instead.
$ErrorActionPreference = "Continue"
$Root  = Split-Path -Parent $MyInvocation.MyCommand.Path
$Vault = Join-Path $Root "vault"
$Agents = @("builder", "reviewer", "user-voice")
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Step($n, $text) { Write-Host "`n[$n] $text" -ForegroundColor Cyan }
function Ok($text)       { Write-Host "    OK  $text" -ForegroundColor Green }
function Warn($text)     { Write-Host "    !!  $text" -ForegroundColor Yellow }
function Have($cmd)      { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
              [Environment]::GetEnvironmentVariable("Path", "User")
}

# ---------------------------------------------------------------------------
Step 1 "Checking free prerequisites (installing any that are missing with winget)"
$need = @(
  @{ cmd = "git";  id = "Git.Git";           name = "Git for Windows" },
  @{ cmd = "gh";   id = "GitHub.cli";        name = "GitHub CLI" },
  @{ cmd = "node"; id = "OpenJS.NodeJS.LTS"; name = "Node.js LTS" }
)
foreach ($t in $need) {
  if (-not (Have $t.cmd)) {
    Warn "$($t.name) is missing, installing it now (free)..."
    & winget install --id $t.id -e --silent --accept-source-agreements --accept-package-agreements
    Refresh-Path
    if (-not (Have $t.cmd)) {
      # winget installs GitHub CLI here; add it for this session if PATH has not caught up
      foreach ($d in @("$env:ProgramFiles\GitHub CLI", "$env:LOCALAPPDATA\Programs\GitHub CLI", "$env:ProgramFiles\Git\cmd", "$env:ProgramFiles\nodejs")) {
        if (Test-Path $d) { $env:Path += ";$d" }
      }
    }
    if (-not (Have $t.cmd)) { throw "$($t.name) installed but is not on PATH yet. Close this window and run run-setup.bat again." }
    Ok "$($t.name) installed"
  }
}
& gh auth status *> $null
if ($LASTEXITCODE -ne 0) {
  Warn "Sign in to GitHub: a browser opens. Copy the one-time code shown below into it."
  & gh auth login --hostname github.com --git-protocol https --web
  & gh auth status *> $null
  if ($LASTEXITCODE -ne 0) { throw "GitHub sign-in did not finish. Run run-setup.bat again." }
}
Ok "git, gh (signed in) and node are installed"
$obsidian = Test-Path "$env:LOCALAPPDATA\Programs\Obsidian\Obsidian.exe"
if (-not $obsidian) {
  Warn "Obsidian is missing, installing it now (free)..."
  & winget install --id Obsidian.Obsidian -e --silent --accept-source-agreements --accept-package-agreements
}
Ok "Obsidian is installed"

# ---------------------------------------------------------------------------
Step 2 "Installing Hermes Agent (free, open source, MIT)"
if (-not (Have hermes)) {
  & ([scriptblock]::Create((Invoke-RestMethod https://hermesagent.com/install.ps1))) -NonInteractive
  Refresh-Path
}
if (-not (Have hermes)) { throw "hermes is not on PATH yet. Open a new PowerShell window and run setup.ps1 again." }
Ok ("hermes " + ((& hermes --version) -join " "))
$HermesHome = if ($env:HERMES_HOME) { $env:HERMES_HOME } else { Join-Path $env:LOCALAPPDATA "hermes" }
if (-not (Test-Path $HermesHome)) { $HermesHome = Join-Path $HOME ".hermes" }
Ok "Hermes home: $HermesHome"

# ---------------------------------------------------------------------------
Step 3 "Cloning the repo the agents will work on"
$Work = Join-Path $Root "workspaces"
New-Item -ItemType Directory -Force -Path $Work | Out-Null
$RepoName = [IO.Path]::GetFileNameWithoutExtension($TargetRepo)
$RepoDir = Join-Path $Work $RepoName
if (-not (Test-Path (Join-Path $RepoDir ".git"))) {
  git clone $TargetRepo $RepoDir
  if ($LASTEXITCODE -ne 0) { throw "Could not clone $TargetRepo" }
} else {
  git -C $RepoDir pull --ff-only
}
Ok "Target repo: $RepoDir"

# ---------------------------------------------------------------------------
Step 4 "Creating the Hermes Kanban board '$BoardSlug'"
& hermes kanban init | Out-Null
$boards = (& hermes kanban boards list) -join "`n"
if ($boards -notmatch "\b$BoardSlug\b") {
  & hermes kanban boards create $BoardSlug --name "WynBoard" --icon "W" `
      --description "Obsidian-driven agent project board" --default-workdir $RepoDir
} else {
  & hermes kanban boards set-default-workdir $BoardSlug $RepoDir | Out-Null
}
Ok "Board '$BoardSlug' -> new tasks get a git worktree of $RepoName"

# ---------------------------------------------------------------------------
Step 5 "Installing the three agents as Hermes profiles"
foreach ($a in $Agents) {
  & hermes profile install (Join-Path $Root "agents\$a") --yes --force
  if ($LASTEXITCODE -ne 0) { throw "Installing agent '$a' failed." }
  Ok "agent '$a' installed"
}

# ---------------------------------------------------------------------------
Step 6 "Adding free API keys to each agent's own .env (never committed)"
function Read-Secret($prompt) {
  $s = Read-Host $prompt -AsSecureString
  [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
}
$gem = $env:GEMINI_API_KEY
if (-not $gem) { $gem = Read-Secret "Gemini API key (free at https://aistudio.google.com/apikey)" }
$orKey = $env:OPENROUTER_API_KEY
if ($null -eq $orKey) { $orKey = Read-Secret "OpenRouter key for free fallback models (optional, press Enter to skip)" }
$ghToken = (& gh auth token).Trim()
foreach ($a in $Agents) {
  $envFile = Join-Path $HermesHome "profiles\$a\.env"
  $lines = @("GEMINI_API_KEY=$gem")
  if ($orKey) { $lines += "OPENROUTER_API_KEY=$orKey" }
  if ($a -ne "user-voice") { $lines += "GH_TOKEN=$ghToken" }
  [IO.File]::WriteAllText($envFile, ($lines -join "`n") + "`n", $Utf8NoBom)
  Ok "$a/.env written"
}

# ---------------------------------------------------------------------------
Step 7 "Installing the Obsidian plugins (Kanban + Dataview, both free/MIT)"
$plugins = @{
  "obsidian-kanban" = "https://github.com/mgmeyers/obsidian-kanban/releases/latest/download"
  "dataview"        = "https://github.com/blacksmithgu/obsidian-dataview/releases/latest/download"
}
foreach ($id in $plugins.Keys) {
  $dir = Join-Path $Vault ".obsidian\plugins\$id"
  New-Item -ItemType Directory -Force -Path $dir | Out-Null
  foreach ($f in @("main.js", "manifest.json", "styles.css")) {
    try { Invoke-WebRequest "$($plugins[$id])/$f" -OutFile (Join-Path $dir $f) -UseBasicParsing }
    catch { if ($f -ne "styles.css") { throw } }
  }
  Ok "$id"
}

# ---------------------------------------------------------------------------
Step 8 "Installing the vault bridge as a Hermes script-only cron job (no LLM, 0 tokens)"
$Scripts = Join-Path $HermesHome "scripts"
New-Item -ItemType Directory -Force -Path $Scripts | Out-Null
Copy-Item (Join-Path $Root "bridge\wynboard_bridge.py") $Scripts -Force
$cfg = @{ vault = $Vault; board = $BoardSlug; human = $Human; default_assignee = "builder";
          reviewer = "reviewer"; user_voice = "user-voice" } | ConvertTo-Json
[IO.File]::WriteAllText((Join-Path $Scripts "wynboard.json"), $cfg, $Utf8NoBom)
$jobs = (& hermes cron list) -join "`n"
if ($jobs -notmatch "wynboard-bridge") {
  & hermes cron create "every 1m" --no-agent --script wynboard_bridge.py --name wynboard-bridge
  if ($LASTEXITCODE -ne 0) { throw "Could not create the wynboard-bridge cron job." }
}
Ok "Bridge runs every minute: Obsidian <-> Hermes Kanban"

# ---------------------------------------------------------------------------
Step 9 "Starting the Hermes gateway (runs the Kanban dispatcher and the cron scheduler)"
$env:HERMES_GATEWAY_INSTALL_START_ON_LOGIN = "0"
& hermes gateway start
& hermes gateway status

Write-Host "`nWynBoard is ready." -ForegroundColor Green
Write-Host @"
Next:
  1. Open Obsidian > Open folder as vault > $Vault
     (trust the vault's plugins when asked, so Kanban and Dataview turn on)
  2. Open 'Board'. Drag 'Copy bid summary button' from Rough spec to To do.
  3. Within a minute Builder picks it up. Watch the card move, answer
     questions under 'Your reply' in the task note, and sign off in Human review.

Useful:
  hermes kanban --board $BoardSlug list        # the engine's view
  hermes kanban --board $BoardSlug watch       # live event stream
  hermes dashboard                             # Hermes' own Kanban GUI
"@
