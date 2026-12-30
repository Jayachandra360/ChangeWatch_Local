@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>&1
  if errorlevel 1 (
    python -m venv .venv
  ) else (
    py -3 -m venv .venv
  )
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-index --find-links wheels -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" server.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Setup failed. Install Python 3.12 or newer, then try START.bat again.
pause
exit /b 1
