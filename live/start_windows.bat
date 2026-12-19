@echo off
rem Start (or resume) tonight's watch-only recorder in the background. Safe to run twice. No orders, logins or keys.
cd /d "%~dp0"
python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 goto nopython
for /f "delims=" %%d in ('python -c "import sys; sys.path.insert(0, r'%~dp0..'); import common; print(common.DATA_ROOT)"') do set "DATA=%%d"
set "LOGS=%DATA%\live_logs"
if not exist "%LOGS%" mkdir "%LOGS%"
where pythonw >nul 2>&1
if errorlevel 1 goto nopython
if not exist "%DATA%\keys\keys.env" goto nokeys
python -c "import websockets, cryptography" >nul 2>&1
if errorlevel 1 goto nopackages
start "" pythonw scanner.py --log "%LOGS%\scanner.log" %*
start "" pythonw feeds.py --log "%LOGS%\feeds.log"
echo Starting...
timeout /t 10 /nobreak >nul
if exist "%LOGS%\scanner.pid" goto running
echo.
echo The scanner is NOT running. Last messages:
goto tail
:running
echo.
echo The scanner is running in the background. You can close this window.
echo Keep the PC on and awake. Use stop_windows.bat to stop it early. Last messages:
:tail
echo.
powershell -NoProfile -Command "if (Test-Path '%LOGS%\scanner.log') { Get-Content '%LOGS%\scanner.log' -Tail 6 }; if (Test-Path '%LOGS%\feeds.log') { Get-Content '%LOGS%\feeds.log' -Tail 6 }"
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
echo Copy keys.env.example from this folder to %DATA%\keys\keys.env, fill it in, put the Kalshi .pem next to it, then run this again.
pause
exit /b 1
:nopackages
echo The live-feed packages are missing. In the repo folder run:  pip install -r requirements.txt
pause
exit /b 1
