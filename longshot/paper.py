"""Paper-trade 'bet against longshots' on live Polymarket US prices. Fake money only.
No login, no orders: reads the public gateway (https://gateway.polymarket.us).

  python3 paper.py scan      # log new simulated No buys on Yes priced 1-10c
  python3 paper.py settle    # mark resolved positions as won/lost
  python3 paper.py report    # summary of results so far

Buying No = selling Yes, so the No price we pay is 1 - (best Yes bid), i.e. we cross
the spread as a taker and pay the US taker fee on top.
"""
import csv, os, re, statistics, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import get_json, taker_fee_per_contract, THETA_DEFAULT

GW = "https://gateway.polymarket.us/v1"
HERE = os.path.dirname(os.path.abspath(__file__))
from common import folder
LOG = os.path.join(folder("longshot"), "positions.csv")
STAKE = 10.0            # fake dollars per bet
LO, HI = 0.01, 0.10     # Yes price band (mid)
MAX_SPREAD = 0.03       # skip markets with Yes spread wider than 3c
MAX_DAYS = 60           # only markets scheduled to end within 60 days (capital lock-up)
MAX_PER_EVENT = 1       # spread across unrelated events
FIELDS = ["opened_at", "slug", "event", "title", "end", "yes_bid", "yes_ask", "no_cost",
          "fee_per_contract", "contracts", "stake", "status", "settle_px", "pnl", "settled_at"]

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")

def load():
    if not os.path.exists(LOG): return []
    return list(csv.DictReader(open(LOG)))

def save(rows):
    with open(LOG, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS); w.writeheader(); w.writerows(rows)

def px(v):
    """Accept '0.95', 95 (cents) or {'value': '0.95'}."""
    if v is None or v == "": return None
    if isinstance(v, dict): v = v.get("value") or v.get("px")
    try: f = float(v)
    except Exception: return None
    return f / 100 if f > 1 else f

def first(d, *keys):
    for k in keys:
        if isinstance(d, dict) and d.get(k) not in (None, ""): return d[k]
    return None

def list_markets():
    out, off = [], 0
    while True:
        page = get_json(f"{GW}/markets", {"limit": 200, "offset": off, "active": "true", "closed": "false"})
        items = page.get("markets", page) if isinstance(page, dict) else page
        if not items: break
        out.extend(items); off += len(items)
        if len(items) < 200: break
        time.sleep(0.1)
    return out

def event_key(m):
    """Markets carry no event field, but slugs are <type>-<event>-<yyyy-mm-dd>[-<outcome>]."""
    g = re.match(r"[a-z0-9]+-(.+?-\d{4}-\d{2}-\d{2})", m["slug"])
    return g.group(1) if g else (m.get("question") or m["slug"])

def maybe_longshot(m):
    """Cheap pre-filter on the listing's own quotes; the live bbo call decides."""
    b, a = px(m.get("bestBidQuote")), px(m.get("bestAskQuote"))
    return bool(b and a and (a + b) / 2 <= HI + 0.05)

def bbo(slug):
    d = get_json(f"{GW}/markets/{slug}/bbo") or {}
    md = d.get("marketData", d)
    return px(first(md, "bestBid", "bidPx", "bid")), px(first(md, "bestAsk", "askPx", "offerPx", "ask"))

def safe_bbo(m):
    time.sleep(0.2)
    try: return bbo(m["slug"])
    except Exception as e:
        print("  bbo error", m["slug"], e); return None, None

def scan():
    rows = load()
    held = {r["slug"] for r in rows}
    per_event = {}
    for r in rows:
        if r["status"] == "open": per_event[r["event"]] = per_event.get(r["event"], 0) + 1
    mkts = list_markets()
    print(f"{len(mkts)} open Polymarket US markets")
    cands = [m for m in mkts if m.get("slug") and maybe_longshot(m)]
    with ThreadPoolExecutor(6) as ex: quotes = list(ex.map(safe_bbo, cands))
    live = [(m, b, a) for m, (b, a) in zip(cands, quotes) if b and a and LO <= (b + a) / 2 <= HI]
    sp = sorted(a - b for _, b, a in live)
    print(f"{len(cands)} candidates checked live; {len(sp)} have a Yes mid of 1-10c")
    if len(sp) > 3:
        print(f"Yes spread: median {100*statistics.median(sp):.2f}c, mean {100*statistics.mean(sp):.2f}c, "
              f"quartiles {100*sp[len(sp)//4]:.2f}-{100*sp[3*len(sp)//4]:.2f}c, "
              f"{sum(x <= MAX_SPREAD + 1e-9 for x in sp)} at or under {MAX_SPREAD*100:.0f}c")
    added = 0
    for m, bid, ask in live:
        slug = m["slug"]; ev = event_key(m)
        if not slug or slug in held or per_event.get(ev, 0) >= MAX_PER_EVENT: continue
        end = first(m, "endDate", "endTime", "closeTime", "expirationTime", "gameStartTime")
        if end:
            try:
                days = (datetime.fromisoformat(str(end).replace("Z", "+00:00")) - datetime.now(timezone.utc)).days
                if days > MAX_DAYS or days < 0: continue
            except ValueError: pass
        if ask - bid > MAX_SPREAD + 1e-9: continue
        no_cost = 1 - bid
        fee = taker_fee_per_contract(no_cost, THETA_DEFAULT)
        contracts = round(STAKE / (no_cost + fee), 2)
        rows.append({"opened_at": now(), "slug": slug, "event": ev, "title": " - ".join(x for x in (m.get("question"), m.get("title")) if x),
                     "end": end or "", "yes_bid": bid, "yes_ask": ask, "no_cost": round(no_cost, 4),
                     "fee_per_contract": round(fee, 5), "contracts": contracts, "stake": STAKE,
                     "status": "open", "settle_px": "", "pnl": "", "settled_at": ""})
        held.add(slug); per_event[ev] = per_event.get(ev, 0) + 1; added += 1
        print(f"  + No on '{rows[-1]['title']}' Yes {bid:.3f}/{ask:.3f} -> pay {no_cost:.3f} + fee {fee:.4f}")
    save(rows)
    print(f"Logged {added} new paper positions ({sum(r['status']=='open' for r in rows)} open).")

def settle():
    rows = load(); n = 0
    for r in rows:
        if r["status"] != "open": continue
        s = get_json(f"{GW}/markets/{r['slug']}/settlement")
        yes_px = px(first(s or {}, "settlement")) if s else None
        if yes_px is None:
            m = get_json(f"{GW}/market/slug/{r['slug']}") or {}
            m = m.get("market", m)
            if not m.get("closed"): continue
            yes_px = px(first(m, "settlementPx", "resolvedPx", "outcomePrice"))
            if yes_px is None: continue
        c, cost, fee = float(r["contracts"]), float(r["no_cost"]), float(r["fee_per_contract"])
        pnl = c * ((1 - yes_px) - cost - fee)
        r.update(status="won" if yes_px < 0.5 else "lost", settle_px=yes_px, pnl=round(pnl, 2), settled_at=now()); n += 1
        print(f"  {r['status']}: {r['title']}  pnl ${pnl:+.2f}")
    save(rows); print(f"Settled {n}.")

def report():
    rows = load()
    done = [r for r in rows if r["status"] in ("won", "lost")]
    op = [r for r in rows if r["status"] == "open"]
    print(f"Open: {len(op)}  (fake capital in play ${sum(float(r['stake']) for r in op):.0f})")
    if done:
        pnl = sum(float(r["pnl"]) for r in done); staked = sum(float(r["stake"]) for r in done)
        print(f"Settled: {len(done)}  won {sum(r['status']=='won' for r in done)}  lost {sum(r['status']=='lost' for r in done)}")
        print(f"P&L ${pnl:+.2f} on ${staked:.0f} staked ({100*pnl/staked:+.2f}%)")
        exp = sum(1 - float(r['no_cost']) for r in done) / len(done)
        print(f"Avg implied Yes chance {100*exp:.2f}% vs actual {100*sum(r['status']=='lost' for r in done)/len(done):.2f}%")

if __name__ == "__main__":
    {"scan": scan, "settle": settle, "report": report}[sys.argv[1] if len(sys.argv) > 1 else "report"]()
