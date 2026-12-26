@echo off
rem Starfall: click the star, talk, watch it work. The first start sets it up (about 1 GB of downloads).
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
  echo Starfall is not set up yet. Setting it up now: about 1 GB of downloads, a few minutes.
  echo.
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
  if errorlevel 1 (
    echo.
    echo Setup stopped. Read the message above, then start Starfall.cmd again.
    pause
    exit /b 1
  )
)
rem The native face (Rust) draws the star at 60 fps and starts the brain itself.
if exist "%~dp0desktop\starfall-face.exe" (
  start "" "%~dp0desktop\starfall-face.exe"
  exit /b 0
)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0desktop\starfall.py"
