"""End-to-end test of the WynBoard bridge against a simulated `hermes kanban` CLI.

    python bridge/test_bridge.py

Walks one card through every lane and checks the vault after each bridge tick.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wynboard_bridge as wb  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="wynboard-test-"))
vault = tmp / "vault"
shutil.copytree(HERE.parent / "vault", vault, ignore=shutil.ignore_patterns("plugins", ".wynboard"))
os.environ["FAKE_DB"] = str(tmp / "db.json")
FAKE = str(HERE / "fake_hermes.py")
cfg = {"vault": str(vault), "hermes": FAKE, "human": "Daim", "board": "", "default_assignee": "builder",
       "reviewer": "reviewer", "user_voice": "user-voice"}
NOTE = vault / "Tasks" / "Copy bid summary button.md"
# start from a clean seed card even if the live vault has already run it
for p in (vault / "Tasks").glob("*.md"):
    if p != NOTE:
        p.unlink()
_seed = wb.Note.load(NOTE)
for k in ("hermes_id", "status", "owner", "pr", "previous_ids", "updated"):
    _seed.fm.pop(k, None)
_seed.fm.update(lane=wb.L_SPEC, assignee="builder", human_approved=False)
_seed.set_activity("_No agent activity yet._")
_seed.save()
PR = "https://github.com/daimzakriya/RFP-Triage-Agent-v2/pull/7"


def tick():
    return wb.Bridge(cfg).tick()


def sim(*args):
    subprocess.run([sys.executable, FAKE, "kanban", "sim", *args], check=True)


def db():
    return json.loads((tmp / "db.json").read_text(encoding="utf-8"))["t"]


def fm():
    return wb.Note.load(NOTE).fm


def move_card(key, lane):
    board = vault / "Board.md"
    s = board.read_text(encoding="utf-8")
    card = next(line for line in s.splitlines() if key in line)
    s = s.replace(card + "\n", "", 1).replace(f"## {lane}\n\n", f"## {lane}\n\n{card}\n", 1)
    board.write_text(s, encoding="utf-8")


def reply(text):
    s = NOTE.read_text(encoding="utf-8")
    NOTE.write_text(s.replace("clears this box. -->\n", f"clears this box. -->\n{text}\n", 1), encoding="utf-8")


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        sys.exit(1)


tick()
check(fm()["lane"] == wb.L_SPEC, "seed card starts in Rough spec")

move_card("Copy bid summary button|", wb.L_TODO)
tick()
tid = fm()["hermes_id"]
check(tid and db()[tid]["assignee"] == "builder", "drag to To do creates a Hermes card for Builder")

sim("start", tid, "builder")
sim("comment", tid, "PLAN:\nGoal: Copy summary button\nVerify: npm run build")
tick()
check(fm()["lane"] == wb.L_RUN, "running card shows In progress (agent)")
check("PLAN:" in NOTE.read_text(encoding="utf-8"), "Builder's plan appears in the note")

sim("block", tid, "QUESTIONS: 1) Include the live link? 2) @user-voice What order would a bid committee want?")
tick()
check(fm()["lane"] == wb.L_ASK, "blocked card shows Needs you")
uv = [k for k, v in db().items() if v["assignee"] == "user-voice"]
check(len(uv) == 1, "@user-voice question routed to the User Voice agent")

sim("start", uv[0], "user-voice")
sim("complete", uv[0], "USER FEEDBACK: verdict and deadline first.")
tick()
check(any("Answer from @user-voice" in c["body"] for c in db()[tid]["comments"]), "User Voice answer posted on parent")
check(db()[tid]["status"] == "blocked", "parent waits for the human's half of the question")

reply("No live link. Plain text only.")
tick()
check(db()[tid]["status"] == "ready", "human reply unblocks the card")
check(any(c["author"] == "Daim" for c in db()[tid]["comments"]), "human reply posted as a comment by Daim")
check("No live link" not in wb.Note.load(NOTE).section(wb.REPLY_HEADING), "reply box is cleared")

sim("start", tid, "builder")
sim("request_review", tid, f"Done. {PR}", json.dumps({"pr_url": PR}))
tick()
check(fm()["lane"] == wb.L_REVIEW and fm()["pr"] == PR, "handoff to Reviewer shows Agent review with PR link")

sim("start", tid, "reviewer")
sim("request_changes", tid, "CHANGES: 1) mobile header")
tick()
check(db()[tid]["assignee"] == "builder" and fm()["lane"] == wb.L_TODO, "changes requested goes back to Builder")

sim("start", tid, "builder")
sim("request_review", tid, "Fixed.", json.dumps({"pr_url": PR}))
sim("start", tid, "reviewer")
sim("complete", tid, "APPROVED for human review.", json.dumps({"verdict": "approve"}))
tick()
check(fm()["lane"] == wb.L_HUMAN, "Reviewer approval lands in Human review, not Done")

reply("Use an icon plus 'Copy' on mobile.")
tick()
new = fm()["hermes_id"]
check(new != tid and db()[new]["assignee"] == "builder" and fm()["previous_ids"] == tid,
      "human feedback starts a new round for Builder")
check("Earlier round" in NOTE.read_text(encoding="utf-8"), "note keeps the earlier round's history")

sim("start", new, "builder")
sim("request_review", new, "Icon added.", json.dumps({"pr_url": PR}))
sim("start", new, "reviewer")
sim("complete", new, "APPROVED for human review.", json.dumps({"verdict": "approve"}))
tick()
move_card("Copy bid summary button|", wb.L_DONE)
tick()
check(fm()["lane"] == wb.L_DONE and fm()["human_approved"] is True, "drag to Done is the human sign-off")

before = {p: p.read_bytes() for p in vault.rglob("*.md")}
tick()
check(all(p.read_bytes() == b for p, b in before.items()), "an idle tick changes nothing")

board = (vault / "Board.md").read_text(encoding="utf-8")
lanes = wb.parse_board(board)
check(list(lanes)[:7] == wb.LANES, "Board.md has all seven lanes in order")
print("\nAll checks passed. Vault left at", vault)
