"""Run any strategy on any downloaded or recorded data. Fake money only, no orders, no keys.
  python run.py --source second --folder by_second --series KXNBAGAME      per-second trades, last 37 days
  python run.py --source second --folder by_second_2025_26                 the 2025-26 season (all sports in that folder)
  python run.py --source minute                                            1-minute candles (nba_history_1min)
  python run.py --source live --folder 2026-12-16-corrected                one recorded live night
  add --only fav_reach_90,hedge_47 to pick strategies; --list to see them all.
Writes trader-bot-data/results/<source>_<folder>_<series>.json and adds the summary to docs/data/results.json (the website)."""
import argparse, json, os, sys
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import STRATEGIES, SPORT, load, run, score, verdict, folder, REPO

ap = argparse.ArgumentParser(); ap.add_argument("--source", default="second", choices=("second", "minute", "live")); ap.add_argument("--folder")
ap.add_argument("--series"); ap.add_argument("--only"); ap.add_argument("--list", action="store_true"); ap.add_argument("--no-publish", action="store_true")
a = ap.parse_args()
if a.list:
    for k, (n, _) in STRATEGIES.items(): print(f"{k:14s}{n}")
    sys.exit()
G = load(a.source, a.folder, a.series)
if not G: sys.exit(f"no games found for {a.source} {a.folder or ''} {a.series or ''}".strip())
by = {}
for g in G: by.setdefault(g["series"], []).append(g)
key = "_".join(x for x in (a.source, a.folder or "default", a.series or "all") if x)
out = dict(source=a.source, folder=a.folder, made=datetime.now(timezone.utc).isoformat(timespec="seconds"), sports={})
for series, games in sorted(by.items()):
    B = run(games, a.only.split(",") if a.only else None)
    rows = {k: dict(name=STRATEGIES[k][0], **score(v)) for k, v in B.items()}
    for r in rows.values(): r["verdict"] = verdict(r)
    out["sports"][series] = dict(sport=SPORT.get(series, series), games=len(games), real_tip=sum(g["real_tip"] for g in games), strategies=rows)
    print(f"\n{SPORT.get(series, series)}: {len(games)} games ({a.source}, {a.folder or 'default'}), real tip-off known for {sum(g['real_tip'] for g in games)}")
    print(f"{'strategy':52s}{'bets':>6s}{'won':>6s}{'ret %':>8s}  {'95% range':>16s}{'PICK':>8s}{'TEST':>8s}  verdict")
    for r in rows.values():
        if not r["bets"]: print(f"{r['name']:52s}{0:6d}"); continue
        print(f"{r['name']:52s}{r['bets']:6d}{r['won']:6d}{r['ret']:+8.2f}  [{r['lo']:+6.1f}, {r['hi']:+6.1f}]{r['pick']:+8.2f}{r['test']:+8.2f}  {r['verdict']}")
with open(os.path.join(folder("results"), key + ".json"), "w") as fh: json.dump(out, fh, indent=1)
if not a.no_publish:
    site = os.path.join(REPO, "docs", "data", "results.json")
    allr = json.load(open(site)) if os.path.exists(site) else {}
    allr.setdefault("runs", {})[key] = out; allr["updated"] = out["made"]
    with open(site, "w") as fh: json.dump(allr, fh, indent=1)
    print(f"\nWebsite data updated: docs/data/results.json ({key}). Push it to GitHub to show it online.")
