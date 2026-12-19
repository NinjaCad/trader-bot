"""Shared helpers: folder locations, HTTP with retries, fee model. Stdlib only."""
import json, os, ssl, time, urllib.request, urllib.parse, urllib.error

UA = "trader-bot-research/0.2"

# Code lives in this repo. Everything that is NOT code (downloads, live recordings, results, API keys) lives in a
# separate sibling folder, trader-bot-data, so the repo folder stays identical to GitHub. Override with TRADER_DATA.
REPO = os.path.dirname(os.path.abspath(__file__))
DATA_ROOT = os.environ.get("TRADER_DATA") or os.path.join(os.path.dirname(REPO), "trader-bot-data")
PAST = os.path.join(DATA_ROOT, "past_games")        # downloaded history: by_second*/, nba_history_1min/, candles_1m/, tips.json
LIVE_LOGS = os.path.join(DATA_ROOT, "live_logs")    # one folder per night recorded by live/scanner.py + live/feeds.py
RESULTS = os.path.join(DATA_ROOT, "results")        # backtest output (text and JSON)
KEYS_DIR = os.path.join(DATA_ROOT, "keys")          # keys.env and the Kalshi .pem; never on GitHub
LONGSHOT = os.path.join(DATA_ROOT, "longshot")      # Polymarket long-shot backtest cache and practice bets

def folder(*parts):
    """Path inside DATA_ROOT, created if missing."""
    d = os.path.join(DATA_ROOT, *parts); os.makedirs(d, exist_ok=True); return d

# python.org builds on macOS ship without CA certs; fall back to the system bundle.
# Certificate verification stays ON.
CTX = ssl.create_default_context()
if not CTX.get_ca_certs() and os.path.exists("/etc/ssl/cert.pem"):
    CTX.load_verify_locations("/etc/ssl/cert.pem")

def get_json(url, params=None, retries=4, timeout=30):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 404:
                return None
            time.sleep(1.5 * (i + 1) * (3 if e.code == 429 else 1))
        except Exception as e:  # network hiccup
            last = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"GET failed {url}: {last}")

# Polymarket US taker fee: fee = THETA * contracts * p * (1 - p), p = trade price in dollars.
# https://docs.polymarket.us/fees (checked 2026-12-14):
#   app/web, < $10k 30-day taker volume: 0.11 (also the live per-market feeCoefficient)
#   API orders: 0.0695, with 70% of the fee rebated through 2026-12-31
# CFTC filing PMX-2026-63 lists 0.117 for the lowest tier, so we also test the worse case.
# Maker (resting limit) orders pay no fee.
THETA_DEFAULT = 0.11
THETA_API = 0.0695
THETA_WORST = 0.117

def taker_fee_per_contract(price, theta=THETA_DEFAULT):
    return theta * price * (1 - price)
