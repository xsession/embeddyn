@echo off
rem Build the embeddyn VS Code extension (Windows).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build-vscode-extension.ps1" %*
exit /b %errorlevel%
