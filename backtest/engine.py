"""Universal backtest engine. Write a strategy ONCE and run it on any data:
  live   = order books recorded over WebSocket by live/feeds.py (trader-bot-data/live_logs/<night>)
  second = public Kalshi trades grouped per second (fetch/second_fetch.py, fetch/season_fetch.py)
  minute = Kalshi 1-minute candles (fetch/nba_history_fetch.py, or downloaded on demand)
Every source answers the same three questions, so strategies never care where prices came from:
  S.asks(t0)          -> stream of (time, {team: asking price}) from t0 on
  S.buy(team, t)      -> (time, price) of a market buy placed at t (filled DELAY s later, worst price in that second), or None
  S.rest(team, t, L)  -> (time, price, bought_now) when a resting bid at L placed at t fills, or None
A strategy is a function (S, start_time, teams) -> list of legs (time, team, price, bought_now), or None for no bet.
Fake money only, Kalshi fees: 0.07*p*(1-p) buying now, 0.0175*p*(1-p) for a resting bid that fills. No orders, no keys."""
import bisect, collections, glob, gzip, json, os, random, sys
from datetime import datetime, timedelta, timezone
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE); sys.path[:0] = [HERE, REPO, os.path.join(REPO, "fetch")]
from common import get_json, LIVE_LOGS, PAST, RESULTS, folder
import second_fetch as SF
N, DELAY, WAIT = 100, 2, 60        # contracts per bet (for dollar figures), seconds before a market order fills, max wait for a fill
BOTH = "--one-market" not in sys.argv
taker, maker = (lambda p: .07 * p * (1 - p)), (lambda p: .0175 * p * (1 - p))
SPORT = {"KXNBAGAME": "NBA", "KXWNBAGAME": "WNBA", "KXNFLGAME": "NFL", "KXNHLGAME": "NHL", "KXMLBGAME": "MLB", "KXNCAAFGAME": "College football",
         "KXNCAAMBGAME": "Men's college basketball", "KXATPMATCH": "ATP tennis", "KXWTAMATCH": "WTA tennis", "KXATPCHALLENGERMATCH": "ATP Challenger", "KXWTACHALLENGERMATCH": "WTA Challenger"}

import bisect, contextlib, gzip, io, json, os, runpy, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.dirname(HERE)]
from common import get_json
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "fetch")); import second_fetch as SF
from common import LIVE_LOGS, folder
NIGHT = next((a for a in sys.argv[1:] if not a.startswith("-")), None) or "2026-12-16-corrected"
N, DELAY, WAIT = 100, 2, 60
BOTH = "--one-market" not in sys.argv
taker, maker = (lambda p: .07 * p * (1 - p)), (lambda p: .0175 * p * (1 - p))

class Live:
    """fl, ep, by and place() come from live/report.py, so the resting-bid rule is exactly the nightly report's strict rule."""
    def __init__(s, R, g):
        s.R, s.g = R, g; fl, ep = R["fl"], R["ep"]; s.q = {t: [] for t in R["games"][g]["teams"]}; s.ev = []
        for r in R["by"][g]:
            t = ep(r["ts"]); a = {r[x + "_team"]: fl(r[x + "_k_ask"]) for x in "AB"}; s.ev.append((t, a))
            for x in "AB":
                if a[r[x + "_team"]] and float(r[x + "_k_asksz"] or 0) >= N: s.q[r[x + "_team"]].append((t, a[r[x + "_team"]]))
    def asks(s, t0): return (e for e in s.ev if e[0] >= t0)
    def buy(s, team, t):
        q = s.q[team]; i = bisect.bisect_left(q, (t + DELAY, 0)); return q[i] if i < len(q) and q[i][0] <= t + DELAY + WAIT else None
    def rest(s, team, t, L):
        f = s.R["place"](s.g, team, t, L, True); return (f[0], f[1], f[2]) if f[0] else None

class Second:
    def __init__(s, g, teams, path=None):
        with gzip.open(path or os.path.join(SF.OUT, g + ".json.gz"), "rt") as fh: d = json.load(fh)
        y = d["ticker"].rsplit("-", 1)[1]; n = next(t for t in teams if t != y); s.q = {y: [], n: []}; s.low = {y: [], n: []}; s.ev = []; last = {}; s.start = d["start"]
        both = BOTH and "rows2" in d                                          # rows2 = the other team's own market, if it was downloaded
        for t, (al, ah, a, bl, bh, b, _), y, n in sorted([(r[0], r[1:], y, n) for r in d["rows"]] + ([(r[0], r[1:], n, y) for r in d["rows2"]] if both else []), key=lambda r: r[0]):
            for team, pay, worst, cheapest in ((y, a, ah, al), (n, None if b is None else 1 - b, None if b is None else 1 - bl, None if b is None else 1 - bh)):      # Yes buyers pay the ask; No buyers hit the bid and pay 1 - price
                if pay is None: continue
                last[team] = round(pay, 4); s.q[team].append((t, round(worst, 4))); s.low[team].append((t, round(cheapest, 4)))     # bought that cheap: the ask was there
                s.low[n if team == y else y].append((t, round(1 - worst, 4)))                                                   # the other side was sold at 1 - this
            s.ev.append((t, dict(last)))
        for v in s.low.values(): v.sort()
    def asks(s, t0): return (e for e in s.ev if e[0] >= t0)
    def buy(s, team, t): q = s.q[team]; i = bisect.bisect_left(q, (t + DELAY, 0)); return q[i] if i < len(q) and q[i][0] <= t + DELAY + WAIT else None
    def rest(s, team, t, L):
        now = next((e[1].get(team) for e in s.ev if e[0] >= t and e[1].get(team)), None)
        if now and now <= L + 1e-9: e = s.buy(team, t); return (e[0], min(e[1], L), True) if e else None
        return next(((u, L, False) for u, p in s.low[team] if u > t and p < L - 1e-9), None)

class Minute:
    def __init__(s, g, tickers=None, start=None, end=None, prebuilt=None):
        if prebuilt is not None: s.c = prebuilt; s.ends = sorted(set().union(*s.c.values())); return
        s.c = {}; d = folder("past_games", "candles_1m"); f = os.path.join(d, g + ".json")
        if os.path.exists(f):
            with open(f) as fh: raw = json.load(fh)
        else:
            raw = {t: (get_json(f"{SF.K}/series/{g.split('-')[0]}/markets/{k}/candlesticks", dict(start_ts=int(start - 1800), end_ts=int(end) + 60, period_interval=1), retries=8) or {}).get("candlesticks") or [] for t, k in tickers.items()}
            with open(f, "w") as fh: json.dump(raw, fh)
        px = lambda c, k: p if (p := float(c["yes_ask"].get(k + "_dollars") or 0)) > 0 else None
        for t, cs in raw.items(): s.c[t] = {c["end_period_ts"]: (px(c, "open"), px(c, "low"), px(c, "close")) for c in cs}
        s.ends = sorted(set().union(*s.c.values()))
    def asks(s, t0): return ((e, {t: c[e][2] for t, c in s.c.items() if e in c}) for e in s.ends if e >= t0)
    def buy(s, team, t):
        e = next((e for e in s.ends if e > t and e in s.c[team]), None); return (e, s.c[team][e][0]) if e and s.c[team][e][0] else None
    def rest(s, team, t, L):
        e = s.buy(team, t)
        if e and e[1] <= L + 1e-9: return e[0], e[1], True
        return next(((e, L, False) for e in s.ends if e > t and e in s.c[team] and s.c[team][e][1] and s.c[team][e][1] < L - 1e-9), None)

def settle(legs, win):
    """legs: (time, team, price, bought now?). Per-contract cost and profit."""
    c = sum(p + (taker if k else maker)(p) for _, _, p, k in legs); return dict(legs=legs, cost=c, pnl=sum(t == win for _, t, _, _ in legs) - c)
def first_leg(S, t0, L):
    for t, a in S.asks(t0):
        c = [(p, x) for x, p in a.items() if p and p <= .5]
        if c: x = min(c)[1]; f = S.rest(x, t, L); return x, f
    return None, None
def hedge(L):
    def run(S, t0, teams):
        x, f = first_leg(S, t0, L)
        if not f: return None
        y = next(t for t in teams if t != x); s = S.rest(y, f[0], L); return [(f[0], x, f[1], f[2])] + ([(s[0], y, s[1], s[2])] if s else [])
    return run
def lock(S, t0, teams, keep=.01):
    x, f = first_leg(S, t0, .47)
    if not f: return None
    y = next(t for t in teams if t != x); one = (f[0], x, f[1], f[2]); spent = f[1] + (taker if f[2] else maker)(f[1]); good = lambda p: spent + p + taker(p) <= 1 - keep
    for t, a in S.asks(f[0] + .001):
        if a.get(y) and good(a[y]):
            e = S.buy(y, t)
            if e and good(e[1]): return [one, (e[0], y, e[1], True)]
    return [one]
def at_tip(T):
    def run(S, t0, teams):
        for t, a in S.asks(t0):
            if all(a.get(x) for x in teams):
                x = max(teams, key=a.get)
                if not T <= a[x] < 1: return None
                e = S.buy(x, t); return [(e[0], x, e[1], True)] if e and e[1] < 1 else None
    return run
def reaches(T):
    def run(S, t0, teams):
        for t, a in S.asks(t0):
            x = max(teams, key=lambda k: a.get(k) or 0)
            if T <= (a.get(x) or 0) < 1: e = S.buy(x, t); return [(e[0], x, e[1], True)] if e and e[1] < 1 else None
    return run

# ---------- more strategies (all source-independent) ----------
def dip(fav, low):
    """the pre-game favorite (priced >= fav at the start) falls to `low` or less: buy it"""
    def run(S, t0, teams):
        x = None
        for t, a in S.asks(t0):
            if x is None:
                if not all(a.get(k) for k in teams): continue
                x = max(teams, key=a.get)
                if a[x] < fav: return None
            elif a.get(x) and a[x] <= low: e = S.buy(x, t); return [(e[0], x, e[1], True)] if e and e[1] < 1 else None
    return run
def crash(drop, secs=120):
    """buy a team right after its price fell `drop` within `secs`, while still 15-85c"""
    def run(S, t0, teams):
        w = {k: collections.deque() for k in teams}
        for t, a in S.asks(t0):
            for k in teams:
                p = a.get(k)
                if not p: continue
                d = w[k]; d.append((t, p))
                while d[0][0] < t - secs: d.popleft()
                if max(x for _, x in d) - p >= drop - 1e-9 and .15 <= p <= .85: e = S.buy(k, t); return [(e[0], k, e[1], True)] if e and e[1] < 1 else None
    return run

# name -> strategy. Add a line here and every source, sport and season can test it.
STRATEGIES = {
    "hedge_47": ("Two-sided hedge, both bets at 47c or less", hedge(.47)),
    "hedge_48": ("Two-sided hedge, both bets at 48c or less", hedge(.48)),
    "lock_1c": ("Buy one side, then the other once 1c profit is locked", lock),
    "fav_tip_85": ("Big favorite 85c+ at tip-off, hold", at_tip(.85)),
    "fav_reach_80": ("Favorite first reaches 80c, hold", reaches(.80)),
    "fav_reach_90": ("Favorite first reaches 90c, hold", reaches(.90)),
    "fav_reach_95": ("Favorite first reaches 95c, hold", reaches(.95)),
    "dip_70_40": ("Pre-game favorite 70c+ drops to 40c, buy it", dip(.70, .40)),
    "crash_15": ("Buy a team right after a 15c fall in 2 minutes", crash(.15)),
}

# ---------- loading games ----------
def _teams_from_event(ev, yes):
    code = ev.split("-")[1][7:]                 # KXNBAGAME-26DEC16CLEORL -> CLEORL
    other = code[len(yes):] if code.startswith(yes) else code[:-len(yes)] if code.endswith(yes) else "OTHER"
    return [yes, other or "OTHER"]
def load_second(sub="by_second", series=None):
    """games saved by fetch/second_fetch.py or fetch/season_fetch.py in trader-bot-data/past_games/<sub>"""
    tips = {}; f = os.path.join(PAST, "tips.json")
    if os.path.exists(f):
        with open(f) as fh: tips = json.load(fh)
    for p in sorted(glob.glob(os.path.join(PAST, sub, (series or "") + "*.json.gz"))):
        with gzip.open(p, "rt") as fh: d = json.load(fh)
        if len(d["rows"]) < 300: continue
        y = d["ticker"].rsplit("-", 1)[1]; teams = _teams_from_event(d["event"], y)
        tip = d.get("tip") or tips.get(d["event"], [None])[0]
        yield dict(id=d["event"], series=d["event"].split("-")[0], teams=teams, win=y if d["yes_won"] else teams[1],
                   start=tip or d["start"], real_tip=bool(tip), src=Second(d["event"], teams, p))
def load_minute(sub="nba_history_1min", series=None):
    """games saved by fetch/nba_history_fetch.py: rows = [end of minute, team A bid o/h/l/c, team A ask o/h/l/c, volume]"""
    F = lambda x: None if x is None else float(x)
    for p in sorted(glob.glob(os.path.join(PAST, sub, (series or "") + "*.json"))):
        with open(p) as fh: g = json.load(fh)
        c = {g["a"]: {}, g["b"]: {}}
        for r in g["rows"]:
            bo, bh, bl, bc, ao, ah, al, ac = (F(x) for x in r[1:9])
            if None in (bo, bh, bc, ao, al, ac) or ac <= 0 or bc >= 1: continue
            c[g["a"]][r[0]] = (ao, al, ac); c[g["b"]][r[0]] = (1 - bo, 1 - bh, 1 - bc)     # B's ask = 1 - A's bid
        yield dict(id=g["e"], series=g["e"].split("-")[0], teams=[g["a"], g["b"]], win=g["a"] if g["a_won"] else g["b"],
                   start=g["start"], real_tip=False, src=Minute(g["e"], prebuilt=c))
def load_live(night):
    """one recorded night: live/report.py parses the logs, so fills follow the nightly report's strict rule"""
    import contextlib, io, runpy
    argv = sys.argv; sys.argv = ["report.py", os.path.join(LIVE_LOGS, night)]
    try:
        with contextlib.redirect_stdout(io.StringIO()): R = runpy.run_path(os.path.join(REPO, "live", "report.py"))
    finally: sys.argv = argv
    for g in R["res"]:
        x = R["games"][g]
        yield dict(id=g, series=g.split("-")[0], teams=x["teams"], win=R["res"][g]["winner"], start=R["tip"].get(g, x["start"]),
                   real_tip=g in R["tip"], src=Live(R, g))
def load(source, sub=None, series=None):
    if source == "second": return list(load_second(sub or "by_second", series))
    if source == "minute": return list(load_minute(sub or "nba_history_1min", series))
    if source == "live": return list(load_live(sub or "2026-12-16-corrected"))
    raise SystemExit("source must be second, minute or live")

# ---------- running and scoring ----------
def day(t): return (datetime.fromtimestamp(t, timezone.utc) - timedelta(hours=8)).date().isoformat()     # US Pacific game day
def run(games, names=None):
    """{strategy: [bet, ...]}; each bet has game, day, legs, cost and profit per contract"""
    out = {}
    for k in names or STRATEGIES:
        f = STRATEGIES[k][1]; bets = []
        for g in games:
            legs = f(g["src"], g["start"], g["teams"])
            if legs: b = settle(legs, g["win"]); b.update(game=g["id"], day=day(g["start"])); bets.append(b)
        out[k] = bets
    return out
def ret(bets):
    c = sum(b["cost"] for b in bets); return 100 * sum(b["pnl"] for b in bets) / c if c else None
def score(bets, split=.6, boots=2000):
    """summary of one strategy: return, a 95% range (bootstrap), and PICK (earlier days) vs TEST (later days) to catch luck"""
    if not bets: return dict(bets=0)
    days = sorted({b["day"] for b in bets}); cut = days[min(len(days) - 1, round(split * len(days)))]
    rng = random.Random(1); rs = sorted(ret([rng.choice(bets) for _ in bets]) or 0 for _ in range(boots))
    return dict(bets=len(bets), both_sides=sum(len(b["legs"]) == 2 for b in bets), won=sum(b["pnl"] > 0 for b in bets),
                avg_price_c=round(100 * sum(b["legs"][0][2] for b in bets) / len(bets), 1), spent=round(N * sum(b["cost"] for b in bets), 2),
                profit=round(N * sum(b["pnl"] for b in bets), 2), ret=round(ret(bets), 2), lo=round(rs[int(.025 * boots)], 2), hi=round(rs[int(.975 * boots)], 2),
                pick=round(ret([b for b in bets if b["day"] < cut]) or 0, 2), test=round(ret([b for b in bets if b["day"] >= cut]) or 0, 2), first_day=days[0], last_day=days[-1], cut=cut)
def verdict(s):
    if not s.get("bets"): return "no bets"
    if s["bets"] < 100: return "too few bets"
    if s["lo"] > 0 and s["pick"] > 0 and s["test"] > 0: return "works so far"
    if s["hi"] < 0: return "loses"
    return "unproven"
