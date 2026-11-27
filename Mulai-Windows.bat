@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" app.py --open
) else (
  py -3 app.py --open
)
if errorlevel 1 pause
