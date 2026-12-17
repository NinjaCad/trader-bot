"""Backtest: two-sided 2.1x hedge on live game markets (Kalshi + Polymarket). Fake money only.

Strategy (Caedmon's idea):
  1. On a 2-team game, buy team X when X's price is <= T (T = 1/2.1 = 47.6c, i.e. 2.1x payout).
  2. Wait (no deadline) for the OTHER team's price to drop to <= T2, then buy it too.
     If both fill: you hold 1 contract of each team -> pays exactly $1 whoever wins -> locked profit.
  3. If leg 2 never fills: leg 1 is an ordinary bet (held to the end, or sold at a stop-loss).

Data (public, read-only, no keys):
  Kalshi  : settled game markets + 1-minute candlesticks (real yes bid/ask).
  Polymarket: main-exchange game markets + 1-minute price history (mid/last only, no bid/ask,
              so we ASSUME a 1c spread). Polymarket US has no public price history; same games.

Fees (per contract, price p in dollars):
  Kalshi taker  0.07  * p*(1-p)  (fee schedule eff. 2026-07-07; game series have maker mult 0)
  Kalshi maker  0
  Poly US taker 0.095 * p*(1-p)  (public fee page; 0.117 per CFTC filing = worst case)
  Poly US maker 0

Usage:  python3 hedge.py fetch     # download + cache (resumable)
        python3 hedge.py run       # results -> stdout and hedge_results.txt
"""
import json, os, sys, time, random, statistics as st, re
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from common import get_json
except ImportError:
    import urllib.request, urllib.parse, urllib.error
    def get_json(url, params=None, retries=4, timeout=30):
        if params: url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        last = None
        for i in range(retries):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "hedge-research/0.1", "Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode())
            except urllib.error.HTTPError as e:
                last = e
                if e.code == 404: return None
                time.sleep(1.5 * (i + 1) * (3 if e.code == 429 else 1))
            except Exception as e:
                last = e; time.sleep(1.5 * (i + 1))
        raise RuntimeError(f"GET failed {url}: {last}")

KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
GAMMA = "https://gamma-api.polymarket.com"
PRICES = "https://data-api.polymarket.com/v2/prices-history"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data"); os.makedirs(DATA, exist_ok=True)
KC = os.path.join(DATA, "kalshi_candles"); os.makedirs(KC, exist_ok=True)
PH = os.path.join(DATA, "poly_hist"); os.makedirs(PH, exist_ok=True)

DAYS_BACK = 35                       # games settled in the last N days
LEAGUES = {  # kalshi series : polymarket slug prefix / tag
    "KXNBAGAME": ("nba", "nba"),
    "KXNHLGAME": ("nhl", "nhl"),
    "KXNCAAMBGAME": ("cbb", "ncaa-basketball"),
}
MIN_K_VOL = 20000      # Kalshi contracts traded per team market (liquidity filter)
MIN_K_VOL_CBB = 20000
MIN_P_VOL = 1000          # only drops dead markets; liquidity is judged on PRE-GAME volume (see PRE_VOL)
# Liquidity is judged on contracts traded on Kalshi in the ~11h BEFORE the game starts (both teams). Total volume
# would be a look-ahead: close games trade more in-game, and those are the games where leg 2 fills.
PRE_VOL, HI_VOL = 100_000, 1_000_000
WINDOW_H = 14          # hours of history before game end
LIVE_H = 2.5           # assumed game length when start time unknown (basketball/hockey)
P_HALF_SPREAD = 0.005  # Polymarket assumed half-spread (1c spread)

K_TAKER, P_TAKER, P_TAKER_WORST = 0.07, 0.095, 0.117

def iso(s):
    if not s: return None
    try: return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError: return None

def dollars(x):
    """Kalshi price fields: int cents, or '0.4500' strings (…_dollars)."""
    if x is None or x == "": return None
    try: f = float(x)
    except Exception: return None
    return f / 100 if f > 1.0001 else f

def ohlc_close(c, key):
    v = c.get(key)
    if isinstance(v, dict):
        return dollars(v.get("close_dollars", v.get("close")))
    return dollars(c.get(key + "_close") or c.get(key + "_dollars"))

# ---------------------------------------------------------------- fetch
def kalshi_markets(series):
    f = os.path.join(DATA, f"k_{series}.json")
    if os.path.exists(f): return json.load(open(f))
    out, cur = [], None
    min_close = int(time.time() - DAYS_BACK * 86400)
    while True:
        p = {"series_ticker": series, "status": "settled", "limit": 1000, "min_close_ts": min_close}
        if cur: p["cursor"] = cur
        d = get_json(f"{KALSHI}/markets", p) or {}
        out += d.get("markets", [])
        cur = d.get("cursor")
        if not cur or not d.get("markets"): break
    json.dump(out, open(f, "w")); print(f"  {series}: {len(out)} settled markets")
    return out

def kalshi_candles(series, m):
    f = os.path.join(KC, m["ticker"] + ".json")
    if os.path.exists(f): return
    end = iso(m.get("close_time")) or iso(m.get("expiration_time"))
    if not end: return
    end = min(end, time.time())
    p = {"start_ts": int(end - WINDOW_H * 3600), "end_ts": int(end), "period_interval": 1}
    d = get_json(f"{KALSHI}/series/{series}/markets/{m['ticker']}/candlesticks", p)
    if not d or not d.get("candlesticks"):
        d = get_json(f"{KALSHI}/historical/markets/{m['ticker']}/candlesticks", p)   # older data moved here
    json.dump((d or {}).get("candlesticks", []), open(f, "w"))

def poly_events(prefix, tag):
    f = os.path.join(DATA, f"p_{prefix}.json")
    if os.path.exists(f): return json.load(open(f))
    # One query per day: Gamma caps page size, and pages over 50 are only served gzipped.
    out, seen, pages = [], set(), []
    day0 = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=DAYS_BACK + 2)
    for i in range(DAYS_BACK + 3):
        off = 0
        while True:
            page = get_json(f"{GAMMA}/events", {"tag_slug": tag, "closed": "true", "limit": 50, "offset": off,
                            "end_date_min": (day0 + timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                            "end_date_max": (day0 + timedelta(days=i + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")})
            if not page: break
            pages.append(page); off += len(page)
            if len(page) < 50: break
    for page in pages:
        for ev in page:
            if not (ev.get("slug") or "").startswith(prefix + "-") or ev["slug"] in seen: continue
            for m in ev.get("markets", []):
                outs = jl(m.get("outcomes")); toks = jl(m.get("clobTokenIds")); pr = jl(m.get("outcomePrices"))
                if not (outs and toks and pr) or len(outs) != 2: continue
                if [o.lower() for o in outs] == ["yes", "no"]: continue        # props, not the moneyline
                smt = (m.get("sportsMarketType") or "").lower()
                if smt and smt != "moneyline": continue
                if not smt and m.get("slug") != ev.get("slug"): continue
                try: pf = [float(x) for x in pr]
                except Exception: continue
                if sorted(pf) != [0.0, 1.0]: continue
                out.append({"slug": ev["slug"], "outcomes": outs, "tokens": toks, "winner": pf.index(1.0),
                            "start": m.get("gameStartTime") or ev.get("startTime"),
                            "end": m.get("closedTime") or ev.get("closedTime") or m.get("endDate"),
                            "volume": float(m.get("volumeNum") or m.get("volume") or 0)})
                seen.add(ev["slug"])
                break
    json.dump(out, open(f, "w")); print(f"  poly {prefix}: {len(out)} resolved moneyline games")
    return out

def jl(x):
    if isinstance(x, str):
        try: return json.loads(x)
        except Exception: return None
    return x

def poly_hist(g):
    f = os.path.join(PH, g["slug"] + ".json")
    if os.path.exists(f): return
    end = iso(g["end"]) or time.time()
    st_ = iso(g["start"])
    a = int((st_ - (WINDOW_H - LIVE_H) * 3600) if st_ else end - WINDOW_H * 3600)
    # clob /prices-history was retired (HTTP 410, Dec 2026); this is its documented replacement.
    # 1-minute data is only kept for recent games, so older ones fall back to 5-minute data.
    for bucket in (60, 300):
        rows, cur = [], None
        while True:
            p = {"token_id": g["tokens"][0], "start": a, "end": int(end) + 3600, "bucket_seconds": bucket}
            if cur: p["cursor"] = cur
            h = get_json(PRICES, p) or {}
            rows += [{"t": x["timestamp"], "p": x["price"], "res": x["resolution_seconds"]} for x in h.get("data", [])]
            cur = (h.get("pagination") or {}).get("next_cursor")
            if not cur: break
        if len(rows) >= 30: break
    json.dump(rows, open(f, "w"))

def fetch():
    jobs = []
    for series, (prefix, tag) in LEAGUES.items():
        km = kalshi_markets(series)
        jobs += [("k", series, m) for m in km if (m.get("volume") or m.get("volume_fp") or 0) and float(m.get("volume") or m.get("volume_fp") or 0) >= (MIN_K_VOL_CBB if prefix == "cbb" else MIN_K_VOL)]
        pe = poly_events(prefix, tag)
        jobs += [("p", prefix, g) for g in pe if g["volume"] >= MIN_P_VOL]
    print(f"fetching {len(jobs)} price histories (cached, resumable)")
    done = [0]
    def job(j):
        try:
            if j[0] == "k": kalshi_candles(j[1], j[2])
            else: poly_hist(j[2])
        except Exception as e: print("  err", j[0], e)
        done[0] += 1
        if done[0] % 200 == 0: print(f"  {done[0]}/{len(jobs)}", flush=True)
    with ThreadPoolExecutor(4) as ex: list(ex.map(job, jobs))
    print("done")

# ---------------------------------------------------------------- build games
EVT_RE = re.compile(r"-(\d{2})([A-Z]{3})(\d{2})")
MON = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}

def kalshi_games():
    games = []
    for series, (prefix, _) in LEAGUES.items():
        f = os.path.join(DATA, f"k_{series}.json")
        if not os.path.exists(f): continue
        byev = {}
        for m in json.load(open(f)): byev.setdefault(m["event_ticker"], []).append(m)
        for ev, ms in byev.items():
            if len(ms) != 2: continue                     # skip events with a tie market etc.
            if sorted(m.get("result") for m in ms) != ["no", "yes"]: continue
            # occurrence_datetime is tip-off/puck-drop + 3h (checked against Polymarket start times)
            start = (iso(ms[0].get("occurrence_datetime")) or 0) - 3 * 3600 or None
            series_, prevol = [], 0.0
            for m in ms:
                cf = os.path.join(KC, m["ticker"] + ".json")
                if not os.path.exists(cf): break
                cs = json.load(open(cf))
                rows = {}
                for c in cs:
                    t = c.get("end_period_ts"); b = ohlc_close(c, "yes_bid"); a = ohlc_close(c, "yes_ask")
                    if t and b is not None and a is not None and a > 0: rows[int(t)] = (b, a)
                    if t and start and t <= start: prevol += float(c.get("volume_fp") or c.get("volume") or 0)
                series_.append(rows)
            if len(series_) != 2 or not series_[0] or not series_[1]: continue
            mt = EVT_RE.search(ev); date = None
            if mt: date = f"20{mt.group(1)}-{MON[mt.group(2)]:02d}-{int(mt.group(3)):02d}"
            codes = [m["ticker"].rsplit("-", 1)[1].lower() for m in ms]
            games.append({"league": prefix, "id": ev, "date": date, "codes": codes,
                          "names": [m.get("yes_sub_title") or c for m, c in zip(ms, codes)],
                          "winner": [m.get("result") for m in ms].index("yes"), "k": series_,
                          "prevol": prevol, "start": start})
    return games

def poly_games():
    out = []
    for series, (prefix, _) in LEAGUES.items():
        f = os.path.join(DATA, f"p_{prefix}.json")
        if not os.path.exists(f): continue
        for g in json.load(open(f)):
            hf = os.path.join(PH, g["slug"] + ".json")
            if not os.path.exists(hf): continue
            raw = json.load(open(hf)); h = {int(x["t"]): float(x["p"]) for x in raw}
            if len(h) < 30: continue
            parts = g["slug"].split("-")
            out.append({"league": prefix, "slug": g["slug"], "codes": parts[1:3], "date": "-".join(parts[3:6]),
                        "outcomes": g["outcomes"], "winner": g["winner"], "start": iso(g["start"]), "p": h, "res": max(x["res"] for x in raw)})
    return out

ALIAS = {"cal": "cgy", "mon": "mtl", "las": "vgk"}   # Polymarket NHL code -> Kalshi code

def norm_name(s):
    s = re.sub(r"[^a-z0-9 ]", "", s.lower().replace("&", "").replace("-", " ").replace("st.", "state"))
    return re.sub(r"^state ", "saint ", s).strip()

def name_match(kn, pn):
    kn, pn = norm_name(kn), norm_name(pn)
    return pn == kn or pn.startswith(kn + " ")

def match(kg, pg):
    """Pair Kalshi and Polymarket games: same league, date within 1 day, same team codes."""
    idx = {}
    for p in pg: idx.setdefault(p["league"], []).append(p)
    pairs = []
    for k in kg:
        if not k["date"]: continue
        kd = datetime.strptime(k["date"], "%Y-%m-%d")
        cands = []
        for p in idx.get(k["league"], []):
            try: pd = datetime.strptime(p["date"], "%Y-%m-%d")
            except ValueError: continue
            if abs((kd - pd).days) > 1: continue
            pc = [c.lower() for c in p["codes"]]
            if k["league"] == "nhl": pc = [ALIAS.get(c, c) for c in pc]
            def same(a, b): return a == b or (len(a) >= 2 and len(b) >= 2 and (a.startswith(b) or b.startswith(a)))
            # map kalshi team i -> poly outcome index j
            m = None
            if same(k["codes"][0], pc[0]) and same(k["codes"][1], pc[1]): m = [0, 1]
            elif same(k["codes"][0], pc[1]) and same(k["codes"][1], pc[0]): m = [1, 0]
            if k["league"] == "cbb":     # college codes differ between venues: use team names
                a, b = k["names"]; x, y = p["outcomes"]
                m = [0, 1] if name_match(a, x) and name_match(b, y) else [1, 0] if name_match(a, y) and name_match(b, x) else None
            if m is None: continue
            # slug codes are in outcome order on Polymarket sports markets; double-check winner agrees
            cands.append((abs((kd - pd).days), len(cands), p, m))
        if cands:
            _, _, p, m = min(cands); pairs.append((k, p, m))    # prefer the same-date game
    return pairs

# ---------------------------------------------------------------- price grids
def grid_kalshi(k):
    """Per minute: (askA, askB, bidA, bidB). Buying 'No on A' is an alternative way to own B."""
    ts = sorted(set(k["k"][0]) | set(k["k"][1]))
    out, la, lb = {}, None, None
    for t in ts:
        la = k["k"][0].get(t, la); lb = k["k"][1].get(t, lb)
        if not la or not lb: continue
        bA, aA = la; bB, aB = lb
        askA = min(aA, 1 - bB if bB > 0 else 1); askB = min(aB, 1 - bA if bA > 0 else 1)
        bidA = max(bA, 1 - aB if aB < 1 else 0); bidB = max(bB, 1 - aA if aA < 1 else 0)
        out[t] = (askA, askB, bidA, bidB)
    return out

def grid_poly(p, flip=False):
    out = {}
    for t, pa in sorted(p["p"].items()):
        if flip: pa = 1 - pa
        h = P_HALF_SPREAD
        out[t - t % 60] = (min(1, pa + h), min(1, 1 - pa + h), max(0, pa - h), max(0, 1 - pa - h))
    return out

def ffill(g, ts, max_age=None):
    """Carry the last quote forward; with max_age, a quote older than that counts as missing."""
    out, last, lt = [], None, None
    for t in ts:
        if t in g: last, lt = g[t], t
        out.append(last if last and (max_age is None or t - lt <= max_age) else None)
    return out

def game_end(rows, ts):
    """First minute where one side is >= 97c: game effectively over, stop trading there."""
    for t, r in zip(ts, rows):
        if r and (r[2] >= 0.97 or r[3] >= 0.97): return t
    return ts[-1] if ts else None

# ---------------------------------------------------------------- simulate
def fee(venue, p, maker, theta_p=P_TAKER):
    if maker: return 0.0
    return (K_TAKER if venue == "K" else theta_p) * p * (1 - p)

def limit_px(v, p):
    """Kalshi game markets trade in whole cents; Polymarket in 0.1c."""
    return int(p * 100 + 1e-9) / 100 if v == "K" else p

def fill(v, ask, prev, limit, maker, theta):
    """Price and fee for a buy at `limit`, or None. A limit order only earns the maker price/fee if it was
    resting first (ask was above the limit a minute ago). Otherwise it takes the ask and pays the fee."""
    lim = limit_px(v, limit) if maker else limit
    if ask > lim + 1e-9: return None
    if maker and prev is not None and prev > lim + 1e-9: return lim, 0.0
    return ask, fee(v, ask, False, theta)

def sim(ts, books, winner, start_live, cfg):
    """books: {'K': rows, 'P': rows} aligned to ts. Returns a trade dict or None."""
    T, T2, maker, stop, live_only, mode = cfg["T"], cfg["T2"], cfg["maker"], cfg["stop"], cfg["live"], cfg["mode"]
    venues1 = cfg["v1"]
    leg1, prev, floor = None, {}, cfg.get("floor", 0)
    for i, t in enumerate(ts):
        if live_only and start_live and t < start_live: continue
        last = dict(prev)
        for v in books:
            if books[v][i]: prev[v, 0], prev[v, 1] = books[v][i][0], books[v][i][1]
        if leg1 is None:
            for v in venues1:
                r = books[v][i]
                if not r: continue
                for side in (0, 1):
                    if r[side] < floor: continue
                    f = fill(v, r[side], last.get((v, side)), T, maker, cfg["theta"])
                    if f:
                        leg1 = {"t": t, "side": side, "px": f[0], "v": v, "fee": f[1]}
                        break
                if leg1: break
            continue
        # leg 2: other side, on allowed venue(s)
        other = 1 - leg1["side"]
        v2s = [x for x in books if x != leg1["v"]] if mode == "cross" else ([leg1["v"]] if mode == "same" else list(books))
        for v in v2s:
            r = books[v][i]
            if not r: continue
            cost1 = leg1["px"] + leg1["fee"]
            f = fill(v, r[other], last.get((v, other)), 0.99 - cost1 if T2 == "lock" else T2, maker, cfg["theta"])
            if f and not (T2 == "lock" and 1 - cost1 - sum(f) < 0.01 - 1e-9):
                cost = cost1 + sum(f)
                return {"filled": True, "pnl": 1 - cost, "cap": cost, "wait_min": (t - leg1["t"]) / 60}
        # stop-loss on leg 1 (taker sell at bid)
        r = books[leg1["v"]][i]
        if stop and r and r[2 + leg1["side"]] <= stop:
            b = r[2 + leg1["side"]]
            pnl = b - fee(leg1["v"], b, False, cfg["theta"]) - leg1["px"] - leg1["fee"]
            return {"filled": False, "stopped": True, "pnl": pnl, "cap": leg1["px"] + leg1["fee"]}
    if leg1 is None: return None
    pnl = (1.0 if winner == leg1["side"] else 0.0) - leg1["px"] - leg1["fee"]
    return {"filled": False, "stopped": False, "pnl": pnl, "cap": leg1["px"] + leg1["fee"], "won": winner == leg1["side"]}

def summarize(name, trades, ngames):
    if not trades: return f"{name}: no trades ({ngames} games)"
    n = len(trades); fl = [x for x in trades if x["filled"]]; un = [x for x in trades if not x["filled"]]
    pnl = [x["pnl"] for x in trades]; cap = sum(x["cap"] for x in trades)
    rng = random.Random(1); boots = []
    for _ in range(2000):
        s = [rng.choice(trades) for _ in trades]
        boots.append(sum(x["pnl"] for x in s) / sum(x["cap"] for x in s))
    boots.sort()
    waits = sorted(x["wait_min"] for x in fl)
    unl = [x["pnl"] for x in un]
    lines = [f"{name}: {ngames} games, {n} trades",
             f"   leg 2 filled {len(fl)}/{n} = {100*len(fl)/n:.0f}%   median wait {waits[len(waits)//2]:.0f} min" if fl else f"   leg 2 filled 0/{n}",
             f"   locked profit when filled: avg {100*st.mean(x['pnl'] for x in fl):+.2f}c per $1 pair" if fl else "",
             f"   unfilled: {len(un)}  avg P&L {100*st.mean(unl):+.1f}c/contract  (won {sum(1 for x in un if x.get('won'))}, lost {sum(1 for x in un if x.get('won') is False)}, stopped {sum(1 for x in un if x.get('stopped'))})" if un else "",
             f"   TOTAL: {100*sum(pnl):+.1f}c over {n} trades = avg {100*st.mean(pnl):+.2f}c/trade, return on capital {100*sum(pnl)/cap:+.2f}%  95% CI [{100*boots[50]:+.2f}%, {100*boots[1950]:+.2f}%]"]
    return "\n".join(l for l in lines if l)

def run():
    kg, pg = kalshi_games(), poly_games()
    allk = len(kg); kg = [k for k in kg if k["prevol"] >= PRE_VOL]
    pairs = match(kg, pg)
    ps = {p["slug"] for _, p, _ in pairs}; pg = [p for p in pg if p["slug"] in ps]   # same liquid games on Polymarket
    n = lambda xs: ", ".join(f"{lg} {sum(x['league'] == lg for x in xs)}" for lg, _ in LEAGUES.values())
    out = [f"Data: {allk} Kalshi games with candles, {len(kg)} liquid before the game ({n(kg)}), {len(pairs)} of those matched on Polymarket ({n(pg)})",
           f"Leagues: {', '.join(LEAGUES)}; last {DAYS_BACK} days; liquid = >= {PRE_VOL:,} Kalshi contracts traded before the game",
           "Polymarket prices are mid/last with an ASSUMED 1c spread; Kalshi uses real bid/ask.", ""]
    mism = sum(1 for k, p, m in pairs if m[k["winner"]] != p["winner"])
    out.append(f"Settlement check: {mism} matched games where the two venues disagree on the winner (dropped)\n")
    pairs = [x for x in pairs if x[1]["winner"] == x[2][x[0]["winner"]]]

    base = {"T": 1 / 2.1, "T2": 1 / 2.1, "maker": False, "stop": None, "live": False, "mode": "any", "theta": P_TAKER}
    scen = [
        ("A. Your rule, taker orders (pay the ask + fees), hold if unfilled", {}),
        ("B. Same, limit orders at 47.6c (no fee when resting; optimistic fills)", {"maker": True}),
        ("C. Limit orders, live (in-game) entries only", {"maker": True, "live": True}),
        ("D. Limit orders, stop-loss sell if leg-1 bid falls to 25c", {"maker": True, "stop": 0.25}),
        ("E. Limit orders, leg 2 at ANY price that still locks >= 1c", {"maker": True, "T2": "lock"}),
        ("F. Taker, Poly worst-case fee theta 0.117", {"theta": P_TAKER_WORST}),
        ("G. Limit orders, entry at 45c instead of 47.6c", {"maker": True, "T": 0.45, "T2": 0.45}),
        ("H. Your rule, live entries only, taker orders", {"live": True}),
        ("I. Live only, taker, first team must be close to 2.1x (44-47.6c, not a 5x longshot)", {"live": True, "floor": 0.44}),
        ("J. Same as I with limit orders", {"live": True, "floor": 0.44, "maker": True}),
    ]
    def runset(label, games):
        out.append(f"==================== {label} ====================")
        for name, over in scen:
            cfg = dict(base, **over)
            trades = []
            for ts, books, winner, live in games:
                cfg2 = dict(cfg, v1=list(books), mode=("cross" if len(books) == 2 else "same"))
                r = sim(ts, books, winner, live, cfg2)
                if r: trades.append(r)
            out.append(summarize(name, trades, len(games)))
        out.append("")

    # 1) cross-venue: leg 1 on either venue, leg 2 on the OTHER venue (two accounts)
    cross, hi = [], []
    for k, p, m in pairs:
        gk = grid_kalshi(k); gp = grid_poly(p, flip=(m[0] == 1))
        ts = sorted(set(gk) | set(gp))
        rk, rp = ffill(gk, ts), ffill(gp, ts, 60)   # never trade on a stale 5-min Polymarket price
        end = game_end(rk, ts); ts2 = [t for t in ts if t <= end]
        live = p["start"] or k["start"] or (end - LIVE_H * 3600)
        if k["prevol"] >= HI_VOL: hi.append(len(cross))
        cross.append((ts2, {"K": rk[:len(ts2)], "P": rp[:len(ts2)]}, k["winner"], live))
    if cross: runset("CROSS-VENUE (Kalshi + Polymarket, one leg each)", cross)

    if hi: runset(f"CROSS-VENUE, HIGHEST LIQUIDITY (>= {HI_VOL:,} Kalshi contracts before the game)", [cross[i] for i in hi])

    # 2) single venue Kalshi (more games, real bid/ask)
    single = []
    for k in kg:
        gk = grid_kalshi(k); ts = sorted(gk); rk = ffill(gk, ts)
        if not ts: continue
        end = game_end(rk, ts); ts2 = [t for t in ts if t <= end]
        single.append((ts2, {"K": rk[:len(ts2)]}, k["winner"], k["start"] or end - LIVE_H * 3600))
    runset("KALSHI ONLY (both legs on Kalshi)", single)

    # 3) single venue Polymarket
    sp = []
    for p in pg:
        gp = grid_poly(p); ts = sorted(gp); rp = ffill(gp, ts)
        end = game_end(rp, ts); ts2 = [t for t in ts if t <= end]
        sp.append((ts2, {"P": rp[:len(ts2)]}, p["winner"], p["start"] or end - LIVE_H * 3600))
    runset("POLYMARKET ONLY (both legs on Polymarket, assumed 1c spread)", sp)

    for label, over in (("A (taker)", {}), ("H (live, taker)", {"live": True}), ("B (limit)", {"maker": True})):
        for vn, gs, lgs in (("Kalshi-only", single, [k["league"] for k in kg]), ("Cross-venue", cross, [k["league"] for k, _, _ in pairs])):
            out.append(f"{vn} scenario {label} by league:")
            for lg, _ in LEAGUES.values():
                sub = [g for g, l in zip(gs, lgs) if l == lg]
                mode = "same" if vn == "Kalshi-only" else "cross"
                tr = [x for g in sub if (x := sim(*g, dict(base, **over, v1=list(g[1]), mode=mode)))]
                out.append(summarize(f"  {lg}", tr, len(sub)))
    out.append("")
    out.append("Cross-venue scenario A on recent games only (1-minute Polymarket data):")
    rec = [g for g, (_, p, _) in zip(cross, pairs) if p["res"] == 60]
    out.append(summarize("  recent", [x for g in rec if (x := sim(*g, dict(base, v1=list(g[1]), mode="cross")))], len(rec)))
    txt = "\n".join(out); print(txt)
    open(os.path.join(HERE, "hedge_results.txt"), "w").write(txt + "\n")

if __name__ == "__main__":
    {"fetch": fetch, "run": run}.get(sys.argv[1] if len(sys.argv) > 1 else "run", run)()
