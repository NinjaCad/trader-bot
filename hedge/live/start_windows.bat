@echo off
rem Start (or resume) tonight's watch-only recorder in the background. Safe to run twice. No orders, logins or keys.
cd /d "%~dp0"
if not exist logs mkdir logs
python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 goto nopython
where pythonw >nul 2>&1
if errorlevel 1 goto nopython
if not exist keys.env goto nokeys
python -c "import websockets, cryptography" >nul 2>&1
if errorlevel 1 goto nopackages
start "" pythonw scanner.py --log logs\scanner.log %*
start "" pythonw feeds.py --log logs\feeds.log
echo Starting...
timeout /t 10 /nobreak >nul
if exist logs\scanner.pid goto running
echo.
echo The scanner is NOT running. Last messages:
goto tail
:running
echo.
echo The scanner is running in the background. You can close this window.
echo Keep the PC on and awake. Use stop_windows.bat to stop it early. Last messages:
:tail
echo.
powershell -NoProfile -Command "if (Test-Path logs\scanner.log) { Get-Content logs\scanner.log -Tail 6 }; if (Test-Path logs\feeds.log) { Get-Content logs\feeds.log -Tail 6 }"
echo.
pause
exit /b 0
:nopython
echo Python 3.11 or newer was not found.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run this again.
pause
exit /b 1
:nokeys
echo keys.env is missing. Prices now come only from the live feeds, which need your API keys.
echo Copy keys.env.example to keys.env in this folder and fill it in, then run this again.
pause
exit /b 1
:nopackages
echo The live-feed packages are missing. In the repo folder run:  pip install -r requirements.txt
pause
exit /b 1
