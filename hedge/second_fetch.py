"""Past games BY THE SECOND: every public Kalshi trade from tip-off to settlement, grouped per second.
Public, read-only, no keys, no orders. Cached and resumable. One market per game (its No side is the other team).
Row = [unix second, lowest/highest/last Yes price when a buyer of Yes took the ask, same three when a buyer of No hit the bid, contracts]
(None where that side did not trade in that second). Usage: python3 second_fetch.py [SERIES ...]
Sports with many games use a fixed random sample. Volume floor is low on purpose: big total volume is partly caused by close games."""
import gzip, json, os, random, sys, time, threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
from common import get_json
K = "https://api.elections.kalshi.com/trade-api/v2"
OUT = os.path.join(HERE, "data", "by_second"); os.makedirs(OUT, exist_ok=True)
DAYS = 37
SAMPLE = {"KXNBAGAME": (0, 999), "KXNFLGAME": (0, 999), "KXNHLGAME": (1e5, 250), "KXNCAAFGAME": (1e5, 250), "KXNCAAMBGAME": (1e5, 250),
          "KXATPMATCH": (1e5, 999), "KXATPCHALLENGERMATCH": (1e5, 200), "KXWTACHALLENGERMATCH": (1e5, 100)}     # series: (min total contracts, max games)
_l, _n = threading.Lock(), [0.0]
def get(path, p):
    with _l: t = max(time.time(), _n[0]); _n[0] = t + 0.15      # about 7 requests/s
    time.sleep(max(0, t - time.time()))
    return get_json(K + path, {k: v for k, v in p.items() if v}, retries=8) or {}
def iso(s): return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
def pages(path, key, p):
    cur = None
    while True:
        d = get(path, dict(p, cursor=cur)); yield from d.get(key) or []
        cur = d.get("cursor")
        if not cur or not d.get(key): return
def game(ev, ms):
    f = os.path.join(OUT, ev + ".json.gz")
    if os.path.exists(f): return "cached"
    ms = sorted(ms, key=lambda m: -float(m["volume_fp"])); m, o = ms
    if sorted(x["result"] for x in ms) != ["no", "yes"]: return "no clear winner"
    start = int(iso(m["occurrence_datetime"]) - 3 * 3600); sec, n = {}, 0
    for t in pages("/markets/trades", "trades", {"ticker": m["ticker"], "limit": 1000, "min_ts": start, "max_ts": int(iso(m["close_time"])) + 1}):
        s = int(iso(t["created_time"])); y = float(t["yes_price_dollars"]); r = sec.setdefault(s, [s] + [None] * 6 + [0.0]); n += 1
        i = 1 if t["taker_side"] == "yes" else 4        # trades arrive newest first, so the first one seen is the last in its second
        r[i] = y if r[i] is None else min(r[i], y); r[i + 1] = y if r[i + 1] is None else max(r[i + 1], y)
        if r[i + 2] is None: r[i + 2] = y
        r[7] = round(r[7] + float(t["count_fp"]), 2)
    with gzip.open(f + ".tmp", "wt") as g:
        json.dump({"event": ev, "ticker": m["ticker"], "yes_team": m["yes_sub_title"], "no_team": o["yes_sub_title"], "yes_won": m["result"] == "yes",
                   "start": start, "close": m["close_time"], "trades": n, "rows": [sec[s] for s in sorted(sec)]}, g)
    os.replace(f + ".tmp", f); return "ok"
if __name__ == "__main__":
    for series in sys.argv[1:] or ["KXNBAGAME"]:
        ev = {}
        for m in pages("/markets", "markets", {"series_ticker": series, "status": "settled", "limit": 1000, "min_close_ts": int(time.time() - DAYS * 86400)}): ev.setdefault(m["event_ticker"], []).append(m)
        lo, top = SAMPLE[series]
        ev = {k: v for k, v in ev.items() if len(v) == 2 and sum(float(m["volume_fp"]) for m in v) >= lo}
        keys = sorted(ev); random.Random(7).shuffle(keys); keys = keys[:top]; print(series, len(keys), "of", len(ev), "games", flush=True); done = []
        def job(k):
            try: r = game(k, ev[k])
            except Exception as e: r = "error " + str(e)[:150]
            done.append(r)
            if r not in ("ok", "cached"): print(k, r, flush=True)
            if len(done) % 20 == 0: print(len(done), flush=True)
        with ThreadPoolExecutor(5) as ex: list(ex.map(job, keys))
        print("done", series, {r: done.count(r) for r in set(done)}, flush=True)
