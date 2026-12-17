"""Can we trust past data? The same strategies on the same games, seen three ways (fake money, 100 contracts, Kalshi only, no orders):
  live   = order books recorded over WebSocket (every change, with sizes and queue), from hedge/live/logs/<night>
  second = public trades grouped per second (second_fetch.py), as used by second_test.py
  minute = Kalshi's official 1-minute candles (best bid/ask), as used by nba_history_test.py
Usage: python live_vs_past.py [NIGHT_FOLDER] [--one-market]   (--one-market ignores the second market's trades; default night 2026-12-16-corrected). Missing past data is downloaded and cached in hedge/data.
"Buy now" bets pay the asking price found 2 s after the signal (minute data: the next minute's opening ask). Resting bids fill:
live = queue ahead of us clears or price trades through; second = somebody trades below our price; minute = the ask goes below our price.
Fees: 0.07*p*(1-p) buying now, 0.0175*p*(1-p) for a resting bid that fills."""
import bisect, contextlib, gzip, io, json, os, runpy, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.dirname(HERE)]
from common import get_json
import second_fetch as SF
NIGHT = next((a for a in sys.argv[1:] if not a.startswith("-")), None) or "2026-12-16-corrected"
N, DELAY, WAIT = 100, 2, 60
BOTH = "--one-market" not in sys.argv
taker, maker = (lambda p: .07 * p * (1 - p)), (lambda p: .0175 * p * (1 - p))

class Live:
    """fl, ep, by and place() come from live/report.py, so the resting-bid rule is exactly the nightly report's strict rule."""
    def __init__(s, R, g):
        s.R, s.g = R, g; fl, ep = R["fl"], R["ep"]; s.q = {t: [] for t in R["games"][g]["teams"]}; s.ev = []
        for r in R["by"][g]:
            t = ep(r["ts"]); a = {r[x + "_team"]: fl(r[x + "_k_ask"]) for x in "AB"}; s.ev.append((t, a))
            for x in "AB":
                if a[r[x + "_team"]] and float(r[x + "_k_asksz"] or 0) >= N: s.q[r[x + "_team"]].append((t, a[r[x + "_team"]]))
    def asks(s, t0): return (e for e in s.ev if e[0] >= t0)
    def buy(s, team, t):
        q = s.q[team]; i = bisect.bisect_left(q, (t + DELAY, 0)); return q[i] if i < len(q) and q[i][0] <= t + DELAY + WAIT else None
    def rest(s, team, t, L):
        f = s.R["place"](s.g, team, t, L, True); return (f[0], f[1], f[2]) if f[0] else None

class Second:
    def __init__(s, g, teams):
        with gzip.open(os.path.join(SF.OUT, g + ".json.gz"), "rt") as fh: d = json.load(fh)
        y = d["ticker"].rsplit("-", 1)[1]; n = next(t for t in teams if t != y); s.q = {y: [], n: []}; s.low = {y: [], n: []}; s.ev = []; last = {}; s.start = d["start"]
        both = BOTH and "rows2" in d                                          # rows2 = the other team's own market, if it was downloaded
        for t, (al, ah, a, bl, bh, b, _), y, n in sorted([(r[0], r[1:], y, n) for r in d["rows"]] + ([(r[0], r[1:], n, y) for r in d["rows2"]] if both else []), key=lambda r: r[0]):
            for team, pay, worst, cheapest in ((y, a, ah, al), (n, None if b is None else 1 - b, None if b is None else 1 - bl, None if b is None else 1 - bh)):      # Yes buyers pay the ask; No buyers hit the bid and pay 1 - price
                if pay is None: continue
                last[team] = round(pay, 4); s.q[team].append((t, round(worst, 4))); s.low[team].append((t, round(cheapest, 4)))     # bought that cheap: the ask was there
                s.low[n if team == y else y].append((t, round(1 - worst, 4)))                                                   # the other side was sold at 1 - this
            s.ev.append((t, dict(last)))
        for v in s.low.values(): v.sort()
    def asks(s, t0): return (e for e in s.ev if e[0] >= t0)
    def buy(s, team, t): q = s.q[team]; i = bisect.bisect_left(q, (t + DELAY, 0)); return q[i] if i < len(q) and q[i][0] <= t + DELAY + WAIT else None
    def rest(s, team, t, L):
        now = next((e[1].get(team) for e in s.ev if e[0] >= t and e[1].get(team)), None)
        if now and now <= L + 1e-9: e = s.buy(team, t); return (e[0], min(e[1], L), True) if e else None
        return next(((u, L, False) for u, p in s.low[team] if u > t and p < L - 1e-9), None)

class Minute:
    def __init__(s, g, tickers, start, end):
        s.c = {}; d = os.path.join(HERE, "data", "candles_1m"); os.makedirs(d, exist_ok=True); f = os.path.join(d, g + ".json")
        if os.path.exists(f):
            with open(f) as fh: raw = json.load(fh)
        else:
            raw = {t: (get_json(f"{SF.K}/series/{g.split('-')[0]}/markets/{k}/candlesticks", dict(start_ts=int(start - 1800), end_ts=int(end) + 60, period_interval=1), retries=8) or {}).get("candlesticks") or [] for t, k in tickers.items()}
            with open(f, "w") as fh: json.dump(raw, fh)
        px = lambda c, k: p if (p := float(c["yes_ask"].get(k + "_dollars") or 0)) > 0 else None
        for t, cs in raw.items(): s.c[t] = {c["end_period_ts"]: (px(c, "open"), px(c, "low"), px(c, "close")) for c in cs}
        s.ends = sorted(set().union(*s.c.values()))
    def asks(s, t0): return ((e, {t: c[e][2] for t, c in s.c.items() if e in c}) for e in s.ends if e >= t0)
    def buy(s, team, t):
        e = next((e for e in s.ends if e > t and e in s.c[team]), None); return (e, s.c[team][e][0]) if e and s.c[team][e][0] else None
    def rest(s, team, t, L):
        e = s.buy(team, t)
        if e and e[1] <= L + 1e-9: return e[0], e[1], True
        return next(((e, L, False) for e in s.ends if e > t and e in s.c[team] and s.c[team][e][1] and s.c[team][e][1] < L - 1e-9), None)

def settle(legs, win):
    """legs: (time, team, price, bought now?). Per-contract cost and profit."""
    c = sum(p + (taker if k else maker)(p) for _, _, p, k in legs); return dict(legs=legs, cost=c, pnl=sum(t == win for _, t, _, _ in legs) - c)
def first_leg(S, t0, L):
    for t, a in S.asks(t0):
        c = [(p, x) for x, p in a.items() if p and p <= .5]
        if c: x = min(c)[1]; f = S.rest(x, t, L); return x, f
    return None, None
def hedge(L):
    def run(S, t0, teams):
        x, f = first_leg(S, t0, L)
        if not f: return None
        y = next(t for t in teams if t != x); s = S.rest(y, f[0], L); return [(f[0], x, f[1], f[2])] + ([(s[0], y, s[1], s[2])] if s else [])
    return run
def lock(S, t0, teams, keep=.01):
    x, f = first_leg(S, t0, .47)
    if not f: return None
    y = next(t for t in teams if t != x); one = (f[0], x, f[1], f[2]); spent = f[1] + (taker if f[2] else maker)(f[1]); good = lambda p: spent + p + taker(p) <= 1 - keep
    for t, a in S.asks(f[0] + .001):
        if a.get(y) and good(a[y]):
            e = S.buy(y, t)
            if e and good(e[1]): return [one, (e[0], y, e[1], True)]
    return [one]
def at_tip(T):
    def run(S, t0, teams):
        for t, a in S.asks(t0):
            if all(a.get(x) for x in teams):
                x = max(teams, key=a.get)
                if not T <= a[x] < 1: return None
                e = S.buy(x, t); return [(e[0], x, e[1], True)] if e and e[1] < 1 else None
    return run
def reaches(T):
    def run(S, t0, teams):
        for t, a in S.asks(t0):
            x = max(teams, key=lambda k: a.get(k) or 0)
            if T <= (a.get(x) or 0) < 1: e = S.buy(x, t); return [(e[0], x, e[1], True)] if e and e[1] < 1 else None
    return run
RULES = [("Two-sided hedge 47c", hedge(.47)), ("Two-sided hedge 48c", hedge(.48)), ("Big favorite 85c+ at tip-off", at_tip(.85)),
         ("Favorite first reaches 80c, hold", reaches(.80)), ("Favorite first reaches 90c, hold", reaches(.90)), ("Favorite first reaches 95c, hold", reaches(.95)), ("Lock in 1c", lock)]

if __name__ == "__main__":
    sys.argv = ["report.py", os.path.join(HERE, "live", "logs", NIGHT)]; buf = io.StringIO()
    with contextlib.redirect_stdout(buf): R = runpy.run_path(os.path.join(HERE, "live", "report.py"))
    G = {}; ev = {}
    for g in R["res"]:
        x = R["games"][g]; ms = (get_json(SF.K + "/markets", {"event_ticker": g}) or {}).get("markets") or []
        r = SF.game(g, ms, both=BOTH)
        if r != "cached": print("downloaded trades", g, r, flush=True)
        end = max(SF.iso(m["close_time"]) for m in ms); tip = R["tip"].get(g, x["start"])
        G[g] = dict(teams=x["teams"], win=R["res"][g]["winner"], tip=tip, sched=x["start"], src=dict(live=Live(R, g), second=Second(g, x["teams"]), minute=Minute(g, x["tickers"], x["start"], end)))
    print(f"{len(G)} games on {NIGHT}. Real tip-off came {min(v['tip'] - v['sched'] for v in G.values()) / 60:.0f}-{max(v['tip'] - v['sched'] for v in G.values()) / 60:.0f} minutes after the scheduled time.")
    def table(when, names):
        A = {(n, s): {g: settle(l, v["win"]) for g, v in G.items() if (l := f(v["src"][s], v[when], v["teams"]))} for n, f in RULES for s in names}
        for n, _ in RULES:
            L = A.get((n, "live"), {}); print("\n" + n)
            for s in names:
                B = A[n, s]; c = sum(x["cost"] for x in B.values()); p = sum(x["pnl"] for x in B.values()); both = [g for g in B if g in L]
                print(f"  {s:7s}{len(B):3d} bets, {sum(len(x['legs']) == 2 for x in B.values()):2d} with both sides, won {sum(x['pnl'] > 0 for x in B.values()):2d}, spent ${c * N:8.2f}, profit {p * N:+8.2f}, return {100 * p / c if c else 0:+6.1f}%"
                      + ("" if s == "live" else f" | same win/loss as live in {sum((B[g]['pnl'] > 0) == (L[g]['pnl'] > 0) for g in both)} of {len(both)} games bet in both; only live bet {len(L.keys() - B.keys())}, only {s} bet {len(B.keys() - L.keys())}"))
        return A
    print("\n===== Starting at the REAL tip-off in all three ====="); A = table("tip", ("live", "second", "minute"))
    print("\n----- game by game where a past source gave a different result from live (or a price 3c+ away) -----")
    show = lambda g, x: "no bet" if not x else " + ".join(f"{t} {p * 100:.0f}c at {(u - G[g]['tip']) / 60:.0f}min" for u, t, p, _ in x["legs"]) + f" = {x['pnl'] * N:+.0f}"
    for n, _ in RULES:
        for g in G:
            l = A[n, "live"].get(g)
            for s in ("second", "minute"):
                x = A[n, s].get(g)
                if bool(l) != bool(x) or l and ((l["pnl"] > 0) != (x["pnl"] > 0) or l["legs"][0][1] != x["legs"][0][1] or abs(l["cost"] - x["cost"]) >= .03): print(f"  {n:34s}{g[10:]:15s}live: {show(g, l)}  |  {s}: {show(g, x)}")
    print("\n===== Starting at the SCHEDULED time (all that past data knows) ====="); table("sched", ("live", "second", "minute"))
