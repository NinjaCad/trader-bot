"""Round 2 engine: halftime filter, intra-minute limit fills, adverse-selection measurements. Imports hedge.py (unchanged)."""
import json, os, random, statistics as st
import hedge as h

LIM = 1 / 2.1
MAKER_API = 0.0175      # Kalshi maker rate IF the API's "quadratic_with_maker_fees" flag applies (0.25 x taker rate)

def num(c, key, f):
    v = (c.get(key) or {}).get(f + "_dollars")
    return float(v) if v not in (None, "") else None

def kalshi_book(tickers):
    """Per minute: askA, askB, bidA, bidB, then the LOWEST ask and LOWEST trade for A and B inside that minute.
    (None when nothing printed that minute.) Owning B = 'No on A', so A's highest bid/trade maps to B."""
    raw = []
    for t in tickers:
        d = {}
        for c in json.load(open(os.path.join(h.KC, t + ".json"))):
            b, a = h.ohlc_close(c, "yes_bid"), h.ohlc_close(c, "yes_ask")
            if b is None or a is None or a <= 0: continue
            d[int(c["end_period_ts"])] = (b, a, num(c, "yes_ask", "low"), num(c, "yes_bid", "high"), num(c, "price", "low"), num(c, "price", "high"), float(c.get("volume_fp") or 0))
        raw.append(d)
    out, la, lb, vol = {}, None, None, {}
    for t in sorted(set(raw[0]) | set(raw[1])):
        na, nb = raw[0].get(t), raw[1].get(t)
        la, lb = na or la, nb or lb
        vol[t] = (na[6] if na else 0) + (nb[6] if nb else 0)
        if not la or not lb: continue
        bA, aA, bB, aB = la[0], la[1], lb[0], lb[1]
        def low(own, opp, i, j):
            xs = [own[i]] if own and own[i] else []
            if opp and opp[j] and opp[j] < 1: xs.append(1 - opp[j])
            xs = [x for x in xs if x > 0]
            return min(xs) if xs else None
        out[t] = (min(aA, 1 - bB if bB > 0 else 1), min(aB, 1 - bA if bA > 0 else 1),
                  max(bA, 1 - aB if aB < 1 else 0), max(bB, 1 - aA if aA < 1 else 0),
                  low(na, nb, 2, 3), low(nb, na, 2, 3), low(na, nb, 4, 5), low(nb, na, 4, 5))
    return out, vol

def build(tickers, poly=None, flip=False):
    gk, vol = kalshi_book(tickers)
    if not gk: return None
    gp = h.grid_poly(poly, flip) if poly else {}
    ts = sorted(set(gk) | set(gp)); rk = []; last = None
    for t in ts:
        if t in gk: last = gk[t]; rk.append(last)
        else: rk.append(last[:4] + (None,) * 4 if last else None)
    end = h.game_end(rk, ts); n = sum(t <= end for t in ts)
    books = {"K": rk[:n]}
    if poly: books["P"] = h.ffill(gp, ts, 60)[:n]
    return ts[:n], books, vol

# fill rules: "taker" = pay the ask seen at the end of the minute; "close" = round-1 limit rule;
# "quote" = limit fills if the ask reached our bid at ANY moment in the minute (certain fill);
# "touch" = limit fills if anything TRADED at our price in the minute (assumes we are first in line = best case)
def fill(v, r, side, prev, limit, rule, mfee):
    ask = r[side]
    if rule == "taker": return (ask, h.fee(v, ask, False), False) if ask <= limit + 1e-9 else None
    lim = h.limit_px(v, limit)
    if prev is None or prev <= lim + 1e-9:                     # not resting: crosses the spread, or waits
        return (ask, h.fee(v, ask, False), False) if ask <= lim + 1e-9 else None
    xs = [ask]
    if v == "K" and len(r) > 4:
        if rule in ("quote", "touch") and r[4 + side]: xs.append(r[4 + side])
        if rule == "touch" and r[6 + side]: xs.append(r[6 + side])
    return (lim, (mfee if v == "K" else 0) * lim * (1 - lim), True) if min(xs) <= lim + 1e-9 else None

def mid(r, s): return (r[s] + r[2 + s]) / 2

def sim(g, rule="taker", begin=None, floor=0, mfee=0.0, T=LIM):
    ts, books, winner = g["ts"], g["books"], g["winner"]
    leg1, prev, cross = None, {}, len(books) == 2
    def later(v, i, s, mins=5):
        r = None
        for j in range(i, len(ts)):
            if ts[j] > ts[i] + mins * 60: break
            r = books["K"][j] or r
        return mid(r, s) if r else None
    for i, t in enumerate(ts):
        if begin and t < begin: continue
        last = dict(prev)
        for v in books:
            if books[v][i]: prev[v, 0], prev[v, 1] = books[v][i][0], books[v][i][1]
        if leg1 is None:
            for v in books:
                r = books[v][i]
                if not r: continue
                for s in (0, 1):
                    if r[s] < floor: continue
                    f = fill(v, r, s, last.get((v, s)), T, rule, mfee)
                    if f:
                        leg1 = {"t": t, "i": i, "side": s, "v": v, "px": f[0], "fee": f[1], "rest": f[2], "ask": r[s], "mid": mid(r, s), "mid5": later(v, i, s)}; break
                if leg1: break
            continue
        o = 1 - leg1["side"]
        for v in ([x for x in books if x != leg1["v"]] if cross else [leg1["v"]]):
            r = books[v][i]
            if not r: continue
            f = fill(v, r, o, last.get((v, o)), T, rule, mfee)
            if f:
                cap = leg1["px"] + leg1["fee"] + f[0] + f[1]
                leg2 = {"t": t, "v": v, "px": f[0], "fee": f[1], "rest": f[2], "ask": r[o], "mid": mid(r, o), "mid5": later(v, i, o)}
                return {"filled": True, "pnl": 1 - cap, "cap": cap, "wait": (t - leg1["t"]) / 60, "l1": leg1, "l2": leg2}
    if not leg1: return None
    cap = leg1["px"] + leg1["fee"]; won = winner == leg1["side"]
    return {"filled": False, "pnl": won - cap, "cap": cap, "won": won, "l1": leg1, "l2": None}

def drag(x):   # fees + half-spread actually paid: what a fair, efficient market would cost you
    return sum(l["fee"] + (l["px"] - l["mid"] if not l["rest"] else 0) for l in (x["l1"], x["l2"]) if l)

def stats(tr):
    if not tr: return None
    fl = [x for x in tr if x["filled"]]; un = [x for x in tr if not x["filled"]]
    pairs = [(x["pnl"], x["cap"]) for x in tr]; rng = random.Random(1); bs = []
    for _ in range(4000):
        s = rng.choices(pairs, k=len(pairs)); bs.append(sum(a for a, _ in s) / sum(b for _, b in s))
    bs.sort()
    return {"n": len(tr), "fill": len(fl) / len(tr), "wait": st.median(x["wait"] for x in fl) if fl else float("nan"),
            "lock": st.mean(x["pnl"] for x in fl) if fl else float("nan"), "miss": st.mean(x["pnl"] for x in un) if un else float("nan"),
            "nmiss": len(un), "avg": st.mean(x["pnl"] for x in tr), "ret": sum(a for a, _ in pairs) / sum(b for _, b in pairs),
            "lo": bs[100], "hi": bs[3899], "drag": st.mean(map(drag, tr))}

HEAD = f"{'':58s}{'games':>6s}{'trades':>7s}{'leg2%':>7s}{'wait':>6s}{'lock c':>8s}{'miss c':>8s}{'c/trade':>8s}{'ret %':>8s}   95% CI"
def row(name, games, tr):
    s = stats(tr)
    if not s: return f"{name:58s}{games:6d}      0"
    return (f"{name:58s}{games:6d}{s['n']:7d}{100*s['fill']:6.0f}%{s['wait']:6.0f}{100*s['lock']:+8.1f}{100*s['miss']:+8.1f}{100*s['avg']:+8.2f}{100*s['ret']:+8.2f}   [{100*s['lo']:+.1f}, {100*s['hi']:+.1f}]")

def price_at(g, t):
    """Kalshi mid of team A at time t (last quote), or None if the game is already over / not quoted."""
    if not g["ts"] or g["ts"][-1] <= t: return None
    r = None
    for x, q in zip(g["ts"], g["books"]["K"]):
        if x > t: break
        r = q or r
    return mid(r, 0) if r else None

def load_us():
    """Same liquid games as round 1: {'cross': [...], 'kalshi': [...]}"""
    kg = [k for k in h.kalshi_games() if k["prevol"] >= h.PRE_VOL]
    pm = {k["id"]: (p, m) for k, p, m in h.match(kg, h.poly_games()) if m[k["winner"]] == p["winner"]}
    out = {"cross": [], "kalshi": []}
    for k in kg:
        tick = [f"{k['id']}-{c.upper()}" for c in k["codes"]]
        pm_ = pm.get(k["id"]); start = (pm_[0]["start"] if pm_ else None) or k["start"]
        for kind in ("kalshi", "cross"):
            if kind == "cross" and not pm_: continue
            b = build(tick, pm_[0], pm_[1][0] == 1) if kind == "cross" else build(tick)
            if b: out[kind].append({"id": k["id"], "lg": k["league"], "ts": b[0], "books": b[1], "winner": k["winner"], "start": start, "prevol": k["prevol"], "res": pm_[0]["res"] if pm_ else None})
    return out
