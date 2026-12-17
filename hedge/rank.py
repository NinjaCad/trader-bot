import json, os, random, statistics as st
import hedge as h, tennis_fetch as tf, tennis_match as tm
from round2 import kalshi_book
med = lambda x: st.median(x) if x else float("nan")
def fin(ms): return sum(float(m.get("volume_fp") or 0) for m in ms)
def measure(ms, start):
    if not all(os.path.exists(f"{h.KC}/{m['ticker']}.json") for m in ms): return None
    bk, vol = kalshi_book([m["ticker"] for m in ms])
    if not bk: return None
    sp = lambda a, b: med([q[0] - q[2] for t, q in bk.items() if a <= t < b])
    return {"pre": sum(v for t, v in vol.items() if t <= start), "hour1": sum(v for t, v in vol.items() if start < t <= start + 3600), "spre": sp(start - 3600, start), "slive": sp(start, start + 3600)}
rows = []
def add(name, recs, total, pvol, n_all, small=0):
    R = [r for r in recs if r]; pre = [r["pre"] for r in R] + [0] * small
    rows.append((med(pre), f"{name:26s}{n_all:6d}{len(R):7d}{med(pre):11,.0f}{st.mean(pre):11,.0f}{med([r['hour1'] for r in R]):12,.0f}{med(total):12,.0f}{sum(total)/1e6:9,.0f}M{med(pvol):12,.0f}{100*med([r['spre'] for r in R if r['spre']==r['spre']]):8.1f}{100*med([r['slive'] for r in R if r['slive']==r['slive']]):7.1f}{100*sum(x>=1e5 for x in pre)/max(1,len(pre)):7.0f}%"))
for s, (lg, _) in h.LEAGUES.items():
    ev = {}
    for m in h.kalshi_markets(s): ev.setdefault(m["event_ticker"], []).append(m)
    ev = [x for x in ev.values() if len(x) == 2]; recs = []; small = 0
    for ms in ev:
        r = measure(ms, h.iso(ms[0]["occurrence_datetime"]) - 3 * 3600)
        if r: recs.append(r)
        else: small += 1       # round 1 only downloaded markets with >= 20k contracts; the rest are the thinnest games
    add(lg.upper(), recs, [fin(x) for x in ev], [p["volume"] for p in json.load(open(f"{h.DATA}/p_{lg}.json"))], len(ev), small)
pt, ptt = tf.poly("tennis", "tennis"), tf.poly("table-tennis", "tabletennis")
for s in tf.FULL + tf.SAMPLE:
    allv = {}
    for m in h.kalshi_markets(s): allv[m["event_ticker"]] = allv.get(m["event_ticker"], 0) + float(m["volume_fp"])
    if "LIGA" in s:   # Polymarket has no Liga Pro matches; Kalshi occurrence time = scheduled start + 3h (checked against the rules text)
        recs = [measure(ms, h.iso(ms[0]["occurrence_datetime"]) - 3 * 3600) for ms in tf.events(s).values()]; pv = [p["volume"] for p in ptt]
    else:
        P = [x for x in tm.pair([s], pt) if x[3]]; recs = [measure(ms, h.iso(p["start"])) for _, _, ms, p, _ in P]; pv = [p["volume"] for _, _, _, p, _ in P]
    add(tm.TOUR[s], recs, list(allv.values()), pv, len(allv))
print(f"{'':26s}{'games':>6s}{'timed':>7s}{'pre med':>11s}{'pre mean':>11s}{'1st hour med':>12s}{'total med':>12s}{'sum total':>10s}{'Poly $ med':>12s}{'spr pre':>8s}{'live':>7s}{'pre>=100k':>8s}")
for _, r in sorted(rows, key=lambda r: -r[0] if r[0] == r[0] else 1): print(r)
