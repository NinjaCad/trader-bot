@echo off
rem Downloads NBA trades by the second: last 37 days, then the 2025-26 season, then runs the universal backtest.
rem Public data, no keys, no orders. Safe to close and double-click again: finished games are kept.
cd /d "%~dp0"
for /f "delims=" %%d in ('python -c "import sys; sys.path.insert(0, r'%~dp0..'); import common; print(common.DATA_ROOT)"') do set "DATA=%%d"
set "LOG=%DATA%\download_nba.log"
if not exist "%DATA%" mkdir "%DATA%"
echo started %date% %time% >> "%LOG%"
python -u second_fetch.py KXNBAGAME --both >> "%LOG%" 2>&1
python -u season_fetch.py --tips >> "%LOG%" 2>&1
python -u season_fetch.py KXNBAGAME >> "%LOG%" 2>&1
python -u ..\backtest\run.py --source second --folder by_second --series KXNBAGAME >> "%LOG%" 2>&1
python -u ..\backtest\run.py --source second --folder by_second_2025_26 --series KXNBAGAME >> "%LOG%" 2>&1
echo finished %date% %time% >> "%LOG%"
