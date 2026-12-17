"""How much do 1-minute candles hide? Compares the per-second trades with 1-minute closes built from the SAME trades,
and checks a few games against Kalshi's official 1-minute candles."""
import glob, gzip, json, os, statistics as st, sys
import second_test as T
G = T.load(); mv = []; both = rebound = 0
for g in G:
    m = {}
    for t, p, _ in g["buy"][0]: m.setdefault(t // 60, []).append(p)
    mv += [(max(v) - min(v), abs(v[-1] - v[0])) for v in m.values() if len(v) > 1 and .05 < v[-1] < .95]
r = [a for a, _ in mv]; q = lambda f: 100 * sorted(r)[int(f * len(r))]
print(f"{len(G)} games, {len(r)} live minutes priced 5-95c. High-low inside a minute: median {q(.5):.1f}c, 90th pct {q(.9):.1f}c, 99th {q(.99):.1f}c; moved >=3c in {100*st.mean(x>=.03-1e-9 for x in r):.0f}%, >=5c in {100*st.mean(x>=.05-1e-9 for x in r):.0f}%, >=10c in {100*st.mean(x>=.10-1e-9 for x in r):.1f}% of minutes")
def minute(g):      # the same game seen only through the last price of each minute, bets filled at the next minute's close
    h = dict(g)
    for k in ("buy", "sell"):
        h[k] = []
        for s in (0, 1):
            d = {}
            for t, p, _ in g[k][s]: d[t // 60 * 60 + 60] = p
            h[k].append([(t, p, p) for t, p in d.items()])
    h["tape"] = sorted((t, s, p) for s in (0, 1) for t, p, _ in h["buy"][s]); return h
M = [minute(g) for g in G]; days = sorted({g["day"] for g in G}); T.CUT = days[int(.6 * len(days))]
R = [(f"favorite >= {int(x*100)}c", lambda g, x=x: T.favorite(g, x)) for x in (.8, .9, .95)] + [("both teams, <= 47.6c", lambda g: T.both(g, "cap")), ("both teams, lock 1c", lambda g: T.both(g, "lock")), ("buy after 15c fall", lambda g: T.crash(g, .15))]
for n, f in R:
    a = [(x["pnl"], y["pnl"], x["cap"], y["cap"]) for g, h in zip(G, M) if (x := f(g)) and (y := f(h))]
    for lab, H in (("second", G), ("minute", M)): print(T.line(n + " [" + lab + "]", H, f)[0])
    print("     games in both:", len(a), " same win/loss result:", sum((x > 0) == (y > 0) for x, y, _, _ in a))
