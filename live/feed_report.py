#!/usr/bin/env python3
"""Summarise the live-feed log: how often and how long buying both teams across Kalshi + Polymarket US
cost under $1 after fees. Usage: python feed_report.py [YYYY-MM-DD]  (default: latest night)."""
import csv, datetime as dt, glob, json, os, statistics as st, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); from common import LIVE_LOGS
D = sys.argv[1] if len(sys.argv) > 1 and os.path.isabs(sys.argv[1]) else os.path.join(LIVE_LOGS, sys.argv[1]) if len(sys.argv) > 1 else max(glob.glob(os.path.join(LIVE_LOGS, "20*")))
f = lambda n: os.path.join(D, n)
ep = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
st_ = json.load(open(f("feed_status.json"))) if os.path.exists(f("feed_status.json")) else {}
print(f"=== {os.path.basename(D)} live feeds ===")
print("status:", st_.get("status"), "| messages:", st_.get("messages"))
rows = list(csv.DictReader(open(f("feed_locks.csv")))) if os.path.exists(f("feed_locks.csv")) else []
GAP = 1.0   # a moment ends when no qualifying update for 1s
for th in ("0.11", "0.095", "0.117", "0.0695"):
    ok = [r for r in rows if float(r["profit_" + th]) > 0]
    eps, cur = [], []
    for r in sorted(ok, key=lambda r: (r["game"], r["combo"], r["ts"])):
        if cur and (r["game"], r["combo"]) == (cur[-1]["game"], cur[-1]["combo"]) and ep(r["ts"]) - ep(cur[-1]["ts"]) <= GAP: cur.append(r)
        else:
            if cur: eps.append(cur)
            cur = [r]
    if cur: eps.append(cur)
    if not eps: print(f"Poly fee {th}: never under $1 after fees"); continue
    du = [ep(e[-1]["ts"]) - ep(e[0]["ts"]) for e in eps]
    pr = [max(float(r["profit_" + th]) for r in e) for e in eps]
    sz = [min(float(r["szA"]), float(r["szB"])) for e in eps for r in e[:1]]
    print(f"Poly fee {th}: {len(eps)} moments; lasted median {st.median(du)*1000:.0f} ms, longest {max(du):.1f} s, "
          f"{sum(d >= 1 for d in du)} lasted 1s+, {sum(d >= 3 for d in du)} lasted 3s+; best profit/pair median {st.median(pr)*100:.2f}c max {max(pr)*100:.2f}c; "
          f"size at start median {st.median(sz):.0f}; theoretical max ${sum(p*s for p, s in zip(pr, sz)):.2f} if all caught at full size")
print("\nCaveat: a 'moment' can still be one site's update arriving a little before the other's. Ones under ~1 s are not catchable by hand.")
