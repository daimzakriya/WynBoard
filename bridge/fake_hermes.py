"""Minimal stand-in for `hermes kanban` that keeps state in a JSON file (for bridge tests)."""
import json, os, sys, time
DB = os.environ["FAKE_DB"]
def load():
    return json.load(open(DB)) if os.path.exists(DB) else {"n": 0, "t": {}, "keys": {}}
def save(d): json.dump(d, open(DB, "w"), indent=1)
def ts():
    f = DB + ".clock"; last = float(open(f).read()) if os.path.exists(f) else time.time()
    now = max(last + 60, time.time()); open(f, "w").write(str(now)); return int(now)
def ev(t, kind, payload=None): t["events"].append({"kind": kind, "payload": payload or {}, "created_at": ts(), "run_id": None})
def opt(a, name, default=None):
    return a[a.index(name)+1] if name in a else default
a = sys.argv[1:]
assert a[0] == "kanban"; a = a[1:]
if a[0] == "--board": a = a[2:]
d = load(); cmd = a[0]
def taskd(t): return {k: t[k] for k in ("id","title","body","assignee","status","result")}
if cmd == "list":
    print(json.dumps([taskd(t) for t in d["t"].values() if t["status"] != "archived"]))
elif cmd == "show":
    t = d["t"][a[1]]
    runs = t["runs"]; latest = next((r["summary"] for r in reversed(runs) if r.get("summary")), None)
    print(json.dumps({"task": taskd(t), "latest_summary": latest, "parents": t.get("parents", []), "children": [],
                      "comments": t["comments"], "events": t["events"], "runs": runs}))
elif cmd == "create":
    key = opt(a, "--idempotency-key")
    if key in d["keys"]:
        print(json.dumps(taskd(d["t"][d["keys"][key]]))); sys.exit()
    d["n"] += 1; tid = f"t_{d['n']:04x}"
    parent = opt(a, "--parent")
    t = {"id": tid, "title": a[1], "body": opt(a, "--body", ""), "assignee": opt(a, "--assignee"),
         "status": "ready", "result": None, "comments": [], "events": [], "runs": [], "parents": [parent] if parent else []}
    ev(t, "created", {"assignee": t["assignee"], "status": "ready"})
    d["t"][tid] = t; d["keys"][key] = tid; save(d); print(json.dumps(taskd(t)))
elif cmd == "comment":
    t = d["t"][a[1]]; t["comments"].append({"author": opt(a, "--author", "user"), "body": a[2], "created_at": ts()}); save(d)
elif cmd == "unblock":
    t = d["t"][a[1]]; t["status"] = "ready"; ev(t, "unblocked"); save(d)
# ---- simulation verbs (what workers would do through kanban_* tools) ----
elif cmd == "sim":
    verb, tid = a[1], a[2]; t = d["t"][tid]
    def run_start(profile):
        t["runs"].append({"id": len(t["runs"])+1, "profile": profile, "status": "running", "outcome": None,
                          "summary": None, "error": None, "metadata": {}, "started_at": ts(), "ended_at": None})
        t["status"] = "running"
    def run_end(outcome, summary, md=None):
        r = t["runs"][-1]; r.update(status="done", outcome=outcome, summary=summary, metadata=md or {}, ended_at=ts())
    if verb == "start": run_start(a[3])
    elif verb == "comment": t["comments"].append({"author": t["runs"][-1]["profile"], "body": a[3], "created_at": ts()})
    elif verb == "block":
        run_end("blocked", None); t["status"] = "blocked"; ev(t, "blocked", {"reason": a[3], "kind": "needs_input"})
    elif verb == "request_review":
        run_end("review_requested", a[3], json.loads(a[4])); t["status"] = "review"; t["assignee"] = "reviewer"
        ev(t, "review_requested", {"reviewer": "reviewer"})
    elif verb == "request_changes":
        run_end("changes_requested", a[3]); t["status"] = "ready"; t["assignee"] = "builder"; ev(t, "changes_requested", {"reason": a[3]})
    elif verb == "complete":
        run_end("completed", a[3], json.loads(a[4]) if len(a) > 4 else {}); t["status"] = "done"; t["result"] = a[3]; ev(t, "completed", {"summary": a[3][:400]})
    save(d)
else:
    sys.exit(f"fake: unknown {cmd}")
