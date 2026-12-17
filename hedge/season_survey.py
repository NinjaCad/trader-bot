"""What past games does Kalshi's public history hold? Per sport and month: events, median contracts, events with 100k+. Read-only."""
import collections, json, sys, time, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import get_json
K = "https://api.elections.kalshi.com/trade-api/v2"
S = sys.argv[1:] or "KXNBAGAME KXWNBAGAME KXNFLGAME KXNCAAFGAME KXNHLGAME KXMLBGAME KXNCAAMBGAME KXNCAAWBGAME KXATPMATCH KXWTAMATCH KXUFCFIGHT KXEPLGAME KXUCLGAME KXLALIGAGAME KXMLSGAME KXWCGAME".split()
print("cutoff", get_json(K + "/historical/cutoff"), flush=True)
for s in S:
    ev, n = {}, collections.Counter()
    for path in ("/markets", "/historical/markets"):
        cur = None
        while True:
            try: d = get_json(K + path, {k: v for k, v in {"series_ticker": s, "status": "settled" if path == "/markets" else None, "limit": 1000, "cursor": cur}.items() if v}, retries=6) or {}
            except Exception as e: print(s, path, str(e)[:120]); break
            for m in d.get("markets") or []: ev.setdefault(m["event_ticker"], {})[m["ticker"]] = m; n[path] += 1
            cur = d.get("cursor"); time.sleep(.35)
            if not cur or not d.get("markets"): break
    mo = collections.defaultdict(list)
    for x in ev.values(): mo[min(m["close_time"] for m in x.values())[:7]].append(sum(float(m.get("volume_fp") or 0) for m in x.values()))
    print(s, len(ev), dict(n), " ".join(f"{k}:{len(v)}/{sorted(v)[len(v)//2]/1e3:.0f}k/{sum(a >= 1e5 for a in v)}" for k, v in sorted(mo.items())), flush=True)
