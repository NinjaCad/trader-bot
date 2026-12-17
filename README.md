# Prediction Market Trading

Research on Kalshi and Polymarket game markets. **Paper / observe-only:** nothing here logs in, holds keys or places
orders. Every request is a public, read-only one.

## Run the live NBA scanner on Windows

1. Install Python 3.11 or newer from https://www.python.org/downloads/ and tick **Add python.exe to PATH**.
2. Install Git from https://git-scm.com/download/win (or skip Git: on the GitHub page use Code > Download ZIP and unzip it).
3. Keep the PC awake while it runs: Settings > System > Power > Sleep = **Never** (on a laptop, plug it in and leave the lid open).
4. Open Command Prompt and run:

   ```
   git clone https://github.com/NinjaCad/Prediction-Market-Trading.git
   cd Prediction-Market-Trading\hedge\live
   start_windows.bat
   ```

**Required: API keys for the live feeds.** Prices come only from both sites' live feeds (instant updates), and both
sites only stream prices to accounts with an API key. In `hedge\live`, copy `keys.env.example` to `keys.env`, fill in your Kalshi and Polymarket US
keys (instructions inside), save the Kalshi private key file there as `kalshi_private_key.pem`, then run once:

```
pip install -r requirements.txt
```

`start_windows.bat` starts the feeds and the scanner (which finds the games and records trades, scores and results), and `python feed_report.py` shows what they caught.
`keys.env` and `.pem` files are never uploaded to GitHub. Never share them: they belong to your accounts.

Start it before the first tip-off (often 4 PM Pacific). It records that night's games in the background, then stops when all
of them settle or after 8 hours. Run it again each game night. If it gets interrupted, run it again and it continues.
Run it on one computer at a time: each computer keeps its own logs.

To stop early, run `stop_windows.bat`. To see results, during or after the games:

```
python report.py
python report.py 2026-12-16
```

The first line shows the latest night, the second a chosen one. No extra packages are needed.
On a Mac, use `./start.sh`, `./stop.sh` and `python3 report.py` instead.

## What each file does

Logs, downloaded data and result files are not in this repo; the scripts create them.

**`hedge/live/` - live scanner**
- `scanner.py` - finds tonight's NBA games on both sites and records Kalshi trades, scores and results
- `feeds.py` - live WebSocket order books from both sites (needs API keys in `keys.env`)
- `feed_report.py` - what the live feeds caught, timed to the millisecond
- `report.py` - was buying both teams ever under $1 after fees, and would resting limit orders have filled?
- `summary.py` (double-click `summary.bat`) - trades, money spent and paper profit for each strategy, per night and in total
- `start_windows.bat`, `stop_windows.bat`, `start.sh`, `stop.sh` - start and stop it in the background

**`hedge/` - backtests of buying both teams in one game**
- `hedge.py fetch`, then `hedge.py run` - main backtest. The download is large (over 1 GB) and can be resumed
- `tennis_fetch.py`, `tennis_match.py` - download tennis markets and match them between sites
- `round2.py` - shared simulation code; `part1_3.py` - halftime filter and limit orders; `part2.py` - tennis
- `rank.py` - which sports are most liquid
- `nba_history_fetch.py`, then `nba_history_test.py` - download past NBA games and paper-test strategies on last season and this season
- `hedge_round3.py` - liquidity plus blowout filter (needs `pip install -r requirements.txt`)
- `check.py` - data checks
- `hedge_original.py`, `hedge_fixed_data_original_sim.py` - older versions, kept for comparison

**Top folder - longshot test (buy No on 1-10c outcomes, $10 fake per bet)**
- `backtest.py fetch`, then `backtest.py run` - past resolved markets
- `paper.py scan`, `settle` or `report` - fake-money log of live Polymarket US markets
- `common.py` - shared download and fee code

Fees used by the longshot test: `theta x contracts x p x (1-p)`, theta = 0.11 for Polymarket US app/web traders under $10k of
30-day volume, 0.0695 for API orders (docs.polymarket.us/fees, checked 2026-12-14).
