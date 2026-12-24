@echo off
cd /d "%~dp0"
".venv\Scripts\pythonw.exe" "main.py"
if errorlevel 1 echo %date% %time% pythonw exited with code %errorlevel%>> "%~dp0frostline-launch.log"
