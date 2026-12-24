@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Frostline cannot find .venv. Recreate it from requirements.txt.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" "main.py" %*
if errorlevel 1 pause
