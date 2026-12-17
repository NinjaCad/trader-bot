#!/usr/bin/env python3
"""Clear tables of trades and paper profit for each strategy: one night, and all nights added up. No orders, no keys.
Usage: python summary.py [YYYY-MM-DD] [--refresh]   (default: latest night; or double-click summary.bat)
Writes summary.html and summary.csv into that night's folder. Uses report.py's own calculations, so the numbers always match it.
Finished nights are remembered in summary.json; --refresh recalculates them."""
import contextlib, csv, glob, html, io, json, os, runpy, sys
HERE = os.path.dirname(os.path.abspath(__file__))
N = 100; MAKER = .0175
STARTS = {"from tip-off": "Hedge from tip-off", "from 2nd-half start, only if within 8 points": "Hedge from halftime if within 8 points"}

def hedges(R):
    res = R["res"]
    for lab, t0 in R["starts"]:
        if lab not in STARTS: continue
        for L in (.47, .48):
            for strict in (True, False):
                games = []
                for g in t0:
                    h = R["hedge"](g, t0[g], L, strict)
                    if not h or g not in res or not h[3][0]: continue
                    games.append((g[10:], bool(h[4] and h[4][0]), R["pnl"](g, h, 0) * N, R["pnl"](g, h, MAKER) * N))
                yield (f"{STARTS[lab]}, {round(L * 100)}c", "strict" if strict else "optimistic", games)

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
    if os.path.exists(c) and not refresh: return json.load(open(c))
    print("calculating", os.path.basename(d), "...", flush=True); sys.argv = ["report.py", d]
    with contextlib.redirect_stdout(io.StringIO()): R = runpy.run_path(os.path.join(HERE, "report.py"))
    out = dict(settled=len(R["res"]), games=len(R["games"]), hedges=list(hedges(R)), moments=moments(R))
    if out["settled"] == out["games"]: json.dump(out, open(c, "w"))
    return out

def merge(nights):
    """Add several nights together, strategy by strategy."""
    h = {}
    for x in nights:
        for n, rule, g in x["hedges"]: h.setdefault((n, rule), []).extend(g)
    return dict(settled=sum(x["settled"] for x in nights), hedges=[(n, r, g) for (n, r), g in h.items()], moments=[m for x in nights for m in x["moments"]])

usd = lambda x: f"{'-' if round(x, 2) < 0 else '+'}${abs(x):,.2f}"
HEAD = ["Strategy", "Fill rule", "Trades (games bet)", "Pairs completed", "Stuck with one bet", "Won / lost", "Total profit", "Profit with maker fee", "Average per trade"]
AHEAD = ["Both teams under $1 across the two sites", "Chances", f"Profit at {N} contracts", "Profit at full size, best price"]
def tables(x):
    body = []
    for n, rule, g in x["hedges"]:
        p = sum(t[2] for t in g); pairs = sum(t[1] for t in g); won = sum(t[2] > 0 for t in g)
        body.append([n, rule, len(g), pairs, len(g) - pairs, f"{won} / {len(g) - won}", usd(p), usd(sum(t[3] for t in g)), usd(p / len(g)) if g else "-"])
    arb = [[lab, len(m), usd(sum(a * min(N, s) for _, a, _, s in m)), usd(sum(b * s for _, _, b, s in m))] for lab, m in
           (("All chances (most last under 0.1 s, so only a bot could try)", x["moments"]), ("Only those lasting 1 second or more", [m for m in x["moments"] if m[0] >= 1]))]
    return body, arb

def text(h, b):
    w = [max(len(str(r[i])) for r in [h] + b) for i in range(len(h))]
    for r in [h] + b: print("  ".join(str(c).ljust(x) if i == 0 else str(c).rjust(x) for i, (c, x) in enumerate(zip(r, w))))
def table(h, b):
    cell = lambda c, i: f"<td class='{'n' if i else ''} {'neg' if str(c).startswith('-$') else 'pos' if str(c).startswith('+$') else ''}'>{html.escape(str(c))}</td>"
    return "<div class=s><table><tr>" + "".join(f"<th>{html.escape(x)}</th>" for x in h) + "</tr>" + "".join("<tr>" + "".join(cell(c, i) for i, c in enumerate(r)) + "</tr>" for r in b) + "</table></div>"

def main():
    args = [a for a in sys.argv[1:] if a != "--refresh"]; refresh = "--refresh" in sys.argv
    dirs = [d for d in sorted(glob.glob(os.path.join(HERE, "logs", "20*"))) if os.path.exists(os.path.join(d, "games.json")) and not os.path.isdir(d + "-corrected")]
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
    pick = [(n, r, {g[0]: g for g in gs}) for n, r, gs in data[D]["hedges"]]
    per = [[g] + [(usd(d[g][2]) + ("" if d[g][1] else " (stuck)")) if g in d else "no bet" for _, _, d in pick] for g in sorted({g for _, _, d in pick for g in d})]
    page = f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width"><title>Strategy results {os.path.basename(D)}</title>
<style>:root{{color-scheme:light dark}}body{{font:16px/1.5 system-ui,sans-serif;max-width:1200px;margin:2rem auto;padding:0 1rem}}.s{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
th,td{{padding:.5rem .7rem;border-bottom:1px solid #8885;text-align:left;vertical-align:bottom}}.n{{text-align:right;white-space:nowrap}}th:not(:first-child){{text-align:right}}.pos{{color:light-dark(#12703a,#6fd699)}}.neg{{color:light-dark(#b3261e,#ff9a90)}}</style>
<h1>Strategy results</h1><p>Paper results only: no real bets were placed. {N} contracts per bet, regular trading fees included.</p>
{''.join(sections)}<p>Strict: orders ahead of ours must fill first. Optimistic: any trade at our price counts. The rows are alternative versions of the same bets, so don't add them together.</p>
<h2>Profit by game, {os.path.basename(D)}</h2>{table(["Game"] + [n + ", " + r for n, r, _ in pick], per)}<p>Before the maker fee. Stuck means the second bet never filled.</p></html>"""
    out = os.path.join(D, "summary.html")
    with open(out, "w", encoding="utf-8") as f: f.write(page)
    print("\nStrict and optimistic are alternative versions of the same bets, so don't add the rows together.\nPage:", out)

if __name__ == "__main__": main()
