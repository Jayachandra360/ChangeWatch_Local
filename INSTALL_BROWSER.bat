@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Start ChangeWatch with START.bat once before installing browser support.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install playwright==1.62.0
if errorlevel 1 goto failed
echo ChangeWatch will use your existing Chrome or Edge.
echo If neither works, run this command in the project folder:
echo .venv\Scripts\python.exe -m playwright install chromium
echo Browser package setup finished. Restart ChangeWatch.
pause
exit /b 0
:failed
echo Install failed. Check internet connectivity and try again.
pause
exit /b 1
