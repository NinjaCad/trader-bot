#!/usr/bin/env python3
"""Clear tables of trades and paper profit for each strategy: one night, and all nights added up. No orders, no keys.
Usage: python summary.py [YYYY-MM-DD] [--refresh]   (default: latest night; or double-click summary.bat)
Writes summary.html and summary.csv into that night's folder. Uses report.py's own calculations, so the numbers always match it.
Finished nights are remembered in summary.json; --refresh recalculates them."""
import contextlib, csv, glob, html, io, json, os, runpy, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); from common import LIVE_LOGS, RESULTS, folder
N = 100; MAKER = .0175
VERSION = 4                                                       # raise when the strategies change, so saved nights are recalculated
KT, PT = .07, .11                                                 # taker fee rates: Kalshi, Polymarket US app
fee = lambda p, rate=KT: rate * p * (1 - p)

def hedges(R):
    """Yields (strategy, fill rule, [(game, both bets filled, profit if limit orders were free, profit after all fees, money spent)])."""
    res, by, fl, ep, start = R["res"], R["by"], R["fl"], R["ep"], R["starts"][1][1]
    def result(g, legs, sold=None):
        """legs: (team, price, taker fee rate, or None for a resting Kalshi order). sold: money received for selling the first bet early."""
        cost = sum(p + (fee(p, r) if r else 0) for _, p, r in legs); mk = sum(fee(p, MAKER) for _, p, r in legs if not r)
        back = sold if sold is not None else sum(t == res[g]["winner"] for t, _, _ in legs)
        return (g[10:], len(legs) == 2, (back - cost) * N, (back - cost - mk) * N, (cost + mk) * N)
    def later(g, t0, team):
        for r in by[g]:
            if ep(r["ts"]) > t0: yield r, "A" if r["A_team"] == team else "B"
    def run(one):
        return [x for g in start if g in res and (x := one(g))]
    def base(L, strict, stop=None):
        def one(g):
            h = R["hedge"](g, start[g], L, strict)
            if not h or not h[3][0]: return None
            x, y, _, a, z = h; legs = [(x, a[1], KT if a[2] else None)]
            if stop and a[1] > stop + .05:                                              # sell the first bet if its bid falls this far before the second fills (skipped if it was bought near there)
                for r, s in later(g, a[0], x):
                    if z[0] and ep(r["ts"]) >= z[0]: break
                    b = fl(r[s + "_k_bid"])
                    if b and b <= stop + 1e-9: return result(g, legs, b - fee(b))
            if z[0]: legs.append((y, z[1], KT if z[2] else None))
            return result(g, legs)
        return one
    def lock(sites, keep=.01):                                    # buy the second team as soon as that locks in a profit after fees
        def one(g):
            h = R["hedge"](g, start[g], .47, True)
            if not h or not h[3][0]: return None
            x, y, _, a, _ = h; first = (x, a[1], KT if a[2] else None); spent = a[1] + fee(a[1], KT if a[2] else MAKER)
            for r, s in later(g, a[0], y):
                for site, col, rate in (("K", "_k_ask", KT), ("P", "_p_ask", PT)):
                    p = fl(r[s + col])
                    if site in sites and p and float(r[s + col + "sz"] or 0) >= N and spent + p + fee(p, rate) <= 1 - keep: return result(g, [first, (y, p, rate)])
            return result(g, [first])
        return one
    def favorite(least):
        def one(g):
            for r in by[g]:
                if ep(r["ts"]) < start[g]: continue
                c = [(p, r[s + "_team"]) for s in "AB" if (p := fl(r[s + "_k_ask"]))]
                if len(c) == 2: return result(g, [(max(c)[1], max(c)[0], KT)]) if least <= max(c)[0] < 1 else None
        return one
    for L in (.47, .48):
        for strict in (True, False): yield f"Hedge from tip-off, {round(L * 100)}c", "strict" if strict else "optimistic", run(base(L, strict))
    yield "NEW Hedge 47c, sell first bet if it drops to 25c", "strict", run(base(.47, True, .25))
    yield "NEW Lock in 1c+ profit, either site", "buy now", run(lock("KP"))
    yield "NEW One bet: big favorite (85c+) at tip-off", "buy now", run(favorite(.85))

def moments(R, th="0.11", gap=1.0):
    """Cross-site under-$1 moments: (seconds, first profit per pair, best profit per pair, size at the start)."""
    ep = R["ep"]; f = os.path.join(R["D"], "feed_locks.csv"); eps = []
    if not os.path.exists(f): return []
    with open(f) as fh: rows = [r for r in csv.DictReader(fh) if float(r["profit_" + th]) > 0]
    for r in sorted(rows, key=lambda r: (r["game"], r["combo"], r["ts"])):
        if eps and (r["game"], r["combo"]) == (eps[-1][-1]["game"], eps[-1][-1]["combo"]) and ep(r["ts"]) - ep(eps[-1][-1]["ts"]) <= gap: eps[-1].append(r)
        else: eps.append([r])
    return [(ep(e[-1]["ts"]) - ep(e[0]["ts"]), float(e[0]["profit_" + th]), max(float(r["profit_" + th]) for r in e), min(float(e[0]["szA"]), float(e[0]["szB"]))) for e in eps]

def night(d, refresh):
    """Results for one night's folder, calculated by report.py."""
    c = os.path.join(d, "summary.json")
    if os.path.exists(c) and not refresh:
        with open(c) as fh: old = json.load(fh)
        if old.get("version") == VERSION: return old
    print("calculating", os.path.basename(d), "...", flush=True); sys.argv = ["report.py", d]
    with contextlib.redirect_stdout(io.StringIO()): R = runpy.run_path(os.path.join(HERE, "report.py"))
    out = dict(version=VERSION, settled=len(R["res"]), games=len(R["games"]), hedges=list(hedges(R)), moments=moments(R))
    if out["settled"] == out["games"]:
        with open(c, "w") as fh: json.dump(out, fh)
    return out

def merge(nights):
    """Add several nights together, strategy by strategy."""
    h = {}
    for x in nights:
        for n, rule, g in x["hedges"]: h.setdefault((n, rule), []).extend(g)
    return dict(settled=sum(x["settled"] for x in nights), hedges=[(n, r, g) for (n, r), g in h.items()], moments=[m for x in nights for m in x["moments"]])

usd = lambda x: f"{'-' if round(x, 2) < 0 else '+'}${abs(x):,.2f}"
HEAD = ["Strategy", "Fill rule", "Trades (games bet)", "Both bets filled", "Only one bet filled", "Won / lost", "Money spent", "Profit if limit orders were free", "Profit after all fees", "Return %", "Average per trade"]
LEGEND = ["Only one bet filled: we bought one team but never got the other, so that game was a plain bet that could lose everything.",
          "Profit after all fees includes the fee Kalshi charges on filled NBA limit orders. Return % is that profit divided by money spent.",
          "Strict: orders ahead of ours must fill first. Optimistic: any trade at our price counts. Buy now: pays the current asking price.",
          "The rows are different ways to bet the same games, so don't add them together."]
AHEAD = ["Both teams under $1 across the two sites", "Chances", f"Profit at {N} contracts", "Profit at full size, best price"]
def tables(x):
    body = []
    for n, rule, g in x["hedges"]:
        p = sum(t[3] for t in g); cost = sum(t[4] for t in g); both = sum(t[1] for t in g); won = sum(t[3] > 0 for t in g); single = n.startswith("NEW One bet")
        body.append([n, rule, len(g), "-" if single else both, "-" if single else len(g) - both, f"{won} / {len(g) - won}", f"${cost:,.2f}", usd(sum(t[2] for t in g)), usd(p), f"{p / cost:+.1%}" if cost else "-", usd(p / len(g)) if g else "-"])
    arb = [[lab, len(m), usd(sum(a * min(N, s) for _, a, _, s in m)), usd(sum(b * s for _, _, b, s in m))] for lab, m in
           (("All chances (most last under 0.1 s, so only a bot could try)", x["moments"]), ("Only those lasting 1 second or more", [m for m in x["moments"] if m[0] >= 1]))]
    return body, arb

def text(h, b):
    w = [max(len(str(r[i])) for r in [h] + b) for i in range(len(h))]
    for r in [h] + b: print("  ".join(str(c).ljust(x) if i == 0 else str(c).rjust(x) for i, (c, x) in enumerate(zip(r, w))))
def table(h, b):
    cell = lambda c, i: f"<td class='{'n' if i else ''} {'neg' if str(c)[:1] == '-' and len(str(c)) > 1 else 'pos' if str(c)[:1] == '+' else ''}'>{html.escape(str(c))}</td>"
    return "<div class=s><table><tr>" + "".join(f"<th>{html.escape(x)}</th>" for x in h) + "</tr>" + "".join("<tr>" + "".join(cell(c, i) for i, c in enumerate(r)) + "</tr>" for r in b) + "</table></div>"

def main():
    args = [a for a in sys.argv[1:] if a != "--refresh"]; refresh = "--refresh" in sys.argv
    dirs = [d for d in sorted(glob.glob(os.path.join(LIVE_LOGS, "20*"))) if os.path.exists(os.path.join(d, "games.json")) and not os.path.isdir(d + "-corrected")]
    if not dirs: sys.exit("no recorded nights yet")
    want = [d for d in dirs if args and os.path.basename(d) in (args[0], args[0] + "-corrected")] if args else dirs[-1:]
    if not want: sys.exit(f"no logs for {args[0]}")
    data = {d: night(d, refresh) for d in dirs}; D = want[0]; parts = [(os.path.basename(D), data[D])]
    parts.append((f"All {len(dirs)} nights" if len(dirs) > 1 else "All nights (only 1 so far)", merge(list(data.values()))))
    sections = []
    with open(os.path.join(D, "summary.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        for title, x in parts:
            body, arb = tables(x); print(f"\n=== {title}: {x['settled']} settled games, paper results, {N} contracts per bet ===\n"); text(HEAD, body); print(); text(AHEAD, arb)
            for r in [[title], HEAD, *body, [], AHEAD, *arb, []]: w.writerow(r)
            sections.append(f"<h2>{html.escape(title)}: {x['settled']} settled games</h2>{table(HEAD, body)}<br>{table(AHEAD, arb)}")
        for x in LEGEND: w.writerow([x])
    pick = [(n, r, {g[0]: g for g in gs}) for n, r, gs in data[D]["hedges"]]
    per = [[g] + [(usd(d[g][3]) + ("" if d[g][1] or n.startswith("NEW One bet") else " (one bet)")) if g in d else "no bet" for n, _, d in pick] for g in sorted({g for _, _, d in pick for g in d})]
    page = f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width"><title>Strategy results {os.path.basename(D)}</title>
<style>:root{{color-scheme:light dark}}body{{font:16px/1.5 system-ui,sans-serif;max-width:1200px;margin:2rem auto;padding:0 1rem}}.s{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
th,td{{padding:.5rem .7rem;border-bottom:1px solid #8885;text-align:left;vertical-align:bottom}}.n{{text-align:right;white-space:nowrap}}th:not(:first-child){{text-align:right}}.pos{{color:light-dark(#12703a,#6fd699)}}.neg{{color:light-dark(#b3261e,#ff9a90)}}</style>
<h1>Strategy results</h1><p>Paper results only: no real bets were placed. {N} contracts per bet, regular trading fees included.</p>
{''.join(sections)}{''.join(f'<p>{html.escape(x)}</p>' for x in LEGEND)}
<h2>Profit by game, {os.path.basename(D)}</h2>{table(["Game"] + [n + ", " + r for n, r, _ in pick], per)}<p>After all fees. "One bet" means the second bet never filled.</p></html>"""
    out = os.path.join(D, "summary.html")
    with open(out, "w", encoding="utf-8") as f: f.write(page)
    print("\n" + "\n".join(LEGEND) + "\nPage:", out)

if __name__ == "__main__": main()
