"""Can we trust past data? The same strategies on the same recorded night, seen three ways (fake money, Kalshi only, no orders):
live (recorded order books), second (public trades per second) and minute (Kalshi 1-minute candles). Strategies come from engine.py.
Usage: python compare_sources.py [NIGHT_FOLDER] [--one-market]   (default night 2026-12-16-corrected). Missing past data is downloaded
and cached in trader-bot-data/past_games."""
import contextlib, io, os, runpy, sys
from engine import *
NIGHT = next((a for a in sys.argv[1:] if not a.startswith("-")), None) or "2026-12-16-corrected"
RULES = [(v[0], v[1]) for k, v in STRATEGIES.items() if k in ("hedge_47", "hedge_48", "fav_tip_85", "fav_reach_80", "fav_reach_90", "fav_reach_95", "lock_1c")]

if __name__ == "__main__":
    sys.argv = ["report.py", os.path.join(LIVE_LOGS, NIGHT)]; buf = io.StringIO()
    with contextlib.redirect_stdout(buf): R = runpy.run_path(os.path.join(os.path.dirname(HERE), "live", "report.py"))
    G = {}; ev = {}
    for g in R["res"]:
        x = R["games"][g]; ms = (get_json(SF.K + "/markets", {"event_ticker": g}) or {}).get("markets") or []
        r = SF.game(g, ms, both=BOTH)
        if r != "cached": print("downloaded trades", g, r, flush=True)
        end = max(SF.iso(m["close_time"]) for m in ms); tip = R["tip"].get(g, x["start"])
        G[g] = dict(teams=x["teams"], win=R["res"][g]["winner"], tip=tip, sched=x["start"], src=dict(live=Live(R, g), second=Second(g, x["teams"]), minute=Minute(g, x["tickers"], x["start"], end)))
    print(f"{len(G)} games on {NIGHT}. Real tip-off came {min(v['tip'] - v['sched'] for v in G.values()) / 60:.0f}-{max(v['tip'] - v['sched'] for v in G.values()) / 60:.0f} minutes after the scheduled time.")
    def table(when, names):
        A = {(n, s): {g: settle(l, v["win"]) for g, v in G.items() if (l := f(v["src"][s], v[when], v["teams"]))} for n, f in RULES for s in names}
        for n, _ in RULES:
            L = A.get((n, "live"), {}); print("\n" + n)
            for s in names:
                B = A[n, s]; c = sum(x["cost"] for x in B.values()); p = sum(x["pnl"] for x in B.values()); both = [g for g in B if g in L]
                print(f"  {s:7s}{len(B):3d} bets, {sum(len(x['legs']) == 2 for x in B.values()):2d} with both sides, won {sum(x['pnl'] > 0 for x in B.values()):2d}, spent ${c * N:8.2f}, profit {p * N:+8.2f}, return {100 * p / c if c else 0:+6.1f}%"
                      + ("" if s == "live" else f" | same win/loss as live in {sum((B[g]['pnl'] > 0) == (L[g]['pnl'] > 0) for g in both)} of {len(both)} games bet in both; only live bet {len(L.keys() - B.keys())}, only {s} bet {len(B.keys() - L.keys())}"))
        return A
    print("\n===== Starting at the REAL tip-off in all three ====="); A = table("tip", ("live", "second", "minute"))
    print("\n----- game by game where a past source gave a different result from live (or a price 3c+ away) -----")
    show = lambda g, x: "no bet" if not x else " + ".join(f"{t} {p * 100:.0f}c at {(u - G[g]['tip']) / 60:.0f}min" for u, t, p, _ in x["legs"]) + f" = {x['pnl'] * N:+.0f}"
    for n, _ in RULES:
        for g in G:
            l = A[n, "live"].get(g)
            for s in ("second", "minute"):
                x = A[n, s].get(g)
                if bool(l) != bool(x) or l and ((l["pnl"] > 0) != (x["pnl"] > 0) or l["legs"][0][1] != x["legs"][0][1] or abs(l["cost"] - x["cost"]) >= .03): print(f"  {n:34s}{g[10:]:15s}live: {show(g, l)}  |  {s}: {show(g, x)}")
    print("\n===== Starting at the SCHEDULED time (all that past data knows) ====="); table("sched", ("live", "second", "minute"))
