"""Round 2: download tennis / table-tennis match data (public, read-only). Cached and resumable."""
import json, os, random, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import hedge as h

FULL = ["KXATPMATCH", "KXWTAMATCH", "KXATPCHALLENGERMATCH", "KXWTACHALLENGERMATCH", "KXDAVISCUPMATCH"]
SAMPLE = ["KXITFMATCH", "KXITFWMATCH", "KXLIGAPROMATCH"]     # too many: random 250 matches each, for the liquidity ranking only
N_SAMPLE = 250

def events(series):
    ev = {}
    for m in h.kalshi_markets(series): ev.setdefault(m["event_ticker"], []).append(m)
    ev = {k: v for k, v in ev.items() if len(v) == 2}
    if series in SAMPLE:
        keys = sorted(ev); random.Random(7).shuffle(keys); ev = {k: ev[k] for k in keys[:N_SAMPLE]}
    return ev

def poly(tag, name):
    f = os.path.join(h.DATA, f"p2_{name}.json")
    if os.path.exists(f): return json.load(open(f))
    day0 = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=h.DAYS_BACK + 2)
    out, seen = [], set()
    def day(i):
        rows, off = [], 0
        while True:
            page = h.get_json(f"{h.GAMMA}/events", {"tag_slug": tag, "closed": "true", "limit": 50, "offset": off,
                "end_date_min": (day0 + timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "end_date_max": (day0 + timedelta(days=i + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")}) or []
            rows += page; off += len(page)
            if len(page) < 50: return rows
    with ThreadPoolExecutor(4) as ex: days = list(ex.map(day, range(h.DAYS_BACK + 12)))   # tennis endDate = start + 7 days
    for rows in days:
        for ev in rows:
            if ev["slug"] in seen: continue
            for m in ev.get("markets", []):
                if (m.get("sportsMarketType") or "").lower() != "moneyline": continue
                outs, toks, pr = h.jl(m.get("outcomes")), h.jl(m.get("clobTokenIds")), h.jl(m.get("outcomePrices"))
                if not (outs and toks and pr) or len(outs) != 2: continue
                out.append({"slug": ev["slug"], "title": ev["title"], "outcomes": outs, "tokens": toks, "prices": [float(x) for x in pr],
                            "start": m.get("gameStartTime") or ev.get("startTime"), "evstart": ev.get("startTime"),
                            "finished": ev.get("finishedTimestamp"), "end": m.get("closedTime") or ev.get("closedTime"),
                            "volume": float(m.get("volumeNum") or m.get("volume") or 0)})
                seen.add(ev["slug"]); break
    json.dump(out, open(f, "w")); print(f"poly {name}: {len(out)} matches", flush=True)
    return out

if __name__ == "__main__":
    pt = poly("tennis", "tennis"); poly("table-tennis", "tabletennis")
    jobs = [("k", s, m) for s in FULL + SAMPLE for ms in events(s).values() for m in ms]
    jobs += [("p", None, g) for g in pt if g["slug"].split("-")[0] in ("atp", "wta", "daviscup") and "/" not in "".join(g["outcomes"]) and g["end"]]
    print(len(jobs), "histories", flush=True); n = [0, 0]
    def job(j):
        try: h.kalshi_candles(j[1], j[2]) if j[0] == "k" else h.poly_hist(j[2])
        except Exception as e: n[1] += 1; print("err", j[0], str(e)[:150], flush=True)
        n[0] += 1
        if n[0] % 500 == 0: print(n[0], flush=True)
    with ThreadPoolExecutor(6) as ex: list(ex.map(job, jobs))
    print("done; errors", n[1])
