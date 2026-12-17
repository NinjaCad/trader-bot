# Project context (read this first)

Paper testing only. No real orders. Keys (keys.env, .pem), logs and data are never pushed.

## Where things run
- **PC (Julian3):** all downloads, live scanner and feeds, and tests. Repo folder `trader-bot`. Pull with `git -c http.sslBackend=schannel pull`.
- **Mac:** viewing only. Old backtest results live in `~/claude/prediction-market-trading-backup-2026-12-16` (only copy, not on GitHub).
- **GitHub:** NinjaCad/trader-bot. All code goes here.

## What we know (Dec 17, 2026)
- Full results and reasons: `docs/STRATEGIES.md`. Download order: `docs/SPORTS_TO_DOWNLOAD.md`.
- The two-sided 47.6c hedge loses on past data (−4.3% on 1,860 games; about −$3–4 per game on 1,871 NBA games). One live night was about break-even with strict fills.
- Big favorite is the only idea positive in both past and live data, but unproven. It needs about 1,800 bets for a 2c edge.
- 1-minute candles match real trades but hide about 2c of movement per minute (5c+ in 23% of minutes). They are fine for favorite rules and not reliable for 1c locks or buying sharp drops. Use per-second data (`hedge/second_fetch.py`) for those.
- Kalshi history for game markets starts around April or May 2025. Older games lack start times in Kalshi data.

- Live vs past on the same 13 games (Dec 16): by-the-second data matched live win/loss in 79 of 80 bets; candles in 73 of 74, but missed 6 bets. Favorites won all 13 games that night, so this shows the data agrees, not that a strategy works.
- By-the-second data needs both teams' markets (`--both`), or bets go missing. It cannot see the queue ahead of a limit order.
- Games really start 0 to 17 minutes after the scheduled time (median 10). Use the real tip-off from ESPN (`season_fetch.py`), which matched our live recording within 20 seconds.
- Kalshi trades older than about two months are only at `/historical/trades`.
- Early look, 210 NBA games since Nov 10 (mostly one market per game, so provisional): favorite first reaches 80c, hold: -2.2%; 90c: +0.3%; 95c: +2.6%.

## Where we stopped (Dec 17, 2026; next session Friday Dec 18)
- Running on the PC without Claude: `hedge/download_nba.bat`. Log: `hedge/data/download_nba.log`. If it stopped, double-click it again.
- Next: check the log ends with "finished", read `hedge/second_results.txt`, then pick rules on 2025-26.
- Raw Dec 16 live logs (about 11 GB, only copy) are still on the PC; ask before deleting.
- The dropped hedge, halftime and tennis scripts were removed; get them back from Git commit 901cb59.

## Plan
1. NBA first: per-second data for this season and 2025-26 (about 1,800 games). Pick rules on 2025-26, test them unchanged on this season.
2. Check survivors on NFL, NHL and college basketball, then paper-trade live.
3. Later: weather markets (compare with public forecasts). Soccer needs separate rules for draws.

## Fees
Kalshi taker 0.07·p·(1−p); maker about 0.0175·p·(1−p) on NBA, NHL, college basketball and tennis. Polymarket US theta 0.11 (app), 0.0695 (API).
