"""Past games BY THE SECOND: every public Kalshi trade from tip-off to settlement, grouped per second.
Public, read-only, no keys, no orders. Cached and resumable. One market per game (its No side is the other team).
Row = [unix second, lowest/highest/last Yes price when a buyer of Yes took the ask, same three when a buyer of No hit the bid, contracts]
(None where that side did not trade in that second). Usage: python3 second_fetch.py [SERIES ...] [--both]
--both also saves the other team's market (rows2); on games already saved it only adds what is missing.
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
def trades(ticker, a, b):
    """Every public trade of one market between two unix times, one row per second (see top). Returns (rows, number of trades)."""
    sec, n = {}, 0
    def both_places():                                  # trades older than about two months are only at /historical/trades
        for path in ("/markets/trades", "/historical/trades"):
            if n == 0: yield from pages(path, "trades", {"ticker": ticker, "limit": 1000, "min_ts": int(a), "max_ts": int(b) + 1})
    for t in both_places():
        s = int(iso(t["created_time"])); y = float(t["yes_price_dollars"]); r = sec.setdefault(s, [s] + [None] * 6 + [0.0]); n += 1
        i = 1 if t["taker_side"] == "yes" else 4        # trades arrive newest first, so the first one seen is the last in its second
        r[i] = y if r[i] is None else min(r[i], y); r[i + 1] = y if r[i + 1] is None else max(r[i + 1], y)
        if r[i + 2] is None: r[i + 2] = y
        r[7] = round(r[7] + float(t["count_fp"]), 2)
    return [sec[s] for s in sorted(sec)], n
def game(ev, ms, both=False, start=None, out=OUT, **extra):
    """Save one game. both: also save the other team's market as rows2 (its own Yes prices), because many buyers of a team use that team's market."""
    f = os.path.join(out, ev + ".json.gz"); d = None
    if os.path.exists(f):
        if not both: return "cached"
        with gzip.open(f, "rt") as g: d = json.load(g)
        if "rows2" in d: return "cached"
    ms = sorted(ms, key=lambda m: -float(m["volume_fp"])); m, o = ms
    if sorted(x["result"] for x in ms) != ["no", "yes"]: return "no clear winner"
    end = iso(m["close_time"])
    if d is None:
        start = int(start or iso(m["occurrence_datetime"]) - 3 * 3600); rows, n = trades(m["ticker"], start, end)
        if not n: return "no trades found"
        d = {"event": ev, "ticker": m["ticker"], "yes_team": m["yes_sub_title"], "no_team": o["yes_sub_title"], "yes_won": m["result"] == "yes", "start": start, "close": m["close_time"], "trades": n, **extra, "rows": rows}
    if both:
        t2 = next(x["ticker"] for x in ms if x["ticker"] != d["ticker"]); rows, n = trades(t2, d["start"], end); d.update(ticker2=t2, trades2=n, rows2=rows)
    tmp = f"{f}.{os.getpid()}.tmp"
    with gzip.open(tmp, "wt") as g: json.dump(d, g)
    os.replace(tmp, f); return "ok"
def run(jobs):
    """jobs: {event: function that saves it}. Five at a time; prints progress and problems."""
    done = []
    def one(k):
        try: r = jobs[k]()
        except Exception as e: r = "error " + str(e)[:150]
        done.append(r)
        if r not in ("ok", "cached"): print(k, r, flush=True)
        if len(done) % 20 == 0: print(len(done), "of", len(jobs), flush=True)
    with ThreadPoolExecutor(5) as ex: list(ex.map(one, jobs))
    return {r: done.count(r) for r in set(done)}
if __name__ == "__main__":
    both = "--both" in sys.argv
    for series in [a for a in sys.argv[1:] if not a.startswith("-")] or ["KXNBAGAME"]:
        ev = {}
        for m in pages("/markets", "markets", {"series_ticker": series, "status": "settled", "limit": 1000, "min_close_ts": int(time.time() - DAYS * 86400)}): ev.setdefault(m["event_ticker"], []).append(m)
        lo, top = SAMPLE[series]
        ev = {k: v for k, v in ev.items() if len(v) == 2 and sum(float(m["volume_fp"]) for m in v) >= lo}
        keys = sorted(ev); random.Random(7).shuffle(keys); keys = keys[:top]; print(series, len(keys), "of", len(ev), "games", flush=True)
        print("done", series, run({k: lambda k=k: game(k, ev[k], both) for k in keys}), flush=True)
