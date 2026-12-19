"""A whole older season BY THE SECOND, with REAL start times. Public, read-only, no keys, no orders. Cached and resumable.
Kalshi's older games have no start time, and games really start 10-20 minutes after the scheduled time anyway, so the real tip-off comes from
ESPN's public play-by-play (clock time of the first play). Both teams' markets are saved (rows and rows2, see second_fetch.py).
Usage: python season_fetch.py [KXNBAGAME]     the 2025-26 season into data/by_second_2025_26 (several hours)
       python season_fetch.py --tips          only real tip-offs for the recent games in past_games/by_second, into past_games/tips.json (used by backtest/engine.py)"""
import datetime as dt, glob, json, os, sys, threading
import second_fetch as SF
from common import get_json
HERE = os.path.dirname(os.path.abspath(__file__)); TIPS = os.path.join(SF.folder("past_games"), "tips.json")
ESPN = "https://site.api.espn.com/apis/site/v2/sports/"
# series: ESPN path, first and last day of the season, folder, ESPN team code -> Kalshi team code where they differ
SEASON = {"KXNBAGAME": ("basketball/nba/", "2025-10-21", "2026-06-30", "by_second_2025_26", {"GS": "GSW", "NO": "NOP", "NY": "NYK", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS"})}
MON = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
day = lambda ev: dt.date(2000 + int((s := ev.split("-")[1])[:2]), MON.index(s[2:5]) + 1, int(s[5:7]))     # KXNBAGAME-26DEC16CLEORL -> 2026-12-16 (US date)
_l, _board = threading.Lock(), {}
def board(series, d):
    """ESPN games of one US day: {both team codes: (ESPN id, scheduled unix time, 1 preseason / 2 regular / 3 playoffs)}"""
    path, _, _, _, fix = SEASON[series]
    with _l:
        if (series, d) not in _board:
            ev = (get_json(ESPN + path + "scoreboard", {"dates": d.strftime("%Y%m%d"), "limit": 100}, retries=6) or {}).get("events") or []
            _board[series, d] = {frozenset(fix.get(c["team"]["abbreviation"], c["team"]["abbreviation"]) for c in e["competitions"][0]["competitors"]): (e["id"], SF.iso(e["date"]), e["season"]["type"]) for e in ev}
        return _board[series, d]
def tip(series, ev, teams):
    """(real tip-off, scheduled time, season type, where the tip-off came from), or None if ESPN does not list the game"""
    x = board(series, day(ev)).get(frozenset(teams))
    if not x: return None
    plays = (get_json(ESPN + SEASON[series][0] + "summary", {"event": x[0]}, retries=6) or {}).get("plays") or []
    w = [SF.iso(p["wallclock"]) for p in plays[:10] if p.get("wallclock") and p.get("period", {}).get("number") == 1]
    if w and -300 <= min(w) - x[1] <= 5400: return int(min(w)), int(x[1]), x[2], "first play"
    return int(x[1]) + 720, int(x[1]), x[2], "scheduled + 12 min (no play clock)"
def recent_tips():
    T = {}
    if os.path.exists(TIPS):
        with open(TIPS) as fh: T = json.load(fh)
    for f in sorted(glob.glob(os.path.join(SF.OUT, "*.gz"))):
        ev = os.path.basename(f)[:-8]; s = ev.split("-")[0]; c = ev.split("-")[1][7:]
        if ev in T or s not in SEASON or len(c) != 6: continue
        try: x = tip(s, ev, (c[:3], c[3:]))
        except RuntimeError as e: print("ESPN refused, keeping the tip-offs so far; other games use the scheduled start:", e, flush=True); break
        if x: T[ev] = x
        else: print(ev, "not on ESPN", flush=True)
    with open(TIPS + ".tmp", "w") as fh: json.dump(T, fh)
    os.replace(TIPS + ".tmp", TIPS); d = sorted(x[0] - x[1] for x in T.values())
    print(len(T), "tip-offs;", sum(x[3] != "first play" for x in T.values()), "estimated; real start after schedule, minutes: median", d[len(d) // 2] // 60, "range", d[0] // 60, "to", d[-1] // 60)
if __name__ == "__main__":
    if "--tips" in sys.argv: recent_tips(); sys.exit()
    for series in sys.argv[1:] or ["KXNBAGAME"]:
        _, a, b, folder, _ = SEASON[series]; out = SF.folder("past_games", folder); ev = {}
        for path in ("/historical/markets", "/markets"):
            for m in SF.pages(path, "markets", {"series_ticker": series, "limit": 1000, "status": "settled" if path == "/markets" else None}):
                if a <= str(day(m["event_ticker"])) <= b: ev.setdefault(m["event_ticker"], {})[m["ticker"]] = m
        def save(k):
            ms = list(ev[k].values())
            if len(ms) != 2: return "not two markets"
            x = tip(series, k, [m["ticker"].rsplit("-", 1)[1] for m in ms])
            if not x: return "not on ESPN (all-star or exhibition)"
            if x[2] == 1: return "preseason"
            return SF.game(k, ms, both=True, start=x[0] - 900, out=out, tip=x[0], scheduled=x[1], season_type=x[2], tip_source=x[3])
        todo = [k for k in sorted(ev) if not os.path.exists(os.path.join(out, k + ".json.gz"))]
        print(series, a, "to", b, len(ev), "games listed,", len(todo), "to download", flush=True)
        print("done", series, SF.run({k: lambda k=k: save(k) for k in todo}), flush=True)
