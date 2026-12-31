@echo off
rem Runs bootstrap.py; bootstrap.ps1 finds Python, or installs it.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0bootstrap.ps1" %*
exit /b %errorlevel%
