"""WynBoard bridge: keeps an Obsidian vault and the Hermes Kanban board in sync.

Hermes runs this file as a script-only cron job (no LLM, zero tokens) every minute:

    hermes cron create "every 1m" --no-agent --script wynboard_bridge.py --name wynboard-bridge

Obsidian is what the human sees and edits. Hermes Kanban is the engine that assigns
cards to agents, spawns them and records every handoff. The bridge is the only thing
that talks to both, so no context is ever copy-pasted between apps.

Human -> Hermes (read from the vault each tick)
  * A card dragged into "To do" (or a note whose `lane:` is "To do") becomes a Hermes
    task assigned to the note's `assignee` (default: builder).
  * Text written under "## Your reply" in a task note is posted to the card as a
    comment by the human. If the card was blocked on a question, it is unblocked.
  * A card dragged from "Human review" to "Done" (or `human_approved: true`) is the
    human sign-off.
  * Reply text on a card in "Human review" (or dragging it back to "To do") means
    "changes please": a follow-up task is created for Builder with the feedback.
  * A plain-text card typed straight onto the board becomes a new task note.

Hermes -> human (written into the vault each tick)
  * Each task note gets its status, assignee, PR link and a readable activity log
    (plan, questions, answers, reviews, handoffs).
  * Board.md (Obsidian Kanban plugin format) is regenerated with every card in the
    lane that matches its Hermes status.
  * Agent-created cards (for example User Voice questions) get their own notes.

Agent -> agent
  * A blocked card whose question contains `@user-voice ...` is routed to the
    User Voice agent as a child card. Its answer is posted back to the parent card,
    and the parent is unblocked once every question it asked has an answer.

Standard library only. Configuration: wynboard.json next to this script, or the
WYNBOARD_VAULT environment variable.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional

# ---------------------------------------------------------------------------
# Lanes
# ---------------------------------------------------------------------------
L_SPEC = "💡 Rough spec"
L_TODO = "📋 To do"
L_RUN = "🤖 In progress (agent)"
L_ASK = "❓ Needs you"
L_REVIEW = "🔍 Agent review"
L_HUMAN = "👤 Human review"
L_DONE = "✅ Done"
LANES = [L_SPEC, L_TODO, L_RUN, L_ASK, L_REVIEW, L_HUMAN, L_DONE]

# Short names a human can type in a note's `lane:` field.
LANE_ALIASES = {
    "rough spec": L_SPEC, "spec": L_SPEC, "backlog": L_SPEC, "idea": L_SPEC,
    "to do": L_TODO, "todo": L_TODO, "ready": L_TODO,
    "in progress": L_RUN, "in progress (agent)": L_RUN, "running": L_RUN,
    "needs you": L_ASK, "blocked": L_ASK, "questions": L_ASK,
    "agent review": L_REVIEW, "review": L_REVIEW,
    "human review": L_HUMAN,
    "done": L_DONE,
}

ACTIVITY_START = "<!-- wynboard:activity:start -->"
ACTIVITY_END = "<!-- wynboard:activity:end -->"
REPLY_HEADING = "## Your reply"
REPLY_HINT = ("<!-- Write answers or feedback for the agents below this line. "
              "The board posts it to the card within a minute and clears this box. -->")

PR_RE = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
MENTION_RE = re.compile(r"@user-voice\b[:,]?\s*(.+)", re.I)

SCRIPT_DIR = Path(__file__).resolve().parent


# ---------------------------------------------------------------------------
# Config and small helpers
# ---------------------------------------------------------------------------
def load_config() -> dict:
    cfg: dict[str, Any] = {
        "vault": os.environ.get("WYNBOARD_VAULT", ""),
        "human": "Daim",
        "board": "",                 # Hermes board slug; "" = current board
        "default_assignee": "builder",
        "reviewer": "reviewer",
        "user_voice": "user-voice",
        "hermes": "",                # path to hermes executable; "" = auto
    }
    for candidate in (SCRIPT_DIR / "wynboard.json", Path.home() / ".hermes" / "scripts" / "wynboard.json"):
        if candidate.is_file():
            cfg.update(json.loads(candidate.read_text(encoding="utf-8")))
            break
    if not cfg["vault"]:
        sys.exit("wynboard: set \"vault\" in wynboard.json or WYNBOARD_VAULT")
    return cfg


def now_str(ts: Optional[float] = None) -> str:
    return _dt.datetime.fromtimestamp(ts or time.time()).strftime("%Y-%m-%d %H:%M")


def slugify(text: str, limit: int = 60) -> str:
    s = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE).strip()
    s = re.sub(r"\s+", " ", s)
    return (s[:limit].strip() or "Task")


def read_text(p: Path) -> str:
    return p.read_text(encoding="utf-8") if p.exists() else ""


def write_if_changed(p: Path, text: str) -> bool:
    if read_text(p) == text:
        return False
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, p)
    return True


# ---------------------------------------------------------------------------
# Hermes CLI wrapper
# ---------------------------------------------------------------------------
class Hermes:
    """Thin wrapper over `hermes kanban ... --json`."""

    def __init__(self, cfg: dict, dry_log: Optional[list] = None):
        exe = cfg.get("hermes") or shutil.which("hermes")
        if exe and exe.endswith(".py"):
            self.base = [sys.executable, exe]   # tests: simulated hermes
        elif exe:
            self.base = [exe]
        else:  # running inside Hermes' own Python (cron): call the CLI entry point directly
            self.base = [sys.executable, "-c",
                         "import sys; from hermes_cli.main import main; sys.exit(main())"]
        self.board = cfg.get("board") or ""
        self.log = dry_log

    def _run(self, args: list[str], want_json: bool = False) -> Any:
        cmd = self.base + ["kanban"] + (["--board", self.board] if self.board else []) + args
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", NO_COLOR="1")
        proc = subprocess.run(cmd, capture_output=True, env=env, timeout=120)
        out = proc.stdout.decode("utf-8", "replace")
        if proc.returncode != 0:
            raise RuntimeError(f"hermes kanban {' '.join(args[:2])} failed: "
                               f"{proc.stderr.decode('utf-8', 'replace').strip()[:400]}")
        if self.log is not None:
            self.log.append(args)
        return json.loads(out) if want_json else out

    def list(self) -> list[dict]:
        return self._run(["list", "--json"], want_json=True) or []

    def show(self, tid: str) -> dict:
        return self._run(["show", tid, "--json"], want_json=True)

    def create(self, title: str, body: str, assignee: str, key: str,
               parent: Optional[str] = None, workspace: Optional[str] = None) -> dict:
        args = ["create", title, "--body", body, "--assignee", assignee,
                "--idempotency-key", key, "--json"]
        if parent:
            args += ["--parent", parent]
        if workspace:
            args += ["--workspace", workspace]
        return self._run(args, want_json=True)

    def comment(self, tid: str, text: str, author: str) -> None:
        self._run(["comment", tid, text, "--author", author])

    def unblock(self, tid: str) -> None:
        self._run(["unblock", tid])


# ---------------------------------------------------------------------------
# Notes (flat YAML frontmatter + sections)
# ---------------------------------------------------------------------------
FM_ORDER = ["type", "title", "lane", "owner", "assignee", "status", "hermes_id", "previous_ids",
            "parent", "pr", "human_approved", "created", "updated"]


def _fm_value(raw: str) -> Any:
    v = raw.strip()
    if v.lower() in ("true", "yes"):
        return True
    if v.lower() in ("false", "no"):
        return False
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        v = v[1:-1]
    return v


def _fm_dump(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    s = "" if v is None else str(v)
    if s and (s[0] in "[{@&*!|>'\"%`#" or ": " in s or s.endswith(":")):
        return json.dumps(s, ensure_ascii=False)
    return s


class Note:
    def __init__(self, path: Path, fm: dict, body: str):
        self.path, self.fm, self.body = path, fm, body

    @classmethod
    def load(cls, path: Path) -> "Note":
        text = read_text(path).replace("\r\n", "\n")
        fm: dict[str, Any] = {}
        body = text
        if text.startswith("---\n"):
            end = text.find("\n---", 4)
            if end != -1:
                for line in text[4:end].splitlines():
                    if ":" in line and not line.startswith((" ", "#")):
                        k, v = line.split(":", 1)
                        fm[k.strip()] = _fm_value(v)
                body = text[end + 4:].lstrip("\n")
        return cls(path, fm, body)

    def render(self) -> str:
        keys = [k for k in FM_ORDER if k in self.fm] + [k for k in self.fm if k not in FM_ORDER]
        lines = ["---"] + [f"{k}: {_fm_dump(self.fm[k])}".rstrip() for k in keys] + ["---", ""]
        return "\n".join(lines) + self.body.rstrip("\n") + "\n"

    def save(self) -> bool:
        return write_if_changed(self.path, self.render())

    # -- sections ----------------------------------------------------------
    def section(self, heading: str) -> str:
        m = re.search(rf"^{re.escape(heading)}[ \t]*\n(.*?)(?=^## |\Z)", self.body, re.M | re.S)
        return m.group(1) if m else ""

    def spec(self) -> str:
        return self.section("## Spec").strip()

    def take_reply(self) -> str:
        """Return the human's reply text and clear the reply box."""
        sec = self.section(REPLY_HEADING)
        text = re.sub(r"<!--.*?-->", "", sec, flags=re.S).strip()
        if text:
            new = f"{REPLY_HEADING}\n{REPLY_HINT}\n\n"
            self.body = re.sub(rf"^{re.escape(REPLY_HEADING)}[ \t]*\n.*?(?=^## |\Z)",
                               lambda _m: new, self.body, count=1, flags=re.M | re.S)
        return text

    def set_activity(self, md: str) -> None:
        block = f"{ACTIVITY_START}\n{md.rstrip()}\n{ACTIVITY_END}"
        if ACTIVITY_START in self.body and ACTIVITY_END in self.body:
            self.body = re.sub(re.escape(ACTIVITY_START) + r".*?" + re.escape(ACTIVITY_END),
                               lambda _m: block, self.body, count=1, flags=re.S)
        else:
            if "## Agent activity" not in self.body:
                self.body = self.body.rstrip("\n") + "\n\n## Agent activity\n"
            self.body = self.body.rstrip("\n") + "\n" + block + "\n"

    def ensure_skeleton(self) -> None:
        if "## Spec" not in self.body:
            self.body = "## Spec\n" + self.body
        if REPLY_HEADING not in self.body:
            self.body = self.body.rstrip("\n") + f"\n\n{REPLY_HEADING}\n{REPLY_HINT}\n\n"
        if ACTIVITY_START not in self.body:
            self.set_activity("_No agent activity yet._")


def new_note_body(spec: str) -> str:
    return (f"## Spec\n{spec.strip() or '_Describe the task: goal, acceptance criteria, repo._'}\n\n"
            f"{REPLY_HEADING}\n{REPLY_HINT}\n\n## Agent activity\n{ACTIVITY_START}\n"
            f"_No agent activity yet._\n{ACTIVITY_END}\n")


# ---------------------------------------------------------------------------
# Board.md (Obsidian Kanban plugin format)
# ---------------------------------------------------------------------------
BOARD_SETTINGS = {
    "kanban-plugin": "board",
    "new-note-folder": "Tasks",
    "new-note-template": "Templates/Task.md",
    "show-checkboxes": False,
    "lane-width": 300,
    "hide-tags-in-title": False,
    "link-date-to-daily-note": False,
}


def parse_board(text: str) -> dict[str, list[str]]:
    """lane -> raw card texts (first line of each top-level list item)."""
    lanes: dict[str, list[str]] = {}
    cur = None
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith("%% kanban:settings"):
            break
        if line.startswith("## "):
            cur = line[3:].strip()
            lanes.setdefault(cur, [])
        elif cur and re.match(r"^- \[[ xX]\] ", line):
            lanes[cur].append(line[6:].strip())
    return lanes


def canonical_lane(name: str) -> Optional[str]:
    if name in LANES:
        return name
    plain = re.sub(r"[^\w\s()]", "", name, flags=re.UNICODE).strip().lower()
    return LANE_ALIASES.get(plain)


def render_board(cards: dict[str, list[str]]) -> str:
    out = ["---", "", "kanban-plugin: board", "", "---", ""]
    for lane in LANES:
        out.append(f"## {lane}")
        out.append("")
        for c in cards.get(lane, []):
            out.append(f"- [ ] {c}")
        out += ["", ""]
    out += ["%% kanban:settings", "```", json.dumps(BOARD_SETTINGS), "```", "%%", ""]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Hermes -> human rendering
# ---------------------------------------------------------------------------
QUIET_EVENTS = {"heartbeat", "claimed", "spawned", "worker_registered", "reconciled",
                "respawn_guarded", "edited", "reprioritized", "promoted", "commented",
                "owner_admitted", "worker_bound", "tip_scratch_workspace", "admitted"}

AGENT_LABEL = {"builder": "🛠 Builder", "reviewer": "🔍 Reviewer", "user-voice": "🗣 User Voice"}


def who(name: Optional[str], human: str) -> str:
    if not name:
        return "Hermes"
    if name.lower() in (human.lower(), "user", "human", "wynboard"):
        return f"👤 {human}" if name.lower() != "wynboard" else "🔗 Board"
    return AGENT_LABEL.get(name, f"🤖 {name}")


def quote(text: str, limit: int = 3000) -> str:
    text = (text or "").strip()
    if len(text) > limit:
        text = text[:limit].rstrip() + " …"
    return "\n".join("> " + ln if ln.strip() else ">" for ln in text.splitlines())


def describe_event(e: dict) -> Optional[str]:
    kind, p = e.get("kind"), e.get("payload") or {}
    if isinstance(p, str):
        try:
            p = json.loads(p)
        except ValueError:
            p = {"text": p}
    if kind in QUIET_EVENTS:
        return None
    if kind == "created":
        return f"Card created, assigned to {who(p.get('assignee'), '')}."
    if kind == "blocked":
        return "**Asked for input:**\n" + quote(p.get("reason", ""))
    if kind == "unblocked":
        return "Unblocked: back in the queue."
    if kind == "assigned":
        return f"Reassigned to {who(p.get('assignee'), '')}."
    if kind == "completed":
        return None  # the run summary carries the detail
    if kind in ("crashed", "timed_out", "gave_up", "spawn_failed", "protocol_violation",
                "stale", "reclaimed", "skipped_nonspawnable"):
        detail = p.get("error") or p.get("reason") or p.get("exit_kind") or ""
        return f"⚠️ Worker problem: `{kind}` {detail}".strip()
    if kind == "status":
        return f"Status set to `{p.get('status')}`."
    if kind == "review_requested":
        return f"Handed to {who(p.get('reviewer') or 'reviewer', '')} for review."
    if kind in ("changes_requested", "review_reopened"):
        return None  # the reviewer's run summary carries the detail
    return f"`{kind}`"


def find_pr(show: dict) -> str:
    blobs = [json.dumps(show.get("task", {}).get("result") or "")]
    for r in show.get("runs", []):
        md = r.get("metadata") or {}
        if isinstance(md, dict) and md.get("pr_url"):
            return md["pr_url"]
        blobs += [r.get("summary") or "", json.dumps(md)]
    blobs += [c.get("body") or "" for c in show.get("comments", [])]
    for b in reversed(blobs):
        m = PR_RE.findall(b)
        if m:
            return m[-1]
    return ""


def render_activity(show: dict, human: str) -> str:
    items: list[tuple[float, int, str]] = []
    for c in show.get("comments", []):
        body = c.get("body") or ""
        label = "Plan" if body.lstrip().upper().startswith("PLAN:") else "Comment"
        items.append((c.get("created_at") or 0, 1,
                      f"**{who(c.get('author'), human)}** · {label}\n{quote(body)}"))
    for r in show.get("runs", []):
        if not r.get("ended_at"):
            items.append((r.get("started_at") or 0, 2,
                          f"**{who(r.get('profile'), human)}** is working on it…"))
            continue
        outcome = r.get("outcome") or r.get("status") or "ended"
        text = r.get("summary") or r.get("error") or ""
        label = {"review_requested": "handed off for review", "changes_requested": "requested changes",
                 "completed": "finished", "blocked": "paused with a question"}.get(outcome, f"run {outcome}")
        items.append((r.get("ended_at") or 0, 2,
                      f"**{who(r.get('profile'), human)}** · {label}" + (f"\n{quote(text)}" if text.strip() else "")))
    for e in show.get("events", []):
        d = describe_event(e)
        if d:
            items.append((e.get("created_at") or 0, 0, d))
    items.sort(key=lambda t: (t[0], t[1]))
    lines = [f"- `{now_str(ts)}` {txt.splitlines()[0]}" + (
        "\n" + "\n".join("  " + ln for ln in txt.splitlines()[1:]) if "\n" in txt else "")
        for ts, _, txt in items]
    return "\n".join(lines) or "_No agent activity yet._"


def lane_for(task: dict, note_fm: dict, reviewer: str, user_voice: str = "user-voice") -> str:
    st = task.get("status")
    if st == "triage":
        return L_SPEC
    if st in ("todo", "ready"):
        return L_TODO
    if st == "running":
        return L_REVIEW if task.get("assignee") == reviewer else L_RUN
    if st in ("blocked", "scheduled"):
        return L_ASK
    if st == "review":
        return L_REVIEW
    if st in ("done", "archived"):
        if task.get("assignee") == user_voice:
            return L_DONE  # specialist answers need no sign-off
        return L_DONE if note_fm.get("human_approved") is True else L_HUMAN
    return L_TODO


# ---------------------------------------------------------------------------
# The bridge
# ---------------------------------------------------------------------------
class Bridge:
    def __init__(self, cfg: dict, hermes: Optional[Hermes] = None):
        self.cfg = cfg
        self.human = cfg["human"]
        self.vault = Path(cfg["vault"])
        self.tasks_dir = self.vault / "Tasks"
        self.board_path = self.vault / "Board.md"
        self.state_path = self.vault / ".wynboard" / "state.json"
        self.h = hermes or Hermes(cfg)
        self.state = self._load_state()
        self.notes: dict[str, Note] = {}     # vault-relative link -> note
        self.report: list[str] = []          # stdout lines worth delivering

    # -- state -------------------------------------------------------------
    def _load_state(self) -> dict:
        try:
            st = json.loads(read_text(self.state_path) or "{}")
        except ValueError:
            st = {}
        st.setdefault("lanes", {})       # note link -> lane the bridge last wrote
        st.setdefault("routed", {})      # parent id -> {block_key: [child ids]}
        st.setdefault("children", {})    # child id -> {parent, question, posted}
        return st

    def _save_state(self) -> None:
        write_if_changed(self.state_path, json.dumps(self.state, indent=1, ensure_ascii=False))

    # -- helpers -----------------------------------------------------------
    def link_of(self, path: Path) -> str:
        return path.relative_to(self.vault).with_suffix("").as_posix()

    def load_notes(self) -> None:
        self.tasks_dir.mkdir(parents=True, exist_ok=True)
        for p in sorted(self.tasks_dir.glob("*.md")):
            n = Note.load(p)
            if n.fm.get("type", "task") == "task":
                self.notes[self.link_of(p)] = n

    def note_for_id(self, tid: str) -> Optional[Note]:
        for n in self.notes.values():
            if n.fm.get("hermes_id") == tid:
                return n
        return None

    def new_note(self, title: str, spec: str, lane: str, **fm: Any) -> Note:
        base = slugify(title)
        path = self.tasks_dir / f"{base}.md"
        i = 2
        while path.exists() or self.link_of(path) in self.notes:
            path = self.tasks_dir / f"{base} {i}.md"
            i += 1
        note = Note(path, {"type": "task", "title": title, "lane": lane,
                           "assignee": fm.pop("assignee", self.cfg["default_assignee"]),
                           "created": now_str(), **fm}, new_note_body(spec))
        self.notes[self.link_of(path)] = note
        note.save()
        return note

    # -- step 1: human edits on Board.md -----------------------------------
    def read_board_moves(self) -> None:
        board = parse_board(read_text(self.board_path))
        for raw_lane, cards in board.items():
            lane = canonical_lane(raw_lane)
            if not lane:
                continue
            for card in cards:
                m = LINK_RE.search(card)
                if not m:  # a plain-text card typed on the board -> make it a note
                    title = re.sub(r"#\S+", "", card).strip()
                    if title:
                        self.new_note(title, "", lane)
                        self.report.append(f"New card from the board: {title}")
                    continue
                target = m.group(1).strip()
                link = target if target.startswith("Tasks/") else f"Tasks/{target}"
                note = self.notes.get(link)
                if not note:
                    continue
                last = self.state["lanes"].get(link)
                if last is not None and lane != last:
                    self.on_human_move(note, last, lane)

    def on_human_move(self, note: Note, old: str, new: str) -> None:
        tid = note.fm.get("hermes_id")
        if new == L_DONE and old == L_HUMAN:
            note.fm["human_approved"] = True
            self.report.append(f"✅ {self.human} approved: {note.fm.get('title')}")
            if tid:
                self.h.comment(tid, "Human review: approved. Ready to merge.", self.human)
        elif new in (L_TODO, L_RUN) and old in (L_HUMAN, L_DONE) and tid:
            note.fm["_rework"] = True
            note.fm["human_approved"] = False
        elif new == L_TODO and not tid:
            note.fm["lane"] = L_TODO
        elif new == L_SPEC and not tid:
            note.fm["lane"] = L_SPEC
        # Any other drag fights the agents' real state; the next render puts it back.

    # -- step 2: notes -> Hermes -------------------------------------------
    def push_notes(self, tasks_by_id: dict[str, dict]) -> None:
        for link, note in list(self.notes.items()):
            fm = note.fm
            note.ensure_skeleton()
            tid = fm.get("hermes_id") or ""
            wanted = canonical_lane(str(fm.get("lane") or "")) or L_SPEC

            # Start: a note sitting in "To do" with no Hermes card yet.
            if not tid and wanted == L_TODO:
                self.create_task_for(note)
                continue
            if not tid:
                continue

            task = tasks_by_id.get(tid)
            status = (task or {}).get("status")
            reply = note.take_reply()
            rework = fm.pop("_rework", False)

            if status in ("done", "archived") and (rework or (reply and not fm.get("human_approved"))):
                self.create_rework(note, task, reply)
                continue
            if reply:
                self.h.comment(tid, reply, self.human)
                self.report.append(f"💬 {self.human} replied on: {fm.get('title')}")
                if status == "blocked":
                    self.h.unblock(tid)

    def create_task_for(self, note: Note) -> None:
        fm = note.fm
        title = str(fm.get("title") or note.path.stem)
        assignee = str(fm.get("owner") or fm.get("assignee") or self.cfg["default_assignee"])
        key = "wynboard:" + hashlib.sha1(self.link_of(note.path).encode()).hexdigest()[:12] + \
              f":{fm.get('created', '')}"
        body = note.spec() + f"\n\n---\nObsidian note: {self.link_of(note.path)}"
        ws = fm.get("workspace") or self.cfg.get("workspace") or None
        t = self.h.create(title, body, assignee, key, workspace=ws)
        fm["hermes_id"] = t["id"]
        fm["owner"] = assignee
        fm["status"] = t.get("status", "")
        self.report.append(f"📋 Started {t['id']} for {assignee}: {title}")

    def create_rework(self, note: Note, task: dict, feedback: str) -> None:
        fm = note.fm
        old = str(fm.get("hermes_id"))
        title = f"{fm.get('title')} (changes from human review)"
        body = (f"{note.spec()}\n\n---\nHuman review feedback from {self.human} on {old}:\n"
                f"{feedback or '(moved back for changes; see the comments)'}\n\n"
                f"Previous PR: {fm.get('pr') or 'none'}. Keep working on the same branch and PR.\n"
                f"Obsidian note: {self.link_of(note.path)}")
        t = self.h.create(title, body, str(fm.get("owner") or self.cfg["default_assignee"]),
                          f"wynboard:rework:{old}:{int(time.time())}", parent=old)
        prev = [x for x in str(fm.get("previous_ids") or "").split(",") if x.strip()]
        fm["previous_ids"] = ",".join(prev + [old])
        fm["hermes_id"] = t["id"]
        fm["human_approved"] = False
        if feedback:
            self.h.comment(old, f"Human review: changes requested.\n{feedback}", self.human)
        self.report.append(f"🔁 {self.human} sent back for changes: {fm.get('title')} → {t['id']}")

    # -- step 3: @user-voice routing ---------------------------------------
    def route_mentions(self, show: dict) -> None:
        task = show["task"]
        tid = task["id"]
        if task.get("status") != "blocked":
            return
        blocks = [e for e in show.get("events", []) if e.get("kind") == "blocked"]
        if not blocks:
            return
        ev = blocks[-1]
        p = ev.get("payload") or {}
        if isinstance(p, str):
            p = {"reason": p}
        reason = p.get("reason") or ""
        key = f"{ev.get('created_at')}"
        routed = self.state["routed"].setdefault(tid, {})
        if key in routed:
            return
        questions = [m.group(1).strip() for m in MENTION_RE.finditer(reason)]
        if not questions:
            routed[key] = []
            return
        children = []
        spec = (task.get("body") or "")[:3000]
        for i, q in enumerate(questions):
            q = re.split(r"\s+\d+[).]\s", q)[0].strip()  # stop at the next numbered item
            body = (f"Question from {who(task.get('assignee'), self.human)} on task {tid} "
                    f"(\"{task.get('title')}\"):\n\n{q}\n\n---\nParent task spec for context:\n{spec}")
            c = self.h.create(f"User feedback: {q[:70]}", body, self.cfg["user_voice"],
                              f"wynboard:uv:{tid}:{key}:{i}", workspace="scratch")
            self.state["children"][c["id"]] = {"parent": tid, "question": q, "posted": False}
            children.append(c["id"])
            self.h.comment(tid, f"Routed to @user-voice as {c['id']}: {q}", "wynboard")
        routed[key] = children
        # Does the block also ask the human something? Then the human unblocks it.
        rest = MENTION_RE.sub("", reason)
        rest = re.sub(r"(?i)questions?:|\d+[).]", " ", rest)
        self.state.setdefault("needs_human", {})[f"{tid}:{key}"] = bool(re.search(r"\w{3,}", rest))
        self.report.append(f"🗣 Routed {len(children)} question(s) from {tid} to User Voice")

    def deliver_answers(self, tasks_by_id: dict[str, dict], shows: dict[str, dict]) -> None:
        for cid, info in self.state["children"].items():
            child = tasks_by_id.get(cid)
            if info.get("posted") or not child or child.get("status") not in ("done", "archived"):
                continue
            show = shows.get(cid) or self.h.show(cid)
            answer = show.get("latest_summary") or (show.get("task") or {}).get("result") or ""
            parent = info["parent"]
            self.h.comment(parent, f"Answer from @user-voice ({cid}) to: {info['question']}\n\n{answer}",
                           "user-voice")
            info["posted"] = True
            # Unblock the parent once every routed child for its latest block has answered
            # and the block did not also ask the human something.
            for key, kids in self.state["routed"].get(parent, {}).items():
                if cid in kids and all(self.state["children"].get(k, {}).get("posted") for k in kids):
                    if not self.state.get("needs_human", {}).get(f"{parent}:{key}") and \
                            (tasks_by_id.get(parent) or {}).get("status") == "blocked":
                        self.h.unblock(parent)
                        self.report.append(f"▶️ {parent} unblocked with User Voice's answer")

    # -- step 4: Hermes -> notes and board ---------------------------------
    def pull(self, tasks: list[dict]) -> dict[str, dict]:
        shows: dict[str, dict] = {}
        for t in tasks:
            tid = t["id"]
            show = self.h.show(tid)
            shows[tid] = show
            task = show.get("task") or t
            note = self.note_for_id(tid)
            if note is None:
                if self._is_superseded(tid):
                    continue
                parent = self.state["children"].get(tid, {}).get("parent", "")
                note = self.new_note(task.get("title") or tid, task.get("body") or "", L_TODO,
                                     assignee=task.get("assignee") or "", owner=task.get("assignee") or "",
                                     hermes_id=tid,
                                     parent=f"[[{self.link_of(self.note_for_id(parent).path)}]]"
                                     if parent and self.note_for_id(parent) else "")
            fm = note.fm
            fm["status"] = task.get("status", "")
            fm["assignee"] = task.get("assignee") or fm.get("assignee", "")
            pr = find_pr(show)
            if pr:
                fm["pr"] = pr
            fm["lane"] = lane_for(task, fm, self.cfg["reviewer"], self.cfg["user_voice"])
            note.set_activity(self._activity_with_history(note, show))
            self.route_mentions(show)
        return shows

    def _is_superseded(self, tid: str) -> bool:
        return any(tid in str(n.fm.get("previous_ids") or "").split(",") for n in self.notes.values())

    def _activity_with_history(self, note: Note, show: dict) -> str:
        parts = []
        for old in [x for x in str(note.fm.get("previous_ids") or "").split(",") if x.strip()]:
            try:
                parts.append(f"**Earlier round `{old}`**\n" + render_activity(self.h.show(old), self.human))
            except RuntimeError:
                pass
        cur = render_activity(show, self.human)
        if parts:
            parts.append(f"**Current round `{show['task']['id']}`**\n" + cur)
            return "\n\n".join(parts)
        return cur

    def write_board(self) -> None:
        cards: dict[str, list[str]] = {lane: [] for lane in LANES}
        order = sorted(self.notes.items(), key=lambda kv: str(kv[1].fm.get("created") or ""))
        for link, note in order:
            fm = note.fm
            lane = canonical_lane(str(fm.get("lane") or "")) or L_SPEC
            fm["lane"] = lane
            bits = [f"[[{link}|{fm.get('title') or note.path.stem}]]"]
            if fm.get("assignee"):
                bits.append(f"#{fm['assignee']}")
            if fm.get("hermes_id"):
                bits.append(f"`{fm['hermes_id']}`")
            if fm.get("pr"):
                bits.append(f"[PR]({fm['pr']})")
            cards[lane].append(" ".join(bits))
            self.state["lanes"][link] = lane
        write_if_changed(self.board_path, render_board(cards))

    # -- the tick ------------------------------------------------------------
    def tick(self) -> list[str]:
        self.load_notes()
        self.read_board_moves()
        tasks = self.h.list()
        by_id = {t["id"]: t for t in tasks}
        self.push_notes(by_id)
        # Re-read after pushes so new cards, comments and unblocks show this tick.
        tasks = self.h.list()
        by_id = {t["id"]: t for t in tasks}
        shows = self.pull(tasks)
        self.deliver_answers(by_id, shows)
        for note in self.notes.values():
            if note.render() != read_text(note.path) and note.fm.get("hermes_id"):
                note.fm["updated"] = now_str()
            note.save()
        self.write_board()
        self._save_state()
        return self.report


def main() -> int:
    cfg = load_config()
    lock = Path(cfg["vault"]) / ".wynboard" / "tick.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    if lock.exists() and time.time() - lock.stat().st_mtime < 300:
        return 0  # previous tick still running
    lock.write_text(str(os.getpid()))
    try:
        report = Bridge(cfg).tick()
    finally:
        lock.unlink(missing_ok=True)
    # Non-empty stdout is delivered by Hermes cron (e.g. to Telegram); empty = silent tick.
    if report and cfg.get("announce", False):
        print("\n".join(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
