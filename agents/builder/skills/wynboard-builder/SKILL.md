---
name: wynboard-builder
description: How Builder plans, builds and opens a pull request for a WynBoard card, then hands it to Reviewer.
version: 1.0.0
author: Daim Zakriya
license: MIT
---

# WynBoard builder checklist

Use this on every card assigned to you by the WynBoard board.

## Plan comment format

```
PLAN:
Goal: <one line>
Files: <paths you expect to touch>
Steps: 1) ... 2) ... 3) ...
Verify: <exact commands>
Out of scope: <what you will not do>
```

## Git and PR commands (work inside $HERMES_KANBAN_WORKSPACE)

```bash
git fetch origin
git switch -c "wynboard/${HERMES_KANBAN_TASK}-<slug>" origin/main   # first run only
# ...edit files...
npm ci            # only if node_modules is missing
npm run lint      # if the repo has it
npm run build
git add -A
git commit -m "<type>: <summary> (${HERMES_KANBAN_TASK})"
git push -u origin HEAD
gh pr create --base main --title "<summary>" --body "WynBoard task ${HERMES_KANBAN_TASK}

<what and why, acceptance criteria, how verified>"
gh pr view --json url -q .url     # the PR URL for your handoff
```

On a rework run, stay on the same branch, commit the fixes, `git push`, and reuse the
same PR. Mention in the handoff summary which review points you fixed.

## Handoff

End with `kanban_request_review(..., reviewer="reviewer", metadata={"pr_url": ...})`.
Never `kanban_complete` a code task yourself.
