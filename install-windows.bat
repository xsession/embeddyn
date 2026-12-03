@echo off
rem embeddyn installer (Windows). Options: see install-windows.ps1 (-Desktop, -Release, -File, -Service, -Uninstall).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-windows.ps1" %*
exit /b %errorlevel%
