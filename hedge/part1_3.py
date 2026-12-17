import statistics as st, collections
from round2 import *
CHECK = {"nba": 75, "cbb": 60, "nhl": 80}
def main():
    D = load_us(); o = []; P = lambda s="": (o.append(s), print(s, flush=True))
    for kind in ("cross", "kalshi"):
        G = D[kind]; P(f"\n===== PART 1, {kind.upper()} : {len(G)} liquid games {dict(collections.Counter(g['lg'] for g in G))}"); P(HEAD)
        for r in ("taker", "close"): P(row(f"H live from start, all games [{r}]", len(G), [x for g in G if (x := sim(g, r, g['start']))]))
        for lo in (40, 35, 45):
            S = []
            for g in G:
                t = g["start"] + CHECK[g["lg"]] * 60; p = price_at(g, t)
                if p is not None and lo / 100 <= p <= 1 - lo / 100: S.append((g, t + 60))
            P(f"-- still {lo}-{100-lo}c at halftime: {len(S)}/{len(G)} games pass {dict(collections.Counter(g['lg'] for g,_ in S))}")
            for r in ("taker", "close", "quote", "touch"):
                tr=[x for g, t in S if (x := sim(g, r, t))]
                P(row(f"  halftime {lo}-{100-lo} [{r}]", len(S), tr)); 
                if r=="taker": P(f"      fees+half-spread paid: {100*stats(tr)['drag']:.2f}c/trade")
                P(row(f"  H on those same games [{r}]", len(S), [x for g, t in S if (x := sim(g, r, g['start']))]))
            if lo == 40:
                for lg in CHECK: P(row(f"  {lg} only [taker]", sum(g["lg"] == lg for g, _ in S), [x for g, t in S if g["lg"] == lg and (x := sim(g, "taker", t))]))
        for name, C in (("-15 min", {k: v - 15 for k, v in CHECK.items()}), ("+15 min", {k: v + 15 for k, v in CHECK.items()}), ("NHL at 2nd intermission (112 min) only", {"nhl": 112})):
            S = [(g, g["start"] + C[g["lg"]] * 60) for g in G if g["lg"] in C]; S = [(g, t + 60) for g, t in S if (p := price_at(g, t)) is not None and .4 <= p <= .6]
            P(row(f"  40-60, checkpoint {name} [taker]", len(S), [x for g, t in S if (x := sim(g, "taker", t))]))
    P("\n===== PART 3: limit vs market, same games")
    for kind in ("kalshi", "cross"):
        G = D[kind]
        for label, b in (("A/B pregame+live", lambda g: None), ("H/C live only", lambda g: g["start"])):
            P(f"\n-- {kind}, {label}"); P(HEAD); R = {}
            for r in ("taker", "close", "quote", "touch"):
                R[r] = [sim(g, r, b(g)) for g in G]; P(row(f"  {r}", len(G), [x for x in R[r] if x]))
            for r in ("close", "quote", "touch"): P(row(f"  {r}, Kalshi maker fee 0.0175 if it applies", len(G), [x for g in G if (x := sim(g, r, b(g), mfee=MAKER_API))]))
            same = sum((a is None) == (c is None) and (not a or (a["l1"]["t"], a["l1"]["side"], a["filled"], a["l2"] and a["l2"]["t"]) == (c["l1"]["t"], c["l1"]["side"], c["filled"], c["l2"] and c["l2"]["t"])) for a, c in zip(R["taker"], R["close"]))
            P(f"  identical trades (same minute, team, leg 2) market vs round-1 limit: {same}/{len(G)}")
            for r in R:
                for leg in ("l1", "l2"):
                    L = [x[leg] for x in R[r] if x and x[leg]]; M = [l for l in L if l["rest"]]; px = sorted(l["px"] for l in L); q = lambda f: 100 * px[int(f * (len(px) - 1))]
                    s = f"  {r:6s}{leg}: n={len(L)} price mean {100*st.mean(px):.1f} p10/50/90 {q(.1):.0f}/{q(.5):.0f}/{q(.9):.0f}  fee {100*st.mean(l['fee'] for l in L):.2f}c  resting {len(M)}"
                    if M: s += f" | resting: paid {100*st.mean(l['px'] for l in M):.1f}, ask at minute end {100*st.mean(l['ask'] for l in M):.1f}, fair then {100*st.mean(l['mid'] for l in M):.1f}, fair +5min {100*st.mean(l['mid5'] for l in M if l['mid5'] is not None):.1f}, gapped>=5c {100*st.mean(l['px']-l['ask']>=.05-1e-9 for l in M):.0f}%"
                    P(s)
            for lg in CHECK:
                for r in ("taker", "close", "quote", "touch"): P(row(f"    {lg} {r}", sum(g["lg"] == lg for g in G), [x for x, g in zip(R[r], G) if x and g["lg"] == lg]))
    open("part1_3.txt", "w").write("\n".join(o) + "\n")
main()
