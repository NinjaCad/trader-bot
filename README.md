# trader-bot

Research on Kalshi and Polymarket game markets. **Paper testing only:** nothing here places orders. Downloads use public,
read-only data. The live feeds need API keys only to *watch* prices.

Website (results and progress): https://ninjacad.github.io/trader-bot/

## Folders

Two folders side by side. The repo folder holds only what is on GitHub. Everything else goes in `trader-bot-data`,
which the scripts create next to the repo (change it with the `TRADER_DATA` setting).

```
trader-bot/                  this repo, same on every computer
  common.py                  folder locations, downloads, fees
  backtest/                  universal backtest: engine.py (strategies + sources), run.py, compare_sources.py
  fetch/                     downloaders for past games (download_nba.bat runs them all)
  live/                      live scanner and WebSocket feeds (start_windows.bat / start.sh)
  longshot/                  Polymarket long-shot test and practice bets
  tools/                     site_progress.py (website numbers), move_data_out.py (one-time move to the new layout)
  docs/                      website (index.html + data/), CONTEXT.md, STRATEGIES.md, SPORTS_TO_DOWNLOAD.md
trader-bot-data/             this computer only, never on GitHub
  keys/                      keys.env and kalshi_private_key.pem
  past_games/                by_second/, by_second_2025_26/, nba_history_1min/, candles_1m/, tips.json
  live_logs/                 one folder per recorded night
  results/                   backtest output
  longshot/                  long-shot cache and positions.csv
```

## Setup (Windows)

1. Install Python 3.11+ (tick **Add python.exe to PATH**) and Git.
2. `git clone https://github.com/NinjaCad/trader-bot.git`, then `cd trader-bot` and `pip install -r requirements.txt`.
3. For the live feeds: copy `live\keys.env.example` to `..\trader-bot-data\keys\keys.env`, fill it in, and put the Kalshi
   key file next to it as `kalshi_private_key.pem`. Never share these files.

## Everyday use

| What | Command |
|---|---|
| Record tonight's games | `live\start_windows.bat` (stop: `live\stop_windows.bat`) |
| Night report / summary | `python live\report.py` / `live\summary.bat` |
| Download past NBA games | `fetch\download_nba.bat` |
| List strategies | `python backtest\run.py --list` |
| Backtest any data | `python backtest\run.py --source second --folder by_second --series KXNBAGAME` |
| Backtest a live night | `python backtest\run.py --source live --folder 2026-12-16-corrected` |
| Live vs past check | `python backtest\compare_sources.py 2026-12-16-corrected` |
| Update the website | `python tools\site_progress.py`, then commit and push `docs/data` |

On a Mac use `python3` and `live/start.sh`.

## Adding a strategy

Write one function in `backtest/engine.py` and add it to `STRATEGIES`. It then runs on every source (live recordings,
per-second trades, 1-minute candles), every sport and every season, and its result appears on the website.

## Fees

Kalshi taker 0.07·p·(1−p), maker about 0.0175·p·(1−p) on NBA, NHL, college basketball and tennis.
Polymarket US: theta·p·(1−p), theta 0.11 (app, under $10k/month), 0.0695 (API).
