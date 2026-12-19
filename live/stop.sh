#!/bin/bash
cd "$(dirname "$0")"; DATA=$(python3 -c "import sys; sys.path.insert(0, '..'); import common; print(common.DATA_ROOT)"); LOGS="$DATA/live_logs"; pid=$(cat "$LOGS"/.lock 2>/dev/null)
if [ -n "$pid" ] && ps -p "$pid" -o command= 2>/dev/null | grep -q scanner.py; then kill "$pid"; sleep 3; tail -1 "$LOGS"/scanner.log; else echo "not running"; fi
