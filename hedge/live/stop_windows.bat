@echo off
rem Ask the recorder to finish writing and stop. Force it only if it does not answer within about 40 seconds.
cd /d "%~dp0"
if not exist logs\scanner.pid goto notrunning
echo stop> logs\stop.request
echo Stopping...
for /l %%i in (1,1,40) do if exist logs\scanner.pid timeout /t 1 /nobreak >nul
for /l %%i in (1,1,20) do if exist logs\feeds.pid timeout /t 1 /nobreak >nul
if not exist logs\scanner.pid goto stopped
set /p SCANPID=<logs\scanner.pid
tasklist /fi "PID eq %SCANPID%" | findstr /i "python" >nul
if errorlevel 1 goto stale
taskkill /f /pid %SCANPID%
:stale
del logs\scanner.pid logs\stop.request >nul 2>&1
:stopped
echo Stopped. Logs are kept, and start_windows.bat continues the same night.
pause
exit /b 0
:notrunning
echo The scanner is not running.
pause
exit /b 0
