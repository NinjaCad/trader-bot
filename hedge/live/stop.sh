#!/bin/bash
cd "$(dirname "$0")"; pid=$(cat logs/.lock 2>/dev/null)
if [ -n "$pid" ] && ps -p "$pid" -o command= 2>/dev/null | grep -q scanner.py; then kill "$pid"; sleep 3; tail -1 logs/scanner.log; else echo "not running"; fi
