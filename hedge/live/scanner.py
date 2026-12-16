#!/usr/bin/env python3
"""WATCH-ONLY live recorder for tonight's NBA games on Kalshi + Polymarket US.
Public, unauthenticated GET requests only. There is no login, key or order code in this file.

Writes to logs/<ET date>/ (append-only, so stopping and restarting continues the same night):
  games.json    matched games, team mapping and the rules text from both sites
  quotes.csv    one row per game per poll: best bid/ask + size for each team on each site
  locks.csv     every poll where buying both teams costs < $1 after fees (at the cheapest Poly fee tier or better)
  depth.jsonl   order-book levels near 50c (queue sizes for the limit-order check)
  trades.csv    Kalshi public trades, de-duplicated
  scores.jsonl  Kalshi live score/clock feed
  results.json  final winners
All fill/P&L simulation is in report.py, from these logs.
"""
import argparse, collections, csv, datetime as dt, json, os, signal, sys, threading, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
try: import fcntl
except ImportError: fcntl = None; import msvcrt      # Windows
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
from common import CTX, UA
LOGS = os.path.join(HERE, "logs"); PIDFILE = os.path.join(LOGS, "scanner.pid"); STOPFILE = os.path.join(LOGS, "stop.request")

K = "https://api.elections.kalshi.com/trade-api/v2"
P = "https://gateway.polymarket.us/v1"
K_TAKER = 0.07
# 0.0695 = API rate, 0.095 = requested, 0.11 = published app rate (<$10k/month) and live feeCoefficient, 0.117 = worst case
THETAS = (0.0695, 0.095, 0.11, 0.117)
NICK = dict(ATL="Hawks", BOS="Celtics", BKN="Nets", CHA="Hornets", CHI="Bulls", CLE="Cavaliers", DAL="Mavericks", DEN="Nuggets",
    DET="Pistons", GSW="Warriors", HOU="Rockets", IND="Pacers", LAC="Clippers", LAL="Lakers", MEM="Grizzlies", MIA="Heat",
    MIL="Bucks", MIN="Timberwolves", NOP="Pelicans", NYK="Knicks", OKC="Thunder", ORL="Magic", PHI="76ers", PHX="Suns",
    POR="Trail Blazers", SAC="Kings", SAS="Spurs", TOR="Raptors", UTA="Jazz", WAS="Wizards")
STOP = False
blocked = collections.defaultdict(float); strikes = collections.Counter()
PACE = 0.15; pace_lock = threading.Lock(); next_slot = 0.0     # Kalshi rate-limits bursts: about 7 requests/s in total

def wait_turn():
    global next_slot
    with pace_lock: slot = max(time.time(), next_slot); next_slot = slot + PACE
    time.sleep(max(0, slot - time.time()))

def log(*a): print(dt.datetime.now().strftime("%H:%M:%S"), *a, flush=True)
def iso(t=None): return dt.datetime.fromtimestamp(t or time.time(), dt.UTC).isoformat(timespec="milliseconds")
def epoch(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()

def get(url, params=None, timeout=5):
    """One attempt. Returns (json, cache_age_seconds, time_received) or (None, None, t). Backs off per host on 429."""
    host = url.split("/")[2]
    if time.time() < blocked[host]: return None, None, time.time()
    if params: url += "?" + urllib.parse.urlencode(params)
    if url.startswith(K):
        wait_turn()
        if time.time() < blocked[host]: return None, None, time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            d = json.loads(r.read()); age = int(r.headers.get("age") or 0); strikes[host] = 0
            return d, age, time.time()
    except urllib.error.HTTPError as e:
        if (e.code == 429 or e.code >= 500) and time.time() < blocked[host]: pass      # same burst, already pausing
        elif e.code == 429 or e.code >= 500:
            strikes[host] += 1; w = min(60, 2 ** strikes[host]); blocked[host] = time.time() + w
            log(f"HTTP {e.code} from {host}; pausing it {w}s")
        elif e.code != 404: log("HTTP", e.code, url.split("?")[0])
    except Exception as e: log("network:", type(e).__name__, str(e)[:80], url.split("?")[0])
    return None, None, time.time()

def must(url, params=None):
    for i in range(6):
        d = get(url, params, 20)[0]
        if d is not None: return d
        time.sleep(2 * (i + 1))
    raise RuntimeError("cannot reach " + url)

def discover(day):
    """Match by ET date + both teams. Kalshi has one market per team; Poly US has one market, long side = one team, short = other."""
    tag = day.strftime("%y%b%d").upper(); ev = collections.defaultdict(dict)
    for m in must(K + "/markets", {"series_ticker": "KXNBAGAME", "status": "open", "limit": 1000})["markets"]:
        if m["event_ticker"].startswith("KXNBAGAME-" + tag): ev[m["event_ticker"]][m["ticker"].rsplit("-", 1)[1]] = m
    poly = {}
    for e in must(P + "/events", {"limit": 200, "active": "true", "closed": "false", "tagSlug": "nba"})["events"]:
        if not e["slug"].endswith(day.isoformat()): continue
        for m in e.get("markets") or []:
            if m.get("marketType") == "moneyline" and len(m["marketSides"]) == 2:
                poly[frozenset(s["description"] for s in m["marketSides"])] = m
    games = []
    for e, ms in sorted(ev.items()):
        if len(ms) != 2: log("skip", e, list(ms)); continue
        a, b = sorted(ms); pm = poly.get(frozenset((NICK.get(a), NICK.get(b))))
        if not pm: log("no Polymarket US match for", e); continue
        long = next(s["description"] for s in pm["marketSides"] if s["long"])
        md = must(K + "/milestones", {"limit": 5, "related_event_ticker": e}).get("milestones") or [{}]
        games.append(dict(id=e, teams=[a, b], tickers={t: ms[t]["ticker"] for t in (a, b)}, slug=pm["slug"], poly_long=a if NICK[a] == long else b,
            start=epoch(pm["gameStartTime"]), milestone=md[0].get("id"), kalshi_names={t: ms[t]["yes_sub_title"] for t in (a, b)},
            poly_sides={s["description"]: "long" if s["long"] else "short" for s in pm["marketSides"]}, poly_fee=pm.get("feeCoefficient"),
            kalshi_tick=ms[a]["price_ranges"], kalshi_rules={t: ms[t]["rules_primary"] + " " + ms[t]["rules_secondary"] for t in (a, b)}, poly_rules=pm["description"]))
    return games

class Table:
    def __init__(s, path, cols):
        new = not os.path.exists(path) or not os.path.getsize(path)
        s.f = open(path, "a", newline=""); s.w = csv.DictWriter(s.f, cols)
        if new: s.w.writeheader()
    def add(s, row): s.w.writerow(row)
    def flush(s): s.f.flush()

def lv(rows): return {round(float(p), 4): float(q) for p, q in rows or [] if float(q) > 0}
def top(d, hi): return (max(d) if hi else min(d),) if d else (None,)
def comp(d): return {round(1 - p, 4): q for p, q in d.items()}    # buying one side = taking the other side's bid
def best(d, hi):
    p = top(d, hi)[0]; return (p, d[p]) if p is not None else (None, 0)

Q = ["ts", "game", "phase", "gap_ms", "poly_cache_age", "poly_state"] + [f"{s}_{c}" for s in "AB" for c in
    ("team", "k_ask", "k_asksz", "k_bid", "k_bidsz", "kno_ask", "kno_asksz", "p_ask", "p_asksz", "p_bid", "p_bidsz")]
L = ["ts", "game", "phase", "gap_ms", "poly_cache_age", "combo", "teamA", "pxA", "viaA", "teamB", "pxB", "viaB", "size", "gross"] + [f"profit_{t}" for t in THETAS]
T = ["trade_id", "ts", "ticker", "yes_price", "count", "taker_book_side", "block"]

def take_lock(f):
    """Raises OSError if another scanner holds the lock. The OS releases it when the process ends, however it ends."""
    if fcntl: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    else: os.lseek(f.fileno(), 0, os.SEEK_SET); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)

def remove(path):
    try: os.remove(path)
    except OSError: pass

def stopping(): return STOP or os.path.exists(STOPFILE)          # stop_windows.bat creates the file; stop.sh sends a signal

def main():
    global STOP
    ap = argparse.ArgumentParser(); ap.add_argument("--date"); ap.add_argument("--hours", type=float, default=8); ap.add_argument("--minutes", type=float)
    ap.add_argument("--interval", type=float, default=3); ap.add_argument("--out")
    ap.add_argument("--log", help="append messages to this file instead of the screen"); a = ap.parse_args()
    os.makedirs(LOGS, exist_ok=True)
    if a.log: sys.stdout = sys.stderr = open(a.log, "a", buffering=1, encoding="utf-8")
    lock = open(os.path.join(LOGS, ".lock"), "a+")
    try: take_lock(lock)
    except OSError: sys.exit("scanner is already running")
    if fcntl: lock.truncate(0); lock.write(str(os.getpid())); lock.flush()      # start.sh / stop.sh read this
    remove(STOPFILE)
    with open(PIDFILE, "w") as f: f.write(str(os.getpid()))
    if sys.platform == "win32":                                  # keep Windows from idle-sleeping while this runs (start.sh does it on Mac)
        import ctypes; ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    def bye(*_):
        global STOP; STOP = True
    signal.signal(signal.SIGTERM, bye); signal.signal(signal.SIGINT, bye)
    day = dt.date.fromisoformat(a.date) if a.date else (dt.datetime.now(dt.UTC) - dt.timedelta(hours=10)).date()    # US Eastern date, rolling over at 5-6 AM
    D = a.out or os.path.join(HERE, "logs", day.isoformat()); os.makedirs(D, exist_ok=True); fp = lambda n: os.path.join(D, n)
    if os.path.exists(fp("games.json")): games = json.load(open(fp("games.json"))); log("resuming", D)
    else:
        games = discover(day)
        if not games: sys.exit(f"no matched NBA games for {day}")
        json.dump(games, open(fp("games.json"), "w"), indent=1)
    res = json.load(open(fp("results.json"))) if os.path.exists(fp("results.json")) else {}
    for g in games: log(g["id"], "|", {t: f"{g['kalshi_names'][t]} = {NICK[t]}" for t in g["teams"]}, "| Poly long =", g["poly_long"], "| starts", dt.datetime.fromtimestamp(g["start"]).strftime("%H:%M"), "|", g["slug"])
    seen, last = set(), {}
    if os.path.exists(fp("trades.csv")):
        for r in csv.DictReader(open(fp("trades.csv"))):
            seen.add(r["trade_id"]); last[r["ticker"]] = max(last.get(r["ticker"], 0), epoch(r["ts"]))
    began = time.time()
    q, lk, tr = Table(fp("quotes.csv"), Q), Table(fp("locks.csv"), L), Table(fp("trades.csv"), T)
    dep, sco = open(fp("depth.jsonl"), "a"), open(fp("scores.jsonl"), "a")
    pool = ThreadPoolExecutor(12); tick_of = {g["tickers"][t]: (g, t) for g in games for t in g["teams"]}
    n = nl = 0; t_st = t_hb = 0; did_tr, did_sc = {}, {}; end = began + (a.minutes * 60 if a.minutes else a.hours * 3600)

    def trades(tk):
        new, cur, t0 = [], None, int(last.get(tk, began)) - 2
        for _ in range(30):
            d = get(K + "/markets/trades", {"ticker": tk, "limit": 1000, "min_ts": t0, **({"cursor": cur} if cur else {})})[0]
            if d is None: return None                   # incomplete: keep the old position and retry next time
            new += d["trades"]; cur = d.get("cursor")
            if not cur or not d["trades"]: break
        else: log("trade backlog too deep for", tk)
        return new

    tickers = lambda gs: [x for g in gs for x in g["tickers"].values()]
    def due(keys, done, every, most):
        """The longest-waiting few, so a busy night is spread over several polls instead of sent in one burst."""
        ks = sorted((k for k in keys if c0 - done.get(k, 0) > every), key=lambda k: done.get(k, 0))[:most]
        done.update({k: c0 for k in ks}); return ks

    def pull_trades(tks):
        for tk, new in zip(tks, pool.map(trades, tks)):
            for x in sorted(new or [], key=lambda x: x["created_time"]):
                if x["trade_id"] in seen: continue
                seen.add(x["trade_id"]); last[tk] = max(last.get(tk, 0), epoch(x["created_time"]))
                tr.add(dict(trade_id=x["trade_id"], ts=x["created_time"], ticker=tk, yes_price=x["yes_price_dollars"], count=x["count_fp"],
                            taker_book_side=x["taker_book_side"], block=int(x["is_block_trade"])))
        tr.flush()

    while not stopping() and time.time() < end:
        c0 = time.time(); act = [g for g in games if g["id"] not in res]
        if not act: log("all games settled"); break
        kf = pool.submit(get, K + "/markets/orderbooks", [("tickers", x) for g in act for x in g["tickers"].values()])
        # The gateway's CDN reuses answers for up to 30s, which would invent fake gaps; a changing query value asks for the current book.
        pf = {g["id"]: pool.submit(get, f"{P}/markets/{g['slug']}/book", {"t": int(c0 * 1000)}) for g in act}
        kd, _, kt = kf.result(); kb = {}
        for o in (kd or {}).get("orderbooks", []):
            kb[o["ticker"]] = (lv(o["orderbook_fp"].get("yes_dollars")), lv(o["orderbook_fp"].get("no_dollars")))
        for g in act:
            pd, age, pt = pf[g["id"]].result(); md = (pd or {}).get("marketData") or {}; state = md.get("state", "NO_DATA")
            bids = lv([(x["px"]["value"], x["qty"]) for x in md.get("bids") or []]); asks = lv([(x["px"]["value"], x["qty"]) for x in md.get("offers") or []])
            now = iso(c0); ph = "pre" if c0 < g["start"] else "live"; gap = round(abs(kt - pt) * 1000)
            row = dict(ts=now, game=g["id"], phase=ph, gap_ms=gap, poly_cache_age=age, poly_state=state); opt = {}
            d = dict(ts=now, game=g["id"], k={}, p={"bids": sorted(bids.items())[::-1][:5], "asks": sorted(asks.items())[:5]})
            for s, t, o in (("A", *g["teams"]), ("B", *g["teams"][::-1])):
                yb, nb = kb.get(g["tickers"][t], ({}, {})); oyb = kb.get(g["tickers"][o], ({}, {}))[0]
                ka, kas = best(comp(nb), False); kbid, kbs = best(yb, True); kn, kns = best(comp(oyb), False)
                pa, pas = best(asks if g["poly_long"] == t else comp(bids), False); pb, pbs = best(bids if g["poly_long"] == t else comp(asks), True)
                row.update({f"{s}_team": t, f"{s}_k_ask": ka, f"{s}_k_asksz": kas, f"{s}_k_bid": kbid, f"{s}_k_bidsz": kbs, f"{s}_kno_ask": kn, f"{s}_kno_asksz": kns,
                            f"{s}_p_ask": pa, f"{s}_p_asksz": pas, f"{s}_p_bid": pb, f"{s}_p_bidsz": pbs})
                d["k"][t] = {str(p): z for p, z in yb.items() if .40 <= p <= .56}
                ks = [x for x in ((ka, -kas, "yes", kas), (kn, -kns, "no-on-other", kns)) if x[0]]
                opt[s] = {"K": min(ks) if ks else None, "P": (pa, 0, "poly", pas) if pa and state == "MARKET_STATE_OPEN" else None}
            q.add(row); dep.write(json.dumps(d) + "\n"); n += 1
            for va in "KP":
                for vb in "KP":
                    A, B = opt["A"][va], opt["B"][vb]
                    if not A or not B or (va != vb and A[0] + B[0] >= 1): continue
                    gross = A[0] + B[0]; pr = {}
                    for th in THETAS:
                        f = sum((K_TAKER if v == "K" else th) * x[0] * (1 - x[0]) for v, x in ((va, A), (vb, B))); pr[f"profit_{th}"] = round(1 - gross - f, 5)
                    if max(pr.values()) <= 0: continue
                    lk.add(dict(ts=now, game=g["id"], phase=ph, gap_ms=gap, poly_cache_age=age, combo=f"{va}+{vb}", teamA=g["teams"][0], pxA=A[0], viaA=A[2],
                                teamB=g["teams"][1], pxB=B[0], viaB=B[2], size=min(A[3], B[3]), gross=round(gross, 4), **pr)); nl += 1
                    if pr["profit_0.11"] > 0: log(f"UNDER $1: {g['id'][10:]} {va}+{vb} {g['teams'][0]} {A[0]} + {g['teams'][1]} {B[0]} profit/pair ${pr['profit_0.11']:.4f} size {min(A[3], B[3]):.0f}")
        q.flush(); lk.flush(); dep.flush()
        pull_trades(due(tickers(act), did_tr, 9, 8))
        by_id = {g["id"]: g for g in act if g["milestone"] and c0 > g["start"] - 900}
        for g in map(by_id.get, due(by_id, did_sc, 15, 4)):
            s = get(f"{K}/live_data/milestone/{g['milestone']}")[0] or get(f"{K}/live_data/basketball_game/milestone/{g['milestone']}")[0]
            if s: sco.write(json.dumps(dict(ts=iso(), game=g["id"], d=s.get("live_data", s))) + "\n"); sco.flush()
        if c0 - t_st > 60:
            t_st = c0; ms = (get(K + "/markets", {"tickers": ",".join(x for g in act for x in g["tickers"].values())})[0] or {}).get("markets", [])
            by = {m["ticker"]: m for m in ms}
            for g in act:
                w = [t for t in g["teams"] if by.get(g["tickers"][t], {}).get("result") == "yes"]
                if w:
                    pull_trades(tickers([g])); st = get(f"{P}/markets/{g['slug']}/settlement")[0]
                    res[g["id"]] = dict(winner=w[0], at=iso(), poly_settlement=st, poly_long=g["poly_long"])
                    json.dump(res, open(fp("results.json"), "w"), indent=1); log("SETTLED", g["id"], "winner", w[0], "| Poly settlement", st)
        if c0 - t_hb > 300: t_hb = c0; log(f"alive: {len(act)} games, {n} snapshots, {nl} under-$1 rows (any fee tier), {len(seen)} trades")
        while not stopping() and time.time() < c0 + a.interval: time.sleep(0.1)
    if act := [g for g in games if g["id"] not in res]: pull_trades(tickers(act))
    for x in (q, lk, tr): x.flush()
    log("stopped;", n, "snapshots,", nl, "under-$1 rows,", len(seen), "trades"); pool.shutdown(wait=False, cancel_futures=True)

if __name__ == "__main__":
    try: main()
    finally:
        try: mine = open(PIDFILE).read() == str(os.getpid())
        except OSError: mine = False
        if mine: remove(STOPFILE); remove(PIDFILE)
