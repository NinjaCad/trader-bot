@echo off
rem Ask the recorder to finish writing and stop. Force it only if it does not answer within about 40 seconds.
cd /d "%~dp0"
for /f "delims=" %%d in ('python -c "import sys; sys.path.insert(0, r'%~dp0..'); import common; print(common.DATA_ROOT)"') do set "DATA=%%d"
set "LOGS=%DATA%\live_logs"
if not exist "%LOGS%\scanner.pid" goto notrunning
echo stop> "%LOGS%\stop.request"
echo Stopping...
for /l %%i in (1,1,40) do if exist "%LOGS%\scanner.pid" timeout /t 1 /nobreak >nul
for /l %%i in (1,1,20) do if exist "%LOGS%\feeds.pid" timeout /t 1 /nobreak >nul
if not exist "%LOGS%\scanner.pid" goto stopped
set /p SCANPID=<"%LOGS%\scanner.pid"
tasklist /fi "PID eq %SCANPID%" | findstr /i "python" >nul
if errorlevel 1 goto stale
taskkill /f /pid %SCANPID%
:stale
del "%LOGS%\scanner.pid" "%LOGS%\stop.request" >nul 2>&1
:stopped
echo Stopped. Logs are kept, and start_windows.bat continues the same night.
pause
exit /b 0
:notrunning
echo The scanner is not running.
pause
exit /b 0
