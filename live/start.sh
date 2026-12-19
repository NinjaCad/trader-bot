#!/bin/bash
# Start (or resume) tonight's watch-only recorder in the background. Safe to run twice.
cd "$(dirname "$0")"; DATA=$(python3 -c "import sys; sys.path.insert(0, '..'); import common; print(common.DATA_ROOT)"); LOGS="$DATA/live_logs"; mkdir -p "$LOGS"
[ -f "$DATA/keys/keys.env" ] || { echo "keys.env missing: copy keys.env.example to $DATA/keys/keys.env and add your API keys"; exit 1; }
pid=$(cat "$LOGS"/.lock 2>/dev/null)
if [ -n "$pid" ] && ps -p "$pid" -o command= 2>/dev/null | grep -q scanner.py; then echo "already running (pid $pid)"; exit 0; fi
nohup caffeinate -i python3 scanner.py "$@" >> "$LOGS"/scanner.log 2>&1 < /dev/null &
disown
nohup python3 feeds.py --log "$LOGS"/feeds.log < /dev/null > /dev/null 2>&1 & disown
sleep 6; pid=$(cat "$LOGS"/.lock 2>/dev/null)
if ps -p "$pid" -o command= 2>/dev/null | grep -q scanner.py; then echo "running (pid $pid)"; else echo "did NOT start:"; fi
tail -4 "$LOGS"/scanner.log
