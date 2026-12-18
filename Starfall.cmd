@echo off
rem Starfall: click the star, talk, watch it work. Run setup.ps1 once first.
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
  echo Starfall is not set up yet. Run:  powershell -ExecutionPolicy Bypass -File setup.ps1
  pause
  exit /b 1
)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0desktop\starfall.py"
