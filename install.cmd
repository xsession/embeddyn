@echo off
rem Install embeddyn on Windows: opens a page in which you tick the modules you want. Options: installer.py --help
cd /d "%~dp0"
set "check=import sys, venv; sys.exit(sys.version_info < (3, 10))"
py -3 -c "%check%" >nul 2>nul && (py -3 installer.py %* & goto done)
python -c "%check%" >nul 2>nul && (python installer.py %* & goto done)
echo embeddyn needs Python 3.10 or newer. If it is missing it is installed now, which takes a few minutes...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0packaging\find-python-windows.ps1" -Run installer.py %*
:done
set "code=%errorlevel%"
if not "%code%"=="0" pause
exit /b %code%
