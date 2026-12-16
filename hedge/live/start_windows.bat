@echo off
rem Start (or resume) tonight's watch-only recorder in the background. Safe to run twice. No orders, logins or keys.
cd /d "%~dp0"
if not exist logs mkdir logs
python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 goto nopython
where pythonw >nul 2>&1
if errorlevel 1 goto nopython
start "" pythonw scanner.py --log logs\scanner.log %*
if exist keys.env (
  echo keys.env found: starting the live feeds too ^(log: logs\feeds.log^)
  start "" pythonw feeds.py --log logs\feeds.log
) else (
  echo No keys.env: live feeds off, using 3-second checks only.
)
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
powershell -NoProfile -Command "if (Test-Path logs\scanner.log) { Get-Content logs\scanner.log -Tail 8 }"
echo.
pause
exit /b 0
:nopython
echo Python 3.11 or newer was not found.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run this again.
pause
exit /b 1
