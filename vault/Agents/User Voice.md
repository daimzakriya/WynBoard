---
type: agent
agent: user-voice
role: Specialist (user feedback)
---
# 🗣 User Voice (specialist)

**Job:** answers questions as a WynBid user would: a bid manager at an IT services firm who skims dozens of RFPs a month. Tagged in when an agent writes `@user-voice <question>`.

**How it is wired:** the board bridge sees the mention on a blocked card, creates a child card for `user-voice`, and posts the answer back onto the parent card. When every question has an answer and nothing is waiting on you, it unblocks the parent.

```dataview
TABLE WITHOUT ID file.link AS Question, status AS Hermes, updated AS Updated
FROM "Tasks" WHERE assignee = "user-voice" SORT updated DESC
```
