---
type: agent
agent: builder
role: Plans and builds
---
# 🛠 Builder (agent 1)

**Job:** turns a rough spec into a plan, asks questions when the spec is unclear, builds the change in a git worktree, opens a pull request and hands the card to Reviewer.

**Runs on:** Hermes Agent profile `builder` (`agents/builder/` in the repo), spawned by the Hermes Kanban dispatcher when a card assigned to `builder` is ready.

**Hands off by:** `kanban_request_review(reviewer="reviewer")`. It never finishes a code card itself.

**Can tag in:** `@user-voice` for real-user feedback, inside its question to you.

```dataview
TABLE WITHOUT ID file.link AS Task, lane AS Lane, status AS Hermes, pr AS PR
FROM "Tasks" WHERE owner = "builder" OR assignee = "builder" SORT updated DESC
```
