---
type: agent
agent: reviewer
role: Reviews
---
# 🔍 Reviewer (agent 2)

**Job:** reads Builder's pull request, runs the repo's checks, scores it against each acceptance criterion in the spec, leaves the review on GitHub, then gives a verdict on the card.

**Runs on:** Hermes Agent profile `reviewer` (`agents/reviewer/`), spawned when Builder requests review.

**Verdicts:**
- **Changes needed:** `kanban_request_changes`, so the card goes straight back to Builder with a numbered list of fixes.
- **Approved:** `kanban_complete` with `verdict: approve`, so the card moves to **👤 Human review**. It never merges.

```dataview
TABLE WITHOUT ID file.link AS Task, lane AS Lane, status AS Hermes, pr AS PR
FROM "Tasks" WHERE assignee = "reviewer" OR lane = "🔍 Agent review" SORT updated DESC
```
