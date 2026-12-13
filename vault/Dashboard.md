# 📊 WynBoard dashboard

Live view of every card. It is built by Dataview from each task note's properties, which the bridge refreshes every minute.

## Needs you
```dataview
TABLE WITHOUT ID file.link AS Task, lane AS Lane, assignee AS Agent, updated AS Updated
FROM "Tasks"
WHERE lane = "❓ Needs you" OR lane = "👤 Human review"
SORT updated DESC
```

## Agents at work
```dataview
TABLE WITHOUT ID file.link AS Task, assignee AS Agent, status AS Hermes, updated AS Updated
FROM "Tasks"
WHERE lane = "🤖 In progress (agent)" OR lane = "🔍 Agent review"
SORT updated DESC
```

## Cards per lane
```dataview
TABLE WITHOUT ID lane AS Lane, length(rows) AS Cards
FROM "Tasks"
GROUP BY lane
```

## Shipped
```dataview
TABLE WITHOUT ID file.link AS Task, pr AS "Pull request", updated AS Approved
FROM "Tasks"
WHERE lane = "✅ Done"
SORT updated DESC
```
