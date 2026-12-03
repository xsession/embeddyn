@echo off
rem embeddyn desktop starter (Windows). Options: see starter-electron.ps1 (-Check, -Packager).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0starter-electron.ps1" %*
exit /b %errorlevel%
