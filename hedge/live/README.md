# Live watch-only scanner (no orders, logins or keys)
Run these from this folder.

| | Windows | Mac |
|---|---|---|
| Start / resume | `start_windows.bat` | `./start.sh` |
| Stop early | `stop_windows.bat` | `./stop.sh` |
| Report (any time) | `python report.py` | `python3 report.py` |
| Live-feed report | `python feed_report.py` | `python3 feed_report.py` |

Live feeds start automatically when `keys.env` exists (copy `keys.env.example`; `pip install -r ../../requirements.txt` once). They stop when the scanner stops. Log: `logs/feeds.log`.

Extra start options: `--date 2026-12-16 --hours 8`. Report for one night: `python report.py 2026-12-16`.
Logs: `logs/<date>/`; running log `logs/scanner.log`. Stops itself when all games settle or after 8 hours.

Rules checked 2026-12-15: both sites count overtime. Polymarket US says so in the market text ("Overtime is included if played");
Kalshi says so in its contract terms (BASKETBALLGAMEWIN.pdf: unless specified otherwise, regulation plus overtime). Full texts: `logs/<date>/games.json`.
Both use a 48-hour postponement window; after that each settles at its own "fair" price, which may differ.
Polymarket US /book and /bbo answers are cached by its CDN for up to 30s; the scanner adds a changing query value to get current books.
