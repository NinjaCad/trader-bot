@echo off
rem Shows trades and paper profit for each strategy. No orders, logins or keys.
cd /d "%~dp0"
python summary.py %*
echo.
pause
