"""Backtest: buy No on markets whose Yes price was 1-10c at a fixed time before the
scheduled end date, using past resolved Polymarket markets.

Data: Polymarket's public Gamma API (market list + resolution) and CLOB price history.
Polymarket US has little resolved history, so this uses the main Polymarket exchange's
history, which shares the same kinds of markets and prices, and applies the US fee.

No lookahead: entry time = scheduled endDate - H days, and a market counts only if it
was still open at that time (closed after entry). We never use the resolution time.

Usage: python3 backtest.py fetch   # download + cache data (slow, resumable)
       python3 backtest.py run     # compute results from cache
"""
import json, os, sys, random, time, threading, statistics as st
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import get_json, taker_fee_per_contract, THETA_DEFAULT, THETA_WORST, THETA_API

GAMMA = "https://gamma-api.polymarket.com/markets/keyset"     # offset paging is capped, keyset is not
HIST = "https://data-api.polymarket.com/v2/prices-history"   # CLOB prices-history was retired (HTTP 410)
from common import folder
DATA = folder("longshot", "backtest_cache")
os.makedirs(DATA, exist_ok=True)
MKT_FILE = os.path.join(DATA, "closed_markets.json")
WIN_DIR = os.path.join(DATA, "windows"); os.makedirs(WIN_DIR, exist_ok=True)
HIST_DIR = os.path.join(DATA, "hist"); os.makedirs(HIST_DIR, exist_ok=True)

END_MIN = "2024-01-01"      # scheduled end date window
END_MAX = "2026-12-01"
MIN_VOLUME = 5000           # USD lifetime volume; thin markets have unreliable prices
MAX_CALLS = 36000           # price lookups to download; above this, a seeded random sample of events is used
HORIZONS = [1, 7, 30]       # days before scheduled end
LO, HI = 0.01, 0.10         # Yes price band
SLIPPAGES = [0.0, 0.005, 0.01, 0.02]  # extra cents paid over the history price for No

def ts(s):
    if not s: return None
    s = s.replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        try: return datetime.strptime(s[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
        except ValueError: return None

def jl(x):
    if isinstance(x, str):
        try: return json.loads(x)
        except Exception: return None
    return x

def parse(m):
    outs, prices, toks = jl(m.get("outcomes")), jl(m.get("outcomePrices")), jl(m.get("clobTokenIds"))
    if not (outs and prices and toks) or len(outs) != 2: return None
    if [o.lower() for o in outs] != ["yes", "no"]: return None
    try: pf = [float(p) for p in prices]
    except Exception: return None
    if sorted(pf) != [0.0, 1.0]: return None   # skip unresolved / 50-50 / disputed
    ev = (m.get("events") or [{}])[0]
    return {"id": m["id"], "q": m.get("question"), "end": m.get("endDate"),
            "closed": m.get("closedTime") or m.get("umaEndDate"),
            "start": m.get("startDate") or m.get("createdAt"),
            "yes_won": pf[0] == 1.0, "yes_token": toks[0],
            "event": ev.get("id") or m.get("id"), "neg_risk": bool(m.get("negRisk")),
            "volume": float(m.get("volumeNum") or m.get("volume") or 0),
            "category": m.get("category") or ev.get("category")}

_lock, _next = threading.Lock(), [0.0]
def throttle(per_sec=17):      # documented price-history limit: 200 requests / 10 s
    with _lock:
        t = max(time.time(), _next[0]); _next[0] = t + 1 / per_sec
    time.sleep(max(0, t - time.time()))

def fetch_window(w):
    """All kept markets with end date in one window; cached per window so fetch can resume."""
    f = os.path.join(WIN_DIR, f"{w[0]}.json")
    if os.path.exists(f): return json.load(open(f))
    out, scanned, cur = [], 0, None
    while True:
        q = {"closed": "true", "limit": 100, "end_date_min": w[0], "end_date_max": w[1], "volume_num_min": MIN_VOLUME}
        if cur: q["after_cursor"] = cur
        throttle(8)
        d = get_json(GAMMA, q, retries=8) or {}
        scanned += len(d.get("markets") or [])
        out += [x for x in map(parse, d.get("markets") or []) if x]
        cur = d.get("next_cursor")
        if not cur or not d.get("markets"): break
    res = {"scanned": scanned, "markets": out}
    json.dump(res, open(f, "w"))
    return res

def fetch_markets():
    if os.path.exists(MKT_FILE):
        return json.load(open(MKT_FILE))
    wins, d, stop = [], datetime.fromisoformat(END_MIN), datetime.fromisoformat(END_MAX)
    while d < stop:
        e = min(d + timedelta(days=5), stop); wins.append((d.strftime("%Y-%m-%d"), e.strftime("%Y-%m-%d"))); d = e
    seen, scanned = {}, 0
    with ThreadPoolExecutor(8) as ex:
        for i, res in enumerate(ex.map(fetch_window, wins), 1):
            scanned += res["scanned"]
            for m in res["markets"]: seen[m["id"]] = m      # windows share edges, so de-duplicate
            if i % 20 == 0: print(f"  window {i}/{len(wins)}: scanned {scanned}, kept {len(seen)}", flush=True)
    out = sorted(seen.values(), key=lambda m: int(m["id"]))
    print(f"  scanned {scanned}, kept {len(out)}", flush=True)
    json.dump(out, open(MKT_FILE, "w"))
    return out

def entries(m):
    """Entry times at which this market existed and was still open."""
    end, closed, start = ts(m["end"]), ts(m["closed"]), ts(m["start"])
    if not end: return []
    es = [int(end - H * 86400) for H in HORIZONS]
    return [e for e in es if not (closed and closed <= e) and not (start and start > e)]

def sample(mk):
    """Seeded random order of whole events, cut at MAX_CALLS lookups. Ignores price and outcome."""
    byev = {}
    for m in mk:
        n = len(entries(m))
        if n: byev.setdefault(m["event"], []).append((m, n))
    keys = sorted(byev, key=str); random.Random(7).shuffle(keys)
    out, calls, total = [], 0, sum(n for v in byev.values() for _, n in v)
    used = 0
    for k in keys:
        if calls >= MAX_CALLS: break
        used += 1
        for m, n in byev[k]: out.append(m); calls += n
    print(f"Eligible: {sum(map(len, byev.values()))} markets / {len(byev)} events / {total} lookups. Using {len(out)} markets / {used} events / {calls} lookups.", flush=True)
    return out

def fetch_hist(m):
    f = os.path.join(HIST_DIR, f"{m['id']}.json")
    if os.path.exists(f): return
    pts = []
    for e in entries(m):       # as_of = last observed price at or before the entry time
        throttle()
        d = (get_json(HIST, {"token_id": m["yes_token"], "as_of": e}, retries=7) or {}).get("data") or []
        pts += [{"t": x["timestamp"], "p": x["price"]} for x in d]
    json.dump(pts, open(f, "w"))

def price_at(hist, t, max_stale=2 * 86400):
    best = None
    for pt in hist:
        if pt["t"] <= t: best = pt
        else: break
    if best and t - best["t"] <= max_stale: return float(best["p"])
    return None

def run():
    mk = json.load(open(MKT_FILE))
    print(f"Resolved binary markets in cache: {len(mk)} (end dates {END_MIN}..{END_MAX}, volume >= ${MIN_VOLUME})")
    print(f"Fee: Polymarket US taker formula theta*p*(1-p), theta={THETA_DEFAULT} (worst case {THETA_WORST})\n")
    for H in HORIZONS:
        bets = []
        for m in mk:
            f = os.path.join(HIST_DIR, f"{m['id']}.json")
            if not os.path.exists(f): continue
            end, closed = ts(m["end"]), ts(m["closed"])
            if not end: continue
            entry = end - H * 86400
            if closed and closed <= entry: continue      # already over at entry time
            st_ = ts(m["start"])
            if st_ and st_ > entry: continue
            hist = sorted(json.load(open(f)), key=lambda x: x["t"])
            p = price_at(hist, entry)
            if p is None or not (LO <= p <= HI): continue
            bets.append({"p": p, "no_won": not m["yes_won"], "event": m["event"], "cat": m.get("category")})
        if not bets:
            print(f"H={H}d: no qualifying bets"); continue
        n = len(bets); nev = len({b['event'] for b in bets})
        implied = st.mean(b["p"] for b in bets); actual = sum(not b["no_won"] for b in bets) / n
        print(f"=== Entry {H} day(s) before scheduled end: {n} bets across {nev} events ===")
        print(f"  avg Yes price {implied*100:.2f}c, actual Yes rate {actual*100:.2f}%  (gap {100*(implied-actual):+.2f} pts)")
        for theta in (0.0, THETA_API, THETA_DEFAULT, THETA_WORST):
            for s in SLIPPAGES:
                rois = []
                for b in bets:
                    cost = min(0.999, 1 - b["p"] + s)
                    fee = taker_fee_per_contract(cost, theta)
                    rois.append(((1.0 if b["no_won"] else 0.0) - cost - fee) / (cost + fee))
                mean = st.mean(rois)
                # bootstrap by event (bets in one event move together)
                byev = {}
                for b, r in zip(bets, rois): byev.setdefault(b["event"], []).append(r)
                evs = [(sum(v), len(v)) for v in byev.values()]; rng = random.Random(1); boots = []
                for _ in range(1000):
                    smp = rng.choices(evs, k=len(evs))
                    boots.append(sum(x[0] for x in smp) / sum(x[1] for x in smp))
                boots.sort()
                print(f"  theta={theta} slip={s*100:.1f}c: avg return/bet {mean*100:+.2f}%  95% CI [{boots[25]*100:+.2f}%, {boots[975]*100:+.2f}%]  total on $10/bet ${mean*10*n:+.0f}")
        # one bet per event, at the default fee and 1c slippage
        rng = random.Random(2); pick = {}
        for b in bets: pick.setdefault(b["event"], []).append(b)
        one = [rng.choice(v) for v in pick.values()]
        r1 = [((1.0 if b["no_won"] else 0) - min(.999, 1-b["p"]+.01) - taker_fee_per_contract(min(.999,1-b["p"]+.01))) / (min(.999,1-b["p"]+.01) + taker_fee_per_contract(min(.999,1-b["p"]+.01))) for b in one]
        print(f"  one bet per event (theta={THETA_DEFAULT}, slip 1c): {len(one)} bets, avg return/bet {st.mean(r1)*100:+.2f}%, losses {sum(not b['no_won'] for b in one)}")
        # by price bucket
        for lo, hi in [(0.01, 0.03), (0.03, 0.06), (0.06, 0.10001)]:
            bb = [b for b in bets if lo <= b["p"] < hi]
            if bb:
                print(f"  bucket {lo*100:.0f}-{min(hi,0.10)*100:.0f}c: {len(bb)} bets, avg price {st.mean(b['p'] for b in bb)*100:.2f}c, Yes happened {100*sum(not b['no_won'] for b in bb)/len(bb):.2f}%")
        print()

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "fetch":
        mk = sample(fetch_markets())
        print(f"Fetching price history for {len(mk)} markets (cached, resumable)...")
        done = [0]
        def job(m):
            try: fetch_hist(m)
            except Exception as e: print("  hist error", m["id"], e)
            done[0] += 1
            if done[0] % 500 == 0: print(f"  {done[0]}/{len(mk)}", flush=True)
        with ThreadPoolExecutor(12) as ex: list(ex.map(job, mk))
        print("done")
    else:
        run()
