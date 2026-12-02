@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1

if defined EMBEDDYN_PYTHON goto use_override
if exist ".venv\Scripts\python.exe" goto use_venv
where py >nul 2>nul
if not errorlevel 1 goto use_py
where python >nul 2>nul
if not errorlevel 1 goto use_python
echo Python was not found. See docs\DEPLOYMENT_LOCAL.md for setup. 1>&2
set "result=2"
goto done

:use_override
"%EMBEDDYN_PYTHON%" -m embeddyn.local.cli run %*
goto capture

:use_venv
".venv\Scripts\python.exe" -m embeddyn.local.cli run %*
goto capture

:use_py
py -3 -m embeddyn.local.cli run %*
goto capture

:use_python
python -m embeddyn.local.cli run %*

:capture
set "result=%errorlevel%"
:done
popd
exit /b %result%
