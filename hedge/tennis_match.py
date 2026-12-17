import json, os, re, unicodedata, collections, statistics as st
import hedge as h, tennis_fetch as tf
TOUR = {"KXATPMATCH": "ATP", "KXWTAMATCH": "WTA", "KXATPCHALLENGERMATCH": "ATP Challenger", "KXWTACHALLENGERMATCH": "WTA Challenger", "KXDAVISCUPMATCH": "Davis Cup", "KXITFMATCH": "ITF men", "KXITFWMATCH": "ITF women", "KXLIGAPROMATCH": "Table tennis (Liga Pro)"}
def toks(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return set(x for x in re.sub(r"[^a-z ]", " ", s.replace("'", "")).split() if len(x) > 1)
def same(a, b):
    a, b = toks(a), toks(b); return len(a & b) >= min(2, len(a), len(b)) and len(a & b) > 0
def pair(series_list, poly):
    idx = collections.defaultdict(list)
    for p in poly:
        if "/" in "".join(p["outcomes"]) or not p["start"]: continue
        for o in p["outcomes"]:
            for t in toks(o): idx[t].append(p)
    out = []
    for s in series_list:
        for ev, ms in tf.events(s).items():
            close = h.iso(ms[0]["close_time"]); a, b = [m["yes_sub_title"] for m in ms]; best = None; seen = set()
            for t in toks(a) | toks(b):
                for p in idx.get(t, []):
                    if p["slug"] in seen: continue
                    seen.add(p["slug"]); gap = close - h.iso(p["start"])
                    if not -6 * 3600 < gap < 30 * 3600: continue
                    x, y = p["outcomes"]
                    m = [0, 1] if same(a, x) and same(b, y) else [1, 0] if same(a, y) and same(b, x) else None
                    if m and (best is None or abs(gap) < best[0]): best = (abs(gap), p, m)
            out.append((s, ev, ms, best[1] if best else None, best[2] if best else None))
    return out
def outcome(ms):   # 0/1 = winner index, None = settled at a "fair price" (walkover / not played)
    r = [m["result"] for m in ms]
    return r.index("yes") if sorted(r) == ["no", "yes"] else None
if __name__ == "__main__":
    P = pair(tf.FULL, tf.poly("tennis", "tennis")); C = collections.defaultdict(collections.Counter)
    for s, ev, ms, p, m in P:
        c = C[TOUR[s]]; c["kalshi"] += 1
        if not p: c["no poly match"] += 1; continue
        k = outcome(ms); q = p["prices"]; pw = q.index(1.0) if sorted(q) == [0.0, 1.0] else None
        kind = "agree" if (k is not None and pw is not None and m[k] == pw) else "both void/fair" if k is None and pw is None else "DIFFER winner" if k is not None and pw is not None else "kalshi winner, poly 50-50" if k is not None else "kalshi fair price, poly winner"
        c[kind] += 1
        if kind.startswith("DIFF") or "winner," in kind or kind.endswith("poly winner"): print(kind, ev, p["slug"], q, [x["result"] for x in ms], [x["settlement_value_dollars"] for x in ms])
    for k, v in C.items(): print(k, dict(v))
    # movement profile relative to three candidate starts
    prof = {n: collections.defaultdict(list) for n in ("gameStartTime", "evstart")}; diffs = []
    for s, ev, ms, p, m in P:
        if not p: continue
        f = f"{h.KC}/{ms[0]['ticker']}.json"
        if not os.path.exists(f): continue
        cs = json.load(open(f)); mids = {}
        vols = {int(c["end_period_ts"]): float(c["volume_fp"]) for c in cs}
        for c in cs:
            b, a = h.ohlc_close(c, "yes_bid"), h.ohlc_close(c, "yes_ask")
            if b is not None and a: mids[int(c["end_period_ts"])] = (a + b) / 2
        for n, key in (("gameStartTime", "start"), ("evstart", "evstart")):
            t0 = h.iso(p[key])
            if not t0: continue
            last = None; g = {}
            for t, x in sorted(mids.items()): g[int((t - t0) // 600)] = x
            for k in range(-9, 12):
                if k in g and k - 1 in g: prof[n][k].append(abs(g[k] - g[k - 1]))
        if p["finished"]: diffs.append((h.iso(ms[0]["close_time"]) - h.iso(p["finished"])) / 60)
    for n in prof: print(n, {k * 10: (round(100 * st.mean(v), 2), len(v)) for k, v in sorted(prof[n].items())})
    if diffs: print("kalshi close - poly finished, min: p10/50/90", [round(sorted(diffs)[int(len(diffs) * q)], 1) for q in (.1, .5, .9)])
