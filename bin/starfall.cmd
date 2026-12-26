@echo off
rem The starfall command: start, stop, update, version, doctor, setup, uninstall. See: starfall help
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\tools\starfall.ps1" %*
exit /b %errorlevel%
