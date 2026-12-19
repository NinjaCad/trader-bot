# Project context (read this first)

Paper testing only. No real orders. Keys, logs and data are never pushed. The repo is public.

## Rules from Caedmon
- Always push new code to GitHub.
- Never keep unnecessary files: no old versions on the Mac, PC or GitHub. Git history is the only archive.
- Keep folders neat and specific (see README "Folders").
- The Mac clone and GitHub hold the same files. The Mac is for viewing only.
- The PC does all downloads, live recording and tests. It has two folders: `trader-bot` (GitHub) and `trader-bot-data` (PC only).
- Keep all past-game data and the Dec 16 live recordings.
- The website (docs/index.html, GitHub Pages) shows progress. Footer: "© 2026 Caedmon Julian. All rights reserved." with a GitHub link.

## Where things are
- PC (Julian3): `C:\Users\Caedmon\Desktop\Caedmon\Github repositories\trader-bot` and `...\trader-bot-data`. Pull with `git -c http.sslBackend=schannel pull`.
- Mac: `~/Caedmon/Github repositories/trader-bot` (clone only).
- GitHub: NinjaCad/trader-bot. Website: https://ninjacad.github.io/trader-bot/ (Settings > Pages > main, /docs).

## Data kinds
- 1-minute bars: older tests (nba_history_1min, candles_1m). Fine for favorite rules; not for 1c locks or sharp drops.
- By the second: every public Kalshi trade (by_second, by_second_2025_26). Matched live win/loss in 79 of 80 bets on Dec 16.
- Live: WebSocket order books from both sites, to the millisecond (live_logs). One night so far: Dec 16, 13 NBA games.

## What we know (Dec 19, 2026)
- Full results and reasons: `docs/STRATEGIES.md` and the website.
- The two-sided 47.6c hedge loses on past data (−4.3% on 1,860 games; about −$3 to −$4 per game on 1,871 NBA games).
- 2025-26 NBA season by the second (1,314 games, real tip-offs): 47c hedge −3.9%, 48c hedge −4.2%, 1c lock −4.6%; all three lose.
- Favorites: unproven. Same season: reach 80c −1.6%, 90c −1.5%, 95c −0.4%. Last 37 days (257 games): −4.5%, −1.2%, +1.9%. A 2c edge needs about 1,800 bets.
- ESPN started refusing our downloader (403) on Dec 18, so 15 games from Dec 17-18 use the scheduled start, not the real tip-off.
- Games really start 0 to 17 minutes after the scheduled time (median 10); use ESPN tip-offs (`fetch/season_fetch.py --tips`).
- Kalshi history for game markets starts around April–May 2025. Trades older than about two months are at `/historical/trades`.
- By-the-second data needs both teams' markets (`--both`). It cannot see the queue ahead of a limit order.

## Plan
1. NBA first: pick rules on 2025-26 with `backtest/run.py`, then test them unchanged on this season.
2. Check survivors on NFL, NHL and college basketball (`docs/SPORTS_TO_DOWNLOAD.md`), then paper-trade live.
3. Later: weather markets. Soccer needs separate rules for draws.

## Fees
Kalshi taker 0.07·p·(1−p); maker about 0.0175·p·(1−p) on NBA, NHL, college basketball and tennis. Polymarket US theta 0.11 (app), 0.0695 (API).
