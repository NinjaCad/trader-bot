"""Strategies replayed second by second on past games, one report per sport. Fake money, Kalshi only.
Usage: python second_test.py [SERIES ...] [--dir=by_second]    (default: every sport in data/by_second, from second_fetch.py)
Games start at the real tip-off when it is known (data/tips.json, from season_fetch.py --tips), else at the scheduled time.
Trades from both teams' markets are used when both were downloaded (second_fetch.py --both); with one market some bets go missing.
Signal = a price somebody just paid. We then buy at the WORST price any buyer of that team paid in the first second with a trade,
at least DELAY s later (no trade within 60 s = no bet). Market orders, Kalshi fee 0.07*p*(1-p). Nothing here peeks at the future:
rules were fixed before the run; PICK = first 60% of game days, TEST = the rest. Writes second_results.txt (--dir: second_results_<dir>.txt)."""
import glob, gzip, json, os, statistics as st, sys
from datetime import datetime, timedelta, timezone
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); DELAY = 2
fee = lambda p: 0.07 * p * (1 - p)
OUT = []
def P(s=""): OUT.append(s); print(s, flush=True)
SPORT = {"KXNBAGAME": "NBA", "KXWNBAGAME": "WNBA", "KXNFLGAME": "NFL", "KXNHLGAME": "NHL", "KXMLBGAME": "MLB", "KXNCAAFGAME": "college football", "KXNCAAMBGAME": "men's college basketball",
         "KXATPMATCH": "ATP tennis", "KXWTAMATCH": "WTA tennis", "KXATPCHALLENGERMATCH": "ATP Challenger tennis", "KXWTACHALLENGERMATCH": "WTA Challenger tennis"}
def load(series=None, folder="by_second"):
    G = []; tips = {}; f = os.path.join(HERE, "data", "tips.json")
    if os.path.exists(f):
        with open(f) as fh: tips = json.load(fh)
    for f in sorted(glob.glob(os.path.join(HERE, "data", folder, (series or "") + "*.gz"))):
        g = json.load(gzip.open(f, "rt")); b = [[], []]; s = [[], []]      # buys[side] = (second, last paid, worst paid); sells[side] = (second, last, worst received)
        g["series"] = g["event"].split("-")[0]; g["real_tip"] = "tip" in g or g["event"] in tips; g["start"] = g.get("tip") or tips.get(g["event"], [g["start"]])[0]
        g["rows"] = [x for x in g["rows"] if x[0] >= g["start"]]
        for (t, al, ah, a, bl, bh, b_, v), y in sorted([(x, 0) for x in g["rows"]] + [(x, 1) for x in g.get("rows2", []) if x[0] >= g["start"]], key=lambda q: q[0][0]):      # y: which side is this market's Yes
            if a is not None: b[y].append((t, a, ah)); s[1 - y].append((t, 1 - a, 1 - ah))          # someone bought Yes = a seller of No got 1 - price
            if b_ is not None: b[1 - y].append((t, 1 - b_, 1 - bl)); s[y].append((t, b_, bl))
        if len(g["rows"]) < 300: continue
        g.update(buy=b, sell=s, win=0 if g["yes_won"] else 1, day=(datetime.fromtimestamp(g["start"], timezone.utc) - timedelta(hours=8)).date(),
                 tape=sorted([(t, 0, p) for t, p, _ in b[0]] + [(t, 1, p) for t, p, _ in b[1]]))
        G.append(g)
    return G
def nxt(q, t, wait=60):
    import bisect
    i = bisect.bisect_left(q, (t + DELAY, -1, -1))
    return q[i] if i < len(q) and q[i][0] <= t + DELAY + wait else None
def hold(g, s, t, stop=None):
    e = nxt(g["buy"][s], t)
    if not e or not 0 < e[2] < 1: return None
    c = e[2] + fee(e[2]); x = {"px": e[2], "cap": c, "won": g["win"] == s, "day": g["day"], "min": (e[0] - g["start"]) / 60, "out": False}
    if stop:
        for u, p, _ in g["sell"][s]:
            if u > e[0] and p <= stop:
                q = nxt(g["sell"][s], u, 600)
                if q: x.update(pnl=q[2] - fee(q[2]) - c, out=True); return x
                break
    x["pnl"] = x["won"] - c; return x
def favorite(g, T, after=0, stop=None):
    for t, s, p in g["tape"]:
        if t >= g["start"] + after * 60 and p >= T: return hold(g, s, t, stop)
def open_price(g):
    a = [p for t, p, _ in g["buy"][0] if t <= g["start"] + 120]
    return st.median(a) if a else None
def dip(g, fav, low):
    o = open_price(g)
    if o is None: return None
    s = 0 if o >= .5 else 1
    if max(o, 1 - o) < fav: return None
    for t, p, _ in g["buy"][s]:
        if p <= low: return hold(g, s, t)
def crash(g, drop, secs=120):
    """buy a team right after it fell `drop` in 2 minutes, while still 15-85c"""
    import collections
    for q in [sorted((t, s, p) for s in (0, 1) for t, p, _ in g["buy"][s])]:
        w = [collections.deque(), collections.deque()]
        for t, s, p in q:
            d = w[s]; d.append((t, p))
            while d[0][0] < t - secs: d.popleft()
            if t - secs >= g["start"] and max(x for _, x in d) - p >= drop - 1e-9 and .15 <= p <= .85: return hold(g, s, t)
def both(g, rule, floor=0):
    for t, s, p in g["tape"]:
        if floor <= p <= 1 / 2.1:
            x = hold(g, s, t)
            if not x: return None
            t1 = g["start"] + x["min"] * 60
            for u, p2, _ in g["buy"][1 - s]:
                if u <= t1: continue
                if (p2 <= 1 / 2.1) if rule == "cap" else x["cap"] + p2 + fee(p2) <= .99:
                    e = nxt(g["buy"][1 - s], u)
                    if e: c = x["cap"] + e[2] + fee(e[2]); x.update(pnl=1 - c, cap=c, out=True)
                    break
            return x
def line(name, G, f):
    tr = [x for g in G if (x := f(g))]
    if len(tr) < 5: return f"{name:54s}{len(tr):5d}", tr
    p, c = np.array([x["pnl"] for x in tr]), np.array([x["cap"] for x in tr]); i = np.random.default_rng(1).integers(0, len(p), (4000, len(p)))
    lo, hi = np.percentile(p[i].sum(1) / c[i].sum(1), [2.5, 97.5]); r = lambda d: 100 * sum(x["pnl"] for x in d) / sum(x["cap"] for x in d) if d else float("nan")
    return (f"{name:54s}{len(tr):5d}{100*st.mean(x['px'] for x in tr):8.1f}{100*st.mean(x['won'] for x in tr):7.1f}{100*st.mean(x['out'] for x in tr):7.0f}{100*p.mean():+9.2f}{r(tr):+8.2f}  [{100*lo:+6.1f},{100*hi:+6.1f}]"
            f"{r([x for x in tr if x['day'] < CUT]):+9.2f}{r([x for x in tr if x['day'] >= CUT]):+8.2f}{st.median(x['min'] for x in tr):7.0f}"), tr
def report(G, name):
    global CUT
    days = sorted({g["day"] for g in G}); CUT = days[round(.6 * len(days))] if len(days) > 1 else days[0]
    P(f"{len(G)} {name} games {days[0]} to {days[-1]}, {sum(g['trades'] + g.get('trades2', 0) for g in G):,} trades, {sum(len(g['rows']) for g in G):,} seconds with a trade. PICK before {CUT}, TEST from then on. Real start time known for {sum(g['real_tip'] for g in G)}, both markets saved for {sum('rows2' in g for g in G)}.")
    P(f"{'':54s}{'bets':>5s}{'paid c':>8s}{'won %':>7s}{'exit%':>7s}{'c/bet':>9s}{'ret %':>8s}  {'95% range':15s}{'PICK':>9s}{'TEST':>8s}{'minute':>7s}")
    for a in (0, 60, 120):
        for T in (.70, .75, .80, .85, .90, .95): P(line(f"favorite first >= {T*100:.0f}c, from minute {a}, hold", G, lambda g: favorite(g, T, a))[0])
    for T in (.80, .90): P(line(f"favorite first >= {T*100:.0f}c, sell if it falls to {T*100-20:.0f}c", G, lambda g: favorite(g, T, 0, T - .2))[0])
    for fv in (.6, .7):
        for lw in (.5, .4, .3): P(line(f"pregame favorite >= {fv*100:.0f}c, buy when it drops to {lw*100:.0f}c", G, lambda g: dip(g, fv, lw))[0])
    for d in (.10, .15, .20): P(line(f"buy a team right after a {d*100:.0f}c fall in 2 min", G, lambda g: crash(g, d))[0])
    for r, n in (("cap", "second bet <= 47.6c"), ("lock", "second bet when >= 1c locked")):
        for fl in (0, .40): P(line(f"both teams, {n}" + (", first 40c+" if fl else ""), G, lambda g: both(g, r, fl))[0])
if __name__ == "__main__":
    folder = next((a[6:] for a in sys.argv[1:] if a.startswith("--dir=")), "by_second"); want = [a for a in sys.argv[1:] if not a.startswith("--")]
    here = sorted({os.path.basename(f).split("-")[0] for f in glob.glob(os.path.join(HERE, "data", folder, "*.gz"))})
    for series in want or here:
        G = load(series + "-", folder)
        if len(G) < 5: P(f"{SPORT.get(series, series)}: only {len(G)} usable games, skipped"); continue
        report(G, SPORT.get(series, series)); P()
    with open(os.path.join(HERE, "second_results.txt" if folder == "by_second" else f"second_results_{folder}.txt"), "w") as fh: fh.write("\n".join(OUT) + "\n")
