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

## Plan
1. NBA first: per-second data for this season and 2025-26 (about 1,800 games). Pick rules on 2025-26, test them unchanged on this season.
2. Check survivors on NFL, NHL and college basketball, then paper-trade live.
3. Later: weather markets (compare with public forecasts). Soccer needs separate rules for draws.

## Fees
Kalshi taker 0.07·p·(1−p); maker about 0.0175·p·(1−p) on NBA, NHL, college basketball and tennis. Polymarket US theta 0.11 (app), 0.0695 (API).
