@echo off
setlocal
cd /d "%~dp0"
if not exist "data" mkdir data
if not exist ".venv\Scripts\python.exe" (
  echo Run START.bat once first. >> data\daily.log
  exit /b 1
)
echo [%DATE% %TIME%] Scheduled check >> data\daily.log
".venv\Scripts\python.exe" server.py --check >> data\daily.log 2>&1
exit /b %ERRORLEVEL%
