---
name: wynboard-reviewer
description: How Reviewer checks a Builder PR against the card's spec and gives a verdict on a WynBoard card.
version: 1.0.0
author: Daim Zakriya
license: MIT
---

# WynBoard review checklist

## Commands

```bash
gh pr view "$PR" --json title,body,files,headRefName,baseRefName
gh pr diff "$PR"
gh pr checkout "$PR"
npm ci && npm run lint && npm run build     # whatever the repo provides
gh pr review "$PR" --comment --body-file review.md
```

## Review comment format (GitHub and card)

```
Verdict: APPROVE for human review | CHANGES NEEDED
Acceptance criteria:
- <criterion> — met / not met (<evidence>)
Checks run:
- npm run build — pass
Blocking issues:
1) <file>: <problem> → <what fixed looks like>
Nice to have (not blocking):
- ...
Residual risk:
- ...
```

## Verdict

- Any criterion not met, a failing check, or a security problem → `kanban_request_changes`.
- Everything met → `kanban_complete` with `metadata.verdict = "approve"` and `pr_url`.
- Third failed round → `kanban_block(kind="needs_input")`.
