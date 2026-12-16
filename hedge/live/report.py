#!/usr/bin/env python3
"""Summarise a night's logs. Usage: python3 report.py [YYYY-MM-DD]   (default: latest). Safe to run while the scanner is going."""
import collections, csv, datetime as dt, glob, json, os, statistics as st, sys
HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "logs", sys.argv[1]) if len(sys.argv) > 1 else max(glob.glob(os.path.join(HERE, "logs", "20*")))
if not os.path.isdir(D): D = sys.argv[1]
f = lambda n: os.path.join(D, n)
ep = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
hm = lambda t: dt.datetime.fromtimestamp(t).strftime("%H:%M:%S")
fl = lambda x: float(x) if x not in ("", None) else None
def rows(n): return [r for r in csv.DictReader(open(f(n))) if r and None not in r.values()] if os.path.exists(f(n)) else []
def jl(n):
    for x in open(f(n)) if os.path.exists(f(n)) else ():
        try: yield json.loads(x)
        except ValueError: pass                                  # half-written last line
games = {g["id"]: g for g in json.load(open(f("games.json")))}
res = json.load(open(f("results.json"))) if os.path.exists(f("results.json")) else {}
quotes = rows("quotes.csv"); BREAK = 10; STEP = 3                # >10s between snapshots ends an opportunity
KT = .07; FEES = (("app 0.11", "0.11"), ("0.095", "0.095"), ("worst 0.117", "0.117"), ("API 0.0695", "0.0695"))
NAME = {"K+P": "Kalshi + Polymarket US", "P+K": "Kalshi + Polymarket US", "K+K": "Kalshi only (control)", "P+P": "Polymarket US only (control)"}
print(f"=== {os.path.basename(D)} | {len(games)} games, {len(quotes)} game-snapshots, {len(res)} settled ===")
bad = lambda r: int(r["poly_cache_age"] or 99) > 2 or int(r["gap_ms"]) > 1500
by = collections.defaultdict(list)
for r in quotes: by[r["game"]].append(r)
for g, rs in by.items():
    ts = [ep(r["ts"]) for r in rs]; holes = [(a, b) for a, b in zip(ts, ts[1:]) if b - a > 30]
    print(f"{g[10:]}: {len(rs)} snapshots {hm(ts[0])}-{hm(ts[-1])}, {sum(r['phase'] == 'live' for r in rs)} after scheduled tip; stale/slow: {sum(map(bad, rs))}; "
          f"Poly not open: {sum(r['poly_state'] != 'MARKET_STATE_OPEN' for r in rs)}; gaps >30s: {len(holes)} ({sum(b - a for a, b in holes) / 60:.0f} min); winner: {res.get(g, {}).get('winner', 'not settled')}")

print("\n--- 1. Buying both teams for under $1 ---")
def cost(r, va, vb, th, fee=True):
    px = []
    for s, v in (("A", va), ("B", vb)):
        if v == "K": p = min([x for x in (fl(r[s + "_k_ask"]), fl(r[s + "_kno_ask"])) if x], default=None)
        else: p = fl(r[s + "_p_ask"]) if r["poly_state"] == "MARKET_STATE_OPEN" else None
        if not p: return None
        px.append(p + (fee and (KT if v == "K" else th) * p * (1 - p)))
    return sum(px)
for ph in ("pre", "live"):
    ok = [r for r in quotes if r["phase"] == ph and not bad(r)]
    for lab, combos in (("cross-site", ("KP", "PK")), ("Kalshi only", ("KK",)), ("Poly only", ("PP",))):
        raw = [min(c) for r in ok if (c := [x for a, b in combos if (x := cost(r, a, b, .11, False))])]; net = [min(c) for r in ok if (c := [x for a, b in combos if (x := cost(r, a, b, .11))])]
        if raw: print(f"{ph:4} {lab:11}: cheapest pair median ${st.median(raw):.3f} before fees / ${st.median(net):.3f} after; best ever ${min(raw):.3f} / ${min(net):.3f}; under $1 before fees {sum(x < 1 - 1e-9 for x in raw) / len(raw):.1%} of the time")
locks = rows("locks.csv"); good = [r for r in locks if not bad(r)]
print(f"({len(locks) - len(good)} logged rows ignored as stale/slow)")
for lab, th in FEES:
    grp = collections.defaultdict(list)
    for r in good:
        if float(r["profit_" + th]) > 0: grp[r["game"], r["combo"]].append(r)
    eps = collections.defaultdict(list)
    for (g, c), rs in grp.items():
        cur = []
        for r in sorted(rs, key=lambda r: r["ts"]):
            if cur and ep(r["ts"]) - ep(cur[-1]["ts"]) > BREAK: eps[NAME[c]].append(cur); cur = []
            cur.append(r)
        eps[NAME[c]].append(cur)
    print(f"Poly fee {lab}:" + ("" if eps else " never under $1 after fees"))
    for c, es in eps.items():
        pr = [float(r["profit_" + th]) for e in es for r in e]; sz = [float(r["size"]) for e in es for r in e]; du = [ep(e[-1]["ts"]) - ep(e[0]["ts"]) + STEP for e in es]
        bestusd = sum(max(float(r["profit_" + th]) * float(r["size"]) for r in e) for e in es)
        print(f"   {c}: {len(es)} moments ({sum(len(e) == 1 for e in es)} seen in only one snapshot), ~{sum(du):.0f}s total, length median {st.median(du):.0f}s max {max(du):.0f}s; "
              f"profit/pair median {st.median(pr) * 100:.2f}c max {max(pr) * 100:.2f}c; size median {st.median(sz):.0f} max {max(sz):.0f}; theoretical max ${bestusd:.2f} if every one was caught at full size")

print("\n--- 2. Would a resting Kalshi limit buy really fill? (100 contracts) ---")
print("Kalshi NBA prices move in whole cents, so 47.6c cannot be entered; the two real choices, 47c and 48c, are tested.")
SZ = 100; dep = collections.defaultdict(list); tr = collections.defaultdict(list)
for d in jl("depth.jsonl"): dep[d["game"]].append((ep(d["ts"]), d["k"]))
for r in rows("trades.csv"):
    if r["block"] == "0": tr[r["ticker"]].append((ep(r["ts"]), float(r["yes_price"]), float(r["count"]), r["taker_book_side"]))
for x in tr.values(): x.sort()
half, tip = {}, {}
for s in jl("scores.jsonl"):
    d = s["d"].get("details", s["d"]); t = ep(s["ts"])
    if (d.get("period") or 0) >= 1 and d.get("status") not in ("scheduled", None): tip.setdefault(s["game"], t)
    if (d.get("period") or 0) >= 3: half.setdefault(s["game"], (t, abs(d["home_points"] - d["away_points"])))

def place(g, team, t0, L, strict):
    """Returns (fill_time or None, price, was_taker, queue_ahead, note)."""
    for r in by[g]:
        t = ep(r["ts"])
        if t < t0: continue
        s = "A" if r["A_team"] == team else "B"; ask = fl(r[s + "_k_ask"])
        if ask is None: continue
        if ask <= L + 1e-9: return t, ask, True, 0, f"filled at once at {ask:.2f} (already that cheap)"
        q = next((k.get(team, {}).get(str(L), 0) for u, k in dep[g] if u >= t - .01), 0); vol = 0
        for u, p, n, side in tr[games[g]["tickers"][team]]:
            if u <= t or p > L + 1e-9: continue
            if not strict: return u, L, False, q, f"queue {q:.0f}"
            if side != "ask": continue                           # only sellers hitting bids use up the queue
            vol += n
            if p < L - 1e-9 or vol >= q + SZ: return u, L, False, q, f"queue {q:.0f}" + (", price traded through" if p < L - 1e-9 else "")
        return None, L, False, q, f"queue {q:.0f}, only {vol:.0f} sold into it"
    return None, L, False, 0, "no quotes"

def hedge(g, t0, L, strict):
    """Leg 1: first team whose ask is <= 50c from t0 on. Leg 2: the other team, placed once leg 1 fills."""
    for r in by[g]:
        if ep(r["ts"]) < t0: continue
        c = [(a, r[s + "_team"]) for s in "AB" if (a := fl(r[s + "_k_ask"])) and a <= .5]
        if c: break
    else: return None
    x = min(c)[1]; y = next(t for t in games[g]["teams"] if t != x); one = place(g, x, ep(r["ts"]), L, strict)
    return x, y, ep(r["ts"]), one, place(g, y, one[0], L, strict) if one[0] else None
def pnl(g, h, mk):
    win = res[g]["winner"]; tot = 0
    for team, leg in ((h[0], h[3]), (h[1], h[4])):
        if leg and leg[0]: tot += (team == win) - leg[1] - (KT if leg[2] else mk) * leg[1] * (1 - leg[1])
    return tot
first = {g: ep(rs[0]["ts"]) for g, rs in by.items()}
starts = (("from when we started watching", first), ("from tip-off", {g: tip.get(g, games[g]["start"]) for g in by}), ("from 2nd-half start, only if within 8 points", {g: t for g, (t, m) in half.items() if m <= 8}))
for lab, t0 in starts:
    for L in (.47, .48):
        for strict in (True, False):
            print(f"\n{lab}, limit {L:.2f}, {'STRICT (queue must clear)' if strict else 'OPTIMISTIC (any trade at that price)'}"); tot = [0, 0]; n = b = 0
            for g in t0:
                h = hedge(g, t0[g], L, strict)
                if not h: print(f"   {g[10:]}: nobody at 50c or less yet"); continue
                x, y, t, a, z = h; line = f"   {g[10:]}: bid on {x} {hm(t)} -> " + (f"filled {hm(a[0])}" if a[0] else "NOT filled") + f" ({a[4]})"
                if z: line += f"; then {y} -> " + (f"filled {hm(z[0])}" if z[0] else "NOT filled") + f" ({z[4]})"
                if g in res:
                    p = [pnl(g, h, m) for m in (0, .0175)]; tot = [i + j for i, j in zip(tot, p)]; n += bool(a[0]); b += bool(z and z[0]); line += f"; {res[g]['winner']} won: {p[0] * SZ:+.2f} dollars"
                print(line)
            if n: print(f"   TOTAL settled: {n} first bets, {b} completed pairs, ${tot[0] * SZ:+.2f} per 100 contracts with no maker fee, ${tot[1] * SZ:+.2f} if Kalshi charges its 0.0175 maker fee")
print("""
--- Caveats ---
* Polled about every 3s: gaps shorter than that are missed, and a one-snapshot gap may have been gone before anyone could click.
* The two sites are read a fraction of a second apart; during fast plays a 'gap' can just be that timing difference.
* Two orders on two sites are never simultaneous: getting one leg and missing the other leaves a plain bet.
* Size is only what sat at the best price. Cancellations ahead of us are unseen (strict may be slightly pessimistic).
* One night of games is far too small a sample to judge profit. Rules for postponed/cancelled games differ slightly between sites.""")
