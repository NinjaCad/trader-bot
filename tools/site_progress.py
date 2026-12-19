"""Count what has been downloaded and recorded, for the website. Writes docs/data/progress.json. Run on the PC, then push.
Usage: python tools/site_progress.py"""
import glob, json, os, sys
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import REPO, PAST, LIVE_LOGS
out = dict(updated=datetime.now(timezone.utc).isoformat(timespec="seconds"), past={}, live=[])
for d in sorted(glob.glob(os.path.join(PAST, "*"))):
    if not os.path.isdir(d): continue
    f = glob.glob(os.path.join(d, "*.json*")); by = {}
    for p in f: by[os.path.basename(p).split("-")[0]] = by.get(os.path.basename(p).split("-")[0], 0) + 1
    out["past"][os.path.basename(d)] = dict(games=len(f), by_series=by, mb=round(sum(os.path.getsize(p) for p in f) / 1e6, 1))
for d in sorted(glob.glob(os.path.join(LIVE_LOGS, "20*"))):
    night = os.path.basename(d)[:10]                      # 2026-12-16-corrected is the same night as 2026-12-16
    if os.path.exists(os.path.join(d, "games.json")) and night not in [x["night"] for x in out["live"]]:
        out["live"].append(dict(night=night, games=len(json.load(open(os.path.join(d, "games.json"))))))
with open(os.path.join(REPO, "docs", "data", "progress.json"), "w") as fh: json.dump(out, fh, indent=1)
print(json.dumps(out, indent=1))
