@echo off
rem Downloads NBA trades by the second: last 37 days, then the 2025-26 season. Public data, no keys, no orders.
rem Safe to close and double-click again: finished games are kept. Progress: hedge\data\download_nba.log
cd /d "%~dp0"
if not exist data mkdir data
echo started %date% %time% >> data\download_nba.log
python -u second_fetch.py KXNBAGAME --both >> data\download_nba.log 2>&1
python -u season_fetch.py --tips >> data\download_nba.log 2>&1
python -u second_test.py >> data\download_nba.log 2>&1
python -u season_fetch.py KXNBAGAME >> data\download_nba.log 2>&1
echo finished %date% %time% >> data\download_nba.log
