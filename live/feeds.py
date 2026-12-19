#!/usr/bin/env python3
"""LIVE-FEED recorder (WATCH-ONLY): streams order books from Kalshi and Polymarket US WebSockets
for the games scanner.py found tonight, and logs every moment buying both teams across the two
sites costs less than $1 after fees, timed to the millisecond.

No order code here. Both sites only allow their live feeds with an API key (auth per docs.polymarket.us agent skill and kalshi.com/AGENTS.md), so this needs keys:
put them in trader-bot-data/keys/keys.env (never committed; see keys.env.example). Treat the keys like
passwords: they belong to your accounts and could be used to trade if someone else got them.

Runs next to scanner.py (start_windows.bat / start.sh start both). Writes to logs/<date>/:
  feed_locks.csv    every book update where a cross-site pair costs < $1 after fees (any fee tier)
  feed_kalshi.jsonl / feed_poly.jsonl   raw messages (for checking and re-analysis)
  feed_status.json  connection state and message counts
"""
import argparse, asyncio, base64, csv, datetime as dt, glob, json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); from common import LIVE_LOGS, KEYS_DIR
LOGS = LIVE_LOGS; os.makedirs(LOGS, exist_ok=True); STOPFILE = os.path.join(LOGS, "stop.request"); PIDFILE = os.path.join(LOGS, "feeds.pid")
KWS = "wss://api.elections.kalshi.com/trade-api/ws/v2"; KPATH = "/trade-api/ws/v2"
K_TAKER = 0.07; THETAS = (0.0695, 0.095, 0.11, 0.117)

def log(*a): print(dt.datetime.now().strftime("%H:%M:%S"), *a, flush=True)
def now_iso(): return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")

def load_keys():
    k = dict(os.environ); f = os.path.join(KEYS_DIR, "keys.env")
    if os.path.exists(f):
        for line in open(f, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                a, b = line.split("=", 1); k.setdefault(a.strip(), b.strip().strip('"'))
    return k

def num(x):
    if x is None or x == "": return None
    if isinstance(x, dict): x = x.get("value", x.get("px"))
    try: f = float(x)
    except (TypeError, ValueError): return None
    return f

def cents(p):  # Kalshi: cents ints in old fields, dollar strings in *_dollars fields
    return p / 100 if p is not None and p > 1.0001 else p

class State:
    def __init__(s, games, D):
        s.g = {g["id"]: g for g in games}; s.D = D
        s.kb = {}            # ticker -> {"yes": {px: qty}, "no": {px: qty}}  (bids)
        s.pb = {}            # slug -> {"bids": {px: qty}, "asks": {px: qty}}  (long side)
        s.t_k, s.t_p = {}, {}
        s.tick = {t: (g["id"], team) for g in games for team, t in g["tickers"].items()}
        s.slug = {g["slug"]: g["id"] for g in games}
        new = not os.path.exists(os.path.join(D, "feed_locks.csv"))
        s.lf = open(os.path.join(D, "feed_locks.csv"), "a", newline="")
        s.w = csv.writer(s.lf)
        if new: s.w.writerow(["ts", "game", "combo", "teamA", "pxA", "szA", "teamB", "pxB", "szB", "k_age_ms", "p_age_ms", "gross"] + [f"profit_{t}" for t in THETAS])
        s.raw = {"K": open(os.path.join(D, "feed_kalshi.jsonl"), "a"), "P": open(os.path.join(D, "feed_poly.jsonl"), "a")}
        import scanner as sc                      # same CSV layout as before, so report.py keeps working
        s.q = sc.Table(os.path.join(D, "quotes.csv"), sc.Q); s.lk = sc.Table(os.path.join(D, "locks.csv"), sc.L)
        s.dep = open(os.path.join(D, "depth.jsonl"), "a"); s.last_q = {}
        s.count = {"K": 0, "P": 0}; s.status = {"K": "not started", "P": "not started"}; s.n_locks = 0

    def best_ask(s, game, team, venue):
        g = s.g[game]
        if venue == "K":
            other = next(t for t in g["teams"] if t != team)
            b = s.kb.get(g["tickers"][team], {}); o = s.kb.get(g["tickers"][other], {})
            c = []
            if b.get("no"): p = max(b["no"]); c.append((round(1 - p, 4), b["no"][p]))           # buy Yes = take best No bid
            if o.get("yes"): p = max(o["yes"]); c.append((round(1 - p, 4), o["yes"][p]))        # buy No on the other team
            return min(c) if c else None
        bk = s.pb.get(g["slug"])
        if not bk: return None
        if g["poly_long"] == team:
            return (min(bk["asks"]), bk["asks"][min(bk["asks"])]) if bk["asks"] else None
        return (round(1 - max(bk["bids"]), 4), bk["bids"][max(bk["bids"])]) if bk["bids"] else None

    def snapshot(s, game, t):
        """quotes.csv + depth.jsonl rows (at most 4 per second per game)."""
        if t - s.last_q.get(game, 0) < 0.25: return
        s.last_q[game] = t; g = s.g[game]; ts = dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="milliseconds")
        pb = s.pb.get(g["slug"])
        row = dict(ts=ts, game=game, phase="pre" if t < g.get("start", 0) else "live", gap_ms=0, poly_cache_age=0,
                   poly_state="MARKET_STATE_OPEN" if pb else "NO_DATA")
        for side, team in zip("AB", g["teams"]):
            other = next(x for x in g["teams"] if x != team)
            b = s.kb.get(g["tickers"][team], {}); o = s.kb.get(g["tickers"][other], {})
            ka = (round(1 - max(b["no"]), 4), b["no"][max(b["no"])]) if b.get("no") else (None, 0)
            kb_ = (max(b["yes"]), b["yes"][max(b["yes"])]) if b.get("yes") else (None, 0)
            kn = (round(1 - max(o["yes"]), 4), o["yes"][max(o["yes"])]) if o.get("yes") else (None, 0)
            pa = s.best_ask(game, team, "P") or (None, 0)
            if pb and g["poly_long"] == team: pbid = (max(pb["bids"]), pb["bids"][max(pb["bids"])]) if pb["bids"] else (None, 0)
            elif pb: pbid = (round(1 - min(pb["asks"]), 4), pb["asks"][min(pb["asks"])]) if pb["asks"] else (None, 0)
            else: pbid = (None, 0)
            row.update({f"{side}_team": team, f"{side}_k_ask": ka[0], f"{side}_k_asksz": ka[1], f"{side}_k_bid": kb_[0], f"{side}_k_bidsz": kb_[1],
                        f"{side}_kno_ask": kn[0], f"{side}_kno_asksz": kn[1], f"{side}_p_ask": pa[0], f"{side}_p_asksz": pa[1], f"{side}_p_bid": pbid[0], f"{side}_p_bidsz": pbid[1]})
        s.q.add(row); s.q.flush()
        k = {team: {str(p): z for p, z in s.kb.get(g["tickers"][team], {}).get("yes", {}).items() if .40 <= p <= .56} for team in g["teams"]}
        s.dep.write(json.dumps(dict(ts=ts, game=game, k=k)) + "\n"); s.dep.flush()

    def evaluate(s, game):
        g = s.g[game]; a, b = g["teams"]; t = time.time(); s.snapshot(game, t)
        for va, vb in (("K", "P"), ("P", "K")):
            A, B = s.best_ask(game, a, va), s.best_ask(game, b, vb)
            if not A or not B or A[0] + B[0] >= 1: continue
            gross = A[0] + B[0]; pr = []
            for th in THETAS:
                fee = sum((K_TAKER if v == "K" else th) * x[0] * (1 - x[0]) for v, x in ((va, A), (vb, B)))
                pr.append(round(1 - gross - fee, 5))
            if max(pr) <= 0: continue
            ka = round((t - s.t_k.get(game, t)) * 1000); pa = round((t - s.t_p.get(game, t)) * 1000)
            s.w.writerow([now_iso(), game, f"{va}+{vb}", a, A[0], A[1], b, B[0], B[1], ka, pa, round(gross, 4)] + pr); s.lf.flush(); s.n_locks += 1
            s.lk.add(dict(ts=now_iso(), game=game, phase="pre" if t < g.get("start", 0) else "live", gap_ms=0, poly_cache_age=0, combo=f"{va}+{vb}",
                          teamA=a, pxA=A[0], viaA="feed", teamB=b, pxB=B[0], viaB="feed", size=min(A[1], B[1]), gross=round(gross, 4),
                          **{f"profit_{th}": x for th, x in zip(THETAS, pr)})); s.lk.flush()
            if pr[2] > 0: log(f"UNDER $1 (feed): {game[10:]} {va}+{vb} {a} {A[0]} + {b} {B[0]} profit/pair ${pr[2]:.4f} size {min(A[1], B[1]):.0f}")

    def raw_write(s, v, m):
        s.count[v] += 1; s.raw[v].write(json.dumps({"rx": now_iso(), "m": m}) + "\n")
        if s.count[v] % 200 == 0: s.raw[v].flush()

    def save_status(s):
        json.dump({"at": now_iso(), "status": s.status, "messages": s.count, "under_1_rows": s.n_locks},
                  open(os.path.join(s.D, "feed_status.json"), "w"), indent=1)

# ------------------------------------------------------------------ Kalshi
def kalshi_headers(key_id, key_path):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, ed25519
    key = serialization.load_pem_private_key(open(key_path, "rb").read(), password=None)
    ts = str(int(time.time() * 1000)); msg = (ts + "GET" + KPATH).encode()
    if isinstance(key, ed25519.Ed25519PrivateKey): sig = key.sign(msg)
    else: sig = key.sign(msg, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH), hashes.SHA256())
    return {"KALSHI-ACCESS-KEY": key_id, "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode(), "KALSHI-ACCESS-TIMESTAMP": ts}

async def ws_connect(url, headers):
    import websockets
    try: return await websockets.connect(url, additional_headers=headers, ping_interval=20, max_size=None)
    except TypeError: return await websockets.connect(url, extra_headers=headers, ping_interval=20, max_size=None)

def levels(rows, dollars):
    out = {}
    for r in rows or []:
        p, q = num(r[0]), num(r[1])
        if p is None or q is None: continue
        p = p if dollars else cents(p)
        if q > 0: out[round(p, 4)] = q
    return out

async def kalshi(S, keys, stop):
    kid, kpath = keys.get("KALSHI_KEY_ID"), keys.get("KALSHI_PRIVATE_KEY_PATH")
    if not (kid and kpath):
        S.status["K"] = "off: no KALSHI_KEY_ID / KALSHI_PRIVATE_KEY_PATH in keys.env"; log(S.status["K"]); return
    if not os.path.isabs(kpath): kpath = os.path.join(KEYS_DIR, kpath)
    backoff = 1
    while not stop():
        try:
            ws = await ws_connect(KWS, kalshi_headers(kid, kpath))
            await ws.send(json.dumps({"id": 1, "cmd": "subscribe", "params": {"channels": ["orderbook_delta"], "market_tickers": list(S.tick)}}))
            S.status["K"] = "connected"; log("Kalshi feed connected,", len(S.tick), "markets"); backoff = 1; seq = {}
            while not stop():
                try: raw = await asyncio.wait_for(ws.recv(), 1)
                except asyncio.TimeoutError: continue
                m = json.loads(raw); S.raw_write("K", m); typ = m.get("type"); d = m.get("msg") or {}
                if typ == "error": log("Kalshi feed error:", d); continue
                if typ not in ("orderbook_snapshot", "orderbook_delta"): continue
                sid, sq = m.get("sid"), m.get("seq")
                if sq is not None and sid in seq and sq != seq[sid] + 1:
                    log("Kalshi feed sequence gap, reconnecting"); break
                seq[sid] = sq
                tk = d.get("market_ticker")
                if tk not in S.tick: continue
                if typ == "orderbook_snapshot":
                    S.kb[tk] = {"yes": levels(d.get("yes_dollars_fp") or d.get("yes_dollars"), True) or levels(d.get("yes"), False),
                                "no": levels(d.get("no_dollars_fp") or d.get("no_dollars"), True) or levels(d.get("no"), False)}
                else:
                    p = num(d.get("price_dollars")); p = p if p is not None else cents(num(d.get("price")))
                    dq = num(d.get("delta_fp")); dq = dq if dq is not None else num(d.get("delta"))
                    side = d.get("side")
                    if p is None or dq is None or side not in ("yes", "no"): continue
                    book = S.kb.setdefault(tk, {"yes": {}, "no": {}})[side]; p = round(p, 4)
                    book[p] = round(book.get(p, 0) + dq, 2)    # sizes have 2 decimals; without rounding, float dust leaves ghost levels
                    if book[p] <= 1e-9: book.pop(p)
                game = S.tick[tk][0]; S.t_k[game] = time.time(); S.evaluate(game)
            await ws.close()
        except Exception as e:
            S.status["K"] = f"reconnecting after {type(e).__name__}: {str(e)[:120]}"; log("Kalshi feed:", S.status["K"])
        await asyncio.sleep(backoff); backoff = min(60, backoff * 2)

# ------------------------------------------------------------------ Polymarket US
def find(obj, keys):
    """First nested dict that has any of keys."""
    if isinstance(obj, dict):
        if any(k in obj for k in keys): return obj
        for v in obj.values():
            r = find(v, keys)
            if r is not None: return r
    elif isinstance(obj, list):
        for v in obj:
            r = find(v, keys)
            if r is not None: return r
    return None

def find_val(obj, keys):
    if isinstance(obj, dict):
        for k in keys:
            if isinstance(obj.get(k), str): return obj[k]
        for v in obj.values():
            r = find_val(v, keys)
            if r: return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_val(v, keys)
            if r: return r
    return None

def plevels(rows):
    out = {}
    for r in rows or []:
        if isinstance(r, dict): p, q = num(r.get("px", r.get("price"))), num(r.get("qty", r.get("size", r.get("quantity"))))
        else: p, q = num(r[0]), num(r[1])
        if p is not None and q and q > 0: out[round(p, 4)] = q
    return out

PWS = "wss://api.polymarket.us/v1/ws/markets"; PPATH = "/v1/ws/markets"

def poly_headers(key_id, secret):
    """Polymarket US auth (docs.polymarket.us agent skill): Ed25519 over timestamp + 'GET' + path."""
    from cryptography.hazmat.primitives.asymmetric import ed25519
    raw = base64.b64decode(secret); seed = raw[:32]
    key = ed25519.Ed25519PrivateKey.from_private_bytes(seed)
    ts = str(int(time.time() * 1000))
    sig = key.sign((ts + "GET" + PPATH).encode())
    return {"X-PM-Access-Key": key_id, "X-PM-Timestamp": ts, "X-PM-Signature": base64.b64encode(sig).decode()}

async def poly(S, keys, stop):
    kid, sec = keys.get("POLYMARKET_KEY_ID"), keys.get("POLYMARKET_SECRET_KEY")
    if not (kid and sec):
        S.status["P"] = "off: no POLYMARKET_KEY_ID / POLYMARKET_SECRET_KEY in keys.env"; log(S.status["P"]); return
    backoff = 1; bad = 0
    while not stop():
        try:
            ws = await ws_connect(PWS, poly_headers(kid, sec))
            slugs = list(S.slug)
            for i in range(0, len(slugs), 100):     # max 100 markets per subscription
                await ws.send(json.dumps({"subscribe": {"requestId": f"md-{i}", "subscriptionType": "SUBSCRIPTION_TYPE_MARKET_DATA", "marketSlugs": slugs[i:i + 100]}}))
            S.status["P"] = "connected"; log("Polymarket US feed connected,", len(slugs), "markets"); backoff = 1
            while not stop():
                try: raw = await asyncio.wait_for(ws.recv(), 1)
                except asyncio.TimeoutError: continue
                m = json.loads(raw); S.raw_write("P", m)
                if find(m, ("error",)) is not None and find(m, ("bids", "offers")) is None:
                    log("Polymarket US feed message:", json.dumps(m)[:200]); continue
                b = find(m, ("bids", "offers"))
                if b is None: continue                  # heartbeats, acks
                slug = find_val(m, ("marketSlug", "slug", "symbol"))
                if slug not in S.slug:
                    bad += 1
                    if bad % 50 == 1: log("Polymarket US: book without a known market slug:", json.dumps(m)[:200])
                    continue
                S.pb[slug] = {"bids": plevels(b.get("bids")), "asks": plevels(b.get("offers"))}
                game = S.slug[slug]; S.t_p[game] = time.time(); S.evaluate(game)
            await ws.close()
        except Exception as e:
            S.status["P"] = f"reconnecting after {type(e).__name__}: {str(e)[:120]}"; log("Polymarket US feed:", S.status["P"])
        await asyncio.sleep(backoff); backoff = min(60, backoff * 2)

# ------------------------------------------------------------------ main
async def amain(a):
    keys = load_keys()
    D = None; t0 = time.time()
    while D is None and time.time() - t0 < 600:       # wait for scanner.py to find tonight's games
        c = [os.path.dirname(p) for p in glob.glob(os.path.join(LOGS, a.date or "20*", "games.json"))]
        D = max(c) if c else None
        if D is None: await asyncio.sleep(5)
    if D is None: sys.exit("no games.json yet: start scanner.py first")
    games = json.load(open(os.path.join(D, "games.json")))
    S = State(games, D); end = time.time() + a.hours * 3600
    def settled():
        f = os.path.join(D, "results.json")
        return os.path.exists(f) and len(json.load(open(f))) >= len(games)
    SCANPID = os.path.join(LOGS, "scanner.pid"); gone = [None]
    def scanner_gone():                       # the scanner stopping (stop_windows.bat / stop.sh / it finished) stops the feeds too
        if os.path.exists(SCANPID): gone[0] = None; return False
        gone[0] = gone[0] or time.time(); return time.time() - gone[0] > 10
    def stop(): return os.path.exists(STOPFILE) or time.time() > end or settled_flag[0] or gone_flag[0]
    settled_flag = [False]; gone_flag = [False]
    log("watching", len(games), "games from", D)
    tasks = [asyncio.create_task(kalshi(S, keys, stop)), asyncio.create_task(poly(S, keys, stop))]
    while not stop():
        await asyncio.sleep(2); S.save_status()
        try: settled_flag[0] = settled()
        except ValueError: pass
        gone_flag[0] = scanner_gone()
    for t in tasks:
        try: await asyncio.wait_for(t, 15)
        except Exception: t.cancel()
    for f in S.raw.values(): f.flush()
    S.save_status(); log("feeds stopped;", S.count, "messages,", S.n_locks, "under-$1 rows")

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--date"); ap.add_argument("--hours", type=float, default=8); ap.add_argument("--log")
    a = ap.parse_args(); os.makedirs(LOGS, exist_ok=True)
    if a.log: sys.stdout = sys.stderr = open(a.log, "a", buffering=1, encoding="utf-8")
    try:
        import websockets, cryptography  # noqa: F401
    except ImportError:
        sys.exit("missing packages: run  pip install -r requirements.txt")
    with open(PIDFILE, "w") as f: f.write(str(os.getpid()))
    try: asyncio.run(amain(a))
    finally:
        try:
            if open(PIDFILE).read() == str(os.getpid()): os.remove(PIDFILE)
        except OSError: pass

if __name__ == "__main__":
    main()
