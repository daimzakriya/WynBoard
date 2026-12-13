#!/usr/bin/env bash
export PATH="/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
# keep the installed bridge in sync with the repo copy
tr -d '\r' < /mnt/d/obsidian/bridge/wynboard_bridge.py > /root/.hermes/scripts/wynboard_bridge.py
python3 - <<'PY'
import json; p='/root/.hermes/scripts/wynboard.json'; c=json.load(open(p))
c.setdefault('workspace','dir:/root/wynboard-work/RFP-Triage-Agent-v2'); json.dump(c,open(p,'w'))
PY
hermes kanban boards switch wynboard
hermes gateway stop
sleep 3
exec hermes gateway run
