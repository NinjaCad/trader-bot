import collections, statistics as st
import hedge as h, tennis_fetch as tf, tennis_match as tm
from round2 import *
PRE_MIN, HOUR_MIN = 2_000, 100_000
def load():
    out = []; C = collections.Counter()
    for s, ev, ms, p, m in tm.pair(tf.FULL, tf.poly("tennis", "tennis")):
        C["Kalshi matches"] += 1
        if not p: C["no Polymarket match"] += 1; continue
        k = tm.outcome(ms); q = p["prices"]; pw = q.index(1.0) if sorted(q) == [0.0, 1.0] else None
        if k is None and pw is None: C["void on both (walkover)"] += 1; continue
        if k is None or pw is None or m[k] != pw: C["SETTLED DIFFERENTLY, dropped"] += 1; continue
        hf = f"{h.PH}/{p['slug']}.json"
        if not os.path.exists(hf): C["no price history"] += 1; continue
        raw = json.load(open(hf)); ph = {int(x["t"]): float(x["p"]) for x in raw}
        if len(ph) < 30 or not all(os.path.exists(f"{h.KC}/{x['ticker']}.json") for x in ms): C["no price history"] += 1; continue
        tick = [x["ticker"] for x in ms]; start = h.iso(p["start"])
        a = build(tick); b = build(tick, {"p": ph}, m[0] == 1)
        if not a or not b: C["no price history"] += 1; continue
        C["usable"] += 1; vol = a[2]
        base = {"id": ev, "lg": tm.TOUR[s], "winner": k, "start": start, "pre": sum(v for t, v in vol.items() if t <= start), "hour1": sum(v for t, v in vol.items() if start < t <= start + 3600), "res": max(x["res"] for x in raw)}
        out.append((dict(base, ts=a[0], books=a[1]), dict(base, ts=b[0], books=b[1])))
    return out, C
def main():
    G, C = load(); o = []; P = lambda s="": (o.append(s), print(s, flush=True))
    P("===== PART 2: TENNIS"); P(f"{dict(C)}"); P(f"by tour: {dict(collections.Counter(a['lg'] for a, _ in G))}; 1-min Polymarket data: {sum(a['res']==60 for a,_ in G)}")
    pre = sorted(a["pre"] for a, _ in G); P(f"pre-match Kalshi contracts p10/50/90: {[round(pre[int(len(pre)*q)]) for q in (.1,.5,.9)]}; >=100k: {sum(x>=1e5 for x in pre)}")
    RULES = ("taker", "close", "quote", "touch")
    for i, kind in ((1, "cross"), (0, "kalshi")):
        for flt, fn in ((f"pre-match >= {PRE_MIN:,}", lambda g: g["pre"] >= PRE_MIN), ("pre-match >= 10,000", lambda g: g["pre"] >= 10_000)):
            S = [g[i] for g in G if fn(g[i])]; P(f"\n-- {kind}, {flt}: {len(S)} matches"); P(HEAD)
            for r in RULES: P(row(f"pregame+live [{r}]", len(S), [x for g in S if (x := sim(g, r))]))
            for r in RULES: P(row(f"live only [{r}]", len(S), [x for g in S if (x := sim(g, r, g['start']))]))
        for lo in (40, 35, 45):
            S = [g[i] for g in G if g[i]["hour1"] >= HOUR_MIN and (p := price_at(g[i], g[i]["start"] + 3600)) is not None and lo / 100 <= p <= 1 - lo / 100]
            P(f"-- {kind}, still {lo}-{100-lo}c after 60 min AND >= {HOUR_MIN:,} contracts traded in that hour: {len(S)} of {sum(g[i]['hour1'] >= HOUR_MIN for g in G)} liquid")
            for r in RULES:
                tr = [x for g in S if (x := sim(g, r, g["start"] + 3660))]; P(row(f"  wait 1h, {lo}-{100-lo} [{r}]", len(S), tr))
                if r == "taker" and tr: P(f"      fees+half-spread paid: {100*stats(tr)['drag']:.2f}c/trade")
            P(row(f"  live-only on those same matches [taker]", len(S), [x for g in S if (x := sim(g, "taker", g["start"]))]))
        S = [g[i] for g in G if g[i]["pre"] >= PRE_MIN]
        for lg in sorted({g["lg"] for g in S}): P(row(f"  {lg}, live only [taker]", sum(g["lg"] == lg for g in S), [x for g in S if g["lg"] == lg and (x := sim(g, "taker", g["start"]))]))
    open("part2.txt", "w").write("\n".join(o) + "\n")
if __name__ == "__main__": main()
