---
type: task
title: Copy bid summary button
lane: 📋 To do
owner: builder
assignee: builder
status: ready
hermes_id: t_92329e4a
pr: https://github.com/daimzakriya/RFP-Triage-Agent-v2/pull/1
human_approved: false
created: 2026-12-13 19:46
updated: 2026-12-13 23:24
---
## Spec
**Goal:** Bid managers forward WynBid's verdict to their bid committee by email or Teams. Today they have to copy parts of the report by hand. Add a **Copy summary** button to the report that copies a short plain-text summary to the clipboard.

**Acceptance criteria:**
- A "Copy summary" button sits in the report header next to the existing actions, on desktop and mobile.
- Clicking it copies plain text with: RFP title, bid / no-bid verdict, fit score out of 10, the submission deadline and other key dates, and the deal-breakers (if any), each with its page number.
- The button confirms the copy ("Copied ✓") for about two seconds and fails gracefully if the clipboard is blocked.
- No new dependencies, no server calls, nothing leaves the browser.
- `npm run build` passes.

**Repo:** WynBid (daimzakriya/RFP-Triage-Agent-v2)

## Your reply
<!-- Write answers or feedback for the agents below this line. The board posts it to the card within a minute and clears this box. -->

## Agent activity
<!-- wynboard:activity:start -->
- `2026-12-13 19:46` Card created, assigned to 🛠 Builder.
- `2026-12-13 19:53` **🛠 Builder** · Plan
  > PLAN:
  > Goal: Add a "Copy summary" button to the report header next to existing actions (desktop & mobile) copying plain text with RFP title, bid/no-bid verdict, fit score /10, submission deadline & key dates, and deal-breakers (if any), each with its page number. Confirms "Copied ✓" for ~2 seconds, fails gracefully if clipboard blocked. No new dependencies or server calls.
  > Files: components/app/views/Report.jsx
  > Steps: 1) Create branch wynboard/t_92329e4a-copy-summary-button. 2) Implement summary text builder inside Report.jsx that extracts RFP title, decision, fit score, submission deadline/key dates, and deal-breakers with page numbers. 3) Add "Copy summary" button next to existing actions in the report header. 4) Handle copy action with `navigator.clipboard.writeText`, showing "Copied ✓" state for ~2s and falling back gracefully. 5) Run `npm run build` and `npm run test` to verify.
  > Verify: npm run build && npm run test
  > Out of scope: Changes to server-side PDF analysis or other views.
- `2026-12-13 19:57` **Asked for input:**
  > The task is implemented and verified locally (build/test pass), but I cannot push the branch or create the PR due to restricted remote repository write permissions. Please push the branch `wynboard/t_92329e4a-copy-summary-button` and create the PR yourself, or update permissions to allow the agent to push.
- `2026-12-13 19:57` **🛠 Builder** · paused with a question
  > The task is implemented and verified locally (build/test pass), but I cannot push the branch or create the PR due to restricted remote repository write permissions. Please push the branch `wynboard/t_92329e4a-copy-summary-button` and create the PR yourself, or update permissions to allow the agent to push.
- `2026-12-13 19:59` `worker_result`
- `2026-12-13 23:23` **👤 Daim** · Comment
  > Daim pushed branch wynboard/t_92329e4a-copy-summary-button and opened the PR: https://github.com/daimzakriya/RFP-Triage-Agent-v2/pull/1 . Continue: hand off to Reviewer with kanban_request_review (reviewer=reviewer, metadata.pr_url=https://github.com/daimzakriya/RFP-Triage-Agent-v2/pull/1).
- `2026-12-13 23:23` Unblocked: back in the queue.
<!-- wynboard:activity:end -->
