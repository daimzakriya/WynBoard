# WynBoard: an agent project board in Obsidian, run by Hermes

WynBoard is a project board that assigns work to AI agents. You write a rough spec
on an **Obsidian** kanban board. A **Builder** agent plans it, asks you questions,
builds it and opens a pull request. A **Reviewer** agent checks the PR against the
spec. The card finishes in **Human review**, where you make the final call.

The agents run on the free, open-source **Hermes Agent** harness by Nous Research.
Nothing is copy-pasted between apps, and the whole setup costs **$0**.

```
💡 Rough spec → 📋 To do → 🤖 In progress (agent) ⇄ ❓ Needs you → 🔍 Agent review → 👤 Human review → ✅ Done
                               Builder                  you / User Voice   Reviewer                  you
```

## How it fits together

```mermaid
flowchart LR
  subgraph Obsidian["Obsidian vault (what you see)"]
    B[Board.md<br/>Kanban plugin]
    N[Tasks/*.md<br/>spec · your reply · activity log]
    D[Dashboard.md<br/>Dataview]
  end
  subgraph Hermes["Hermes Agent (free, MIT)"]
    BR[wynboard_bridge.py<br/>script-only cron, every 1 min, 0 tokens]
    K[(Hermes Kanban<br/>board 'wynboard')]
    DSP[Dispatcher<br/>inside the gateway]
    A1[🛠 Builder profile]
    A2[🔍 Reviewer profile]
    A3[🗣 User Voice profile]
  end
  GH[(GitHub PR)]
  B <--> BR
  N <--> BR
  BR <--> K
  K --> DSP
  DSP --> A1 & A2 & A3
  A1 -- kanban_request_review --> K
  A2 -- kanban_complete / kanban_request_changes --> K
  A1 -- gh pr create --> GH
  A2 -- gh pr review --> GH
```

- **The board engine is Hermes Kanban.** Each card is a row in Hermes' own SQLite task
  board. The Hermes dispatcher spawns the agent a card is assigned to, and the agents
  move cards with Hermes' built-in `kanban_*` tools (`kanban_comment`, `kanban_block`,
  `kanban_request_review`, `kanban_request_changes`, `kanban_complete`).
- **Obsidian is the board you use.** `bridge/wynboard_bridge.py` runs inside Hermes as
  a script-only cron job (no LLM, zero tokens) every minute and syncs both ways:
  - **From you to Hermes:** dragging a card to *To do* creates the Hermes card. Text you
    write under *Your reply* in a task note becomes a comment on the card, and unblocks
    it if an agent was waiting on you. Dragging *Human review → Done* is your sign-off.
    Writing feedback on a card in *Human review*, or dragging it back to *To do*,
    creates a follow-up round for Builder on the same PR.
  - **From Hermes to you:** each task note gets the live status, the agent working on it,
    the PR link and a readable activity log (plan, questions, answers, reviews and
    handoffs). `Board.md` is redrawn with every card in its current lane.
- **Agent-to-agent handoffs are explicit.** Builder hands to Reviewer with
  `kanban_request_review(reviewer="reviewer")`. Reviewer either sends the card back with
  numbered fixes (`kanban_request_changes`) or approves it into Human review
  (`kanban_complete`, `verdict: approve`). Neither agent can merge.

## The agents

| Agent | Hermes profile | Job | Terminal call |
|---|---|---|---|
| 🛠 **Builder** | `agents/builder` | Reads the spec, posts a `PLAN:`, asks questions if needed, builds in a git worktree, opens a PR | `kanban_request_review` → Reviewer |
| 🔍 **Reviewer** | `agents/reviewer` | Reads the diff, runs the repo's checks, scores each acceptance criterion, reviews on GitHub | `kanban_request_changes` → Builder, or `kanban_complete` → Human review |
| 🗣 **User Voice** | `agents/user-voice` | Answers as a WynBid user (a bid manager) when an agent writes `@user-voice <question>` | `kanban_complete`; the bridge posts the answer on the parent card |

Each folder is a Hermes **agent distribution**: `SOUL.md` (role and rules),
`config.yaml` (free model + free fallback), `skills/` (checklists) and
`distribution.yaml` (manifest and required keys). They install with
`hermes profile install ./agents/<name>`.

## Creative extras

- **A specialist agent you can tag in.** If Builder needs real-user input, it writes
  `@user-voice <question>` in its question. The bridge routes that to User Voice as a
  child card, posts the answer back to Builder's card and unblocks it. This mirrors the
  specialist step in Notion's "Orchestrate Any Agent" demo.
- **The bridge is itself a Hermes job,** so one gateway runs everything: the dispatcher,
  the agents and the sync. Ticks with nothing to do cost nothing.
- **Human review can send work back.** Your feedback starts a new round on the same
  branch and PR. The note keeps the whole history, round by round.
- **A live Dataview dashboard** (`Dashboard.md`) shows what needs you, which agents are
  working and what has shipped. Each agent page lists its own cards.
- **Agents ship as git distributions,** so anyone can install the same three agents
  with one command each.

## Setup (Windows 10/11, Hermes inside WSL2)

Hermes runs inside WSL2 (Ubuntu), the Linux environment Hermes officially supports on
Windows. The native Windows installer works too, but Windows **Smart App Control**
blocks the unsigned Python it installs, so WSL keeps that security feature on.
Obsidian stays a normal Windows app and opens the vault on `D:`. The bridge in WSL
reads and writes the same files through `/mnt/d/...`.

Requirements (all free): Obsidian, GitHub CLI signed in on Windows, WSL2, and a free
[Google AI Studio](https://aistudio.google.com/apikey) key.

1. Double-click **`run-setup-wsl.bat`**. It:
   1. installs Ubuntu for WSL if it is missing (`wsl --install -d Ubuntu --no-launch`),
   2. installs git, GitHub CLI and Node.js inside Ubuntu, and reuses your Windows `gh` login,
   3. installs Hermes Agent (`curl -fsSL https://hermesagent.com/install.sh | bash`),
   4. clones the target repo (WynBid) and creates the Hermes Kanban board `wynboard`, whose tasks get a git worktree of it,
   5. installs the three agents as Hermes profiles and writes each one's `.env` (it asks for your Gemini key),
   6. downloads the Obsidian Kanban and Dataview plugins into the vault,
   7. installs the bridge as a script-only cron job that runs every minute,
   8. starts the Hermes gateway, which runs the dispatcher and the scheduler. Keep that window open.
2. Open `vault/` in Obsidian (Open folder as vault) and trust its plugins.
3. Next time, double-click **`start-board.bat`** to start the gateway again.

`setup.ps1` / `run-setup.bat` are the native-Windows path, for machines without Smart App Control.

### Run a task

1. Open **Board**. Drag **Copy bid summary button** from *Rough spec* to *To do*.
2. Within a minute the card is in *In progress (agent)*, and Builder's plan appears in
   the task note.
3. If Builder asks something, the card moves to *Needs you*. Answer under
   **Your reply** in the note.
4. Builder opens a PR. The card moves to *Agent review*, and Reviewer reviews it on GitHub.
5. The card lands in *Human review*. Read the PR, then drag the card to *Done* (and
   merge), or write what to change under **Your reply**.

New tasks: add a card in *Rough spec*, or copy `Templates/Task.md` into `Tasks/`.

### Manual setup (other platforms)

```bash
curl -fsSL https://hermesagent.com/install.sh | bash      # macOS / Linux / WSL2
hermes kanban init
hermes kanban boards create wynboard --default-workdir /path/to/target-repo
for a in builder reviewer user-voice; do hermes profile install ./agents/$a --yes; done
# put GEMINI_API_KEY (+ GH_TOKEN for builder/reviewer) in each ~/.hermes/profiles/<agent>/.env
cp bridge/wynboard_bridge.py ~/.hermes/scripts/
echo '{"vault": "/path/to/WynBoard/vault", "board": "wynboard", "human": "You"}' > ~/.hermes/scripts/wynboard.json
hermes cron create "every 1m" --no-agent --script wynboard_bridge.py --name wynboard-bridge
hermes gateway start
```

### Useful commands

```powershell
hermes kanban --board wynboard list      # the engine's view of every card
hermes kanban --board wynboard watch     # live event stream
hermes kanban --board wynboard show <id> # one card: comments, runs, events
hermes kanban log <id>                   # an agent's worker log
hermes dashboard                         # Hermes' own Kanban GUI
```

## Cost: $0

| Piece | Tool | Cost |
|---|---|---|
| Agent harness, Kanban engine, scheduler | Hermes Agent (Nous Research, MIT) | Free |
| Board UI | Obsidian + Kanban plugin + Dataview plugin (MIT) | Free |
| Model | Gemini free tier (Google AI Studio); optional OpenRouter `:free` fallback | Free |
| Code hosting, PRs, reviews | GitHub + GitHub CLI | Free |
| Bridge | Python standard library, run as a script-only cron job (no tokens) | Free |
| Optional public board | Obsidian vault published with Quartz on GitHub Pages | Free |

Free tiers have rate limits. When Gemini returns 429, Hermes falls back to the free
OpenRouter model, and the dispatcher requeues the card without counting a failure.

## Repo layout

```
agents/
  builder/      SOUL.md, config.yaml, distribution.yaml, skills/wynboard-builder
  reviewer/     SOUL.md, config.yaml, distribution.yaml, skills/wynboard-reviewer
  user-voice/   SOUL.md, config.yaml, distribution.yaml
bridge/
  wynboard_bridge.py     Obsidian <-> Hermes Kanban sync (stdlib only)
  test_bridge.py         end-to-end test against a simulated Hermes
vault/                   the Obsidian vault (Board, Tasks, Agents, Dashboard, Templates)
setup-wsl.sh + run-setup-wsl.bat   one-click setup (Hermes in WSL2)
start-board.bat          starts the Hermes gateway (dispatcher + scheduler)
setup.ps1                native-Windows setup (needs Smart App Control off)
```

## Tests

`python bridge/test_bridge.py` runs a task through the whole journey (To do → plan →
question routed to User Voice → answer → review → changes → approval → human review →
send back for changes → sign-off) against a simulated `hermes kanban` CLI, and checks
every lane, note and handoff along the way.

## Security notes

- API keys live only in each agent's own `.env` under the Hermes home. They are
  gitignored and never written to the vault, cards or PRs.
- Agents cannot merge: Builder opens PRs, Reviewer comments, and you merge.
- The bridge only runs `hermes kanban` commands and edits files inside the vault.
