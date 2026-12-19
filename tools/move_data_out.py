"""One-time move: take data, logs, results and keys out of the repo folder (old layout) into trader-bot-data,
so the repo folder holds only what is on GitHub. Moves, never deletes. Safe to run again.
Usage: python tools/move_data_out.py          (stop the scanner and any download first)"""
import os, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import REPO, DATA_ROOT
MOVES = [("hedge/data/by_second", "past_games/by_second"), ("hedge/data/by_second_2025_26", "past_games/by_second_2025_26"),
         ("hedge/data/nba_history", "past_games/nba_history_1min"), ("hedge/data/candles_1m", "past_games/candles_1m"),
         ("hedge/data/tips.json", "past_games/tips.json"), ("hedge/data/download_nba.log", "download_nba.log"),
         ("hedge/second_results.txt", "results/second_results.txt"), ("hedge/second_results_by_second_2025_26.txt", "results/second_results_by_second_2025_26.txt"),
         ("hedge/live/logs", "live_logs"), ("hedge/live/keys.env", "keys/keys.env"), ("hedge/live/kalshi_private_key.pem", "keys/kalshi_private_key.pem"),
         ("data", "longshot/backtest_cache"), ("positions.csv", "longshot/positions.csv")]
def merge(src, dst):
    if os.path.isdir(src):
        os.makedirs(dst, exist_ok=True)
        for n in os.listdir(src): merge(os.path.join(src, n), os.path.join(dst, n))
        try: os.rmdir(src)
        except OSError: pass
    elif os.path.exists(dst): print("  kept both, already there:", dst)
    else: os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.move(src, dst)
for a, b in MOVES:
    s = os.path.join(REPO, a)
    if os.path.exists(s): print("move", a, "->", os.path.join(DATA_ROOT, b)); merge(s, os.path.join(DATA_ROOT, b))
for p in sorted(os.path.join(REPO, "hedge", "data", n) for n in os.listdir(os.path.join(REPO, "hedge", "data"))) if os.path.isdir(os.path.join(REPO, "hedge", "data")) else []:
    print("move", p, "->", os.path.join(DATA_ROOT, "past_games")); merge(p, os.path.join(DATA_ROOT, "past_games", os.path.basename(p)))
for d in ("hedge/data", "hedge/live", "hedge"):
    for root, dirs, files in os.walk(os.path.join(REPO, d), topdown=False):
        if not files and not os.listdir(root): os.rmdir(root)
left = subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--ignored"], capture_output=True, text=True).stdout.split("\n")
left = [l for l in left if l.strip() and "__pycache__" not in l]
print("\nData folder:", DATA_ROOT)
print("Still in the repo folder but not on GitHub (check these by hand):" if left else "The repo folder now matches GitHub.")
for l in left: print("  " + l)
