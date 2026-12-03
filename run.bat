@echo off
rem embeddyn launcher (Windows): set up when needed, then start the Lab. Options: see run.ps1 (-Check, -Profile).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
exit /b %errorlevel%
