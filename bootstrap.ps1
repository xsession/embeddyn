$ErrorActionPreference = "Stop"
$python = & (Join-Path $PSScriptRoot 'packaging\find-python-windows.ps1') | Select-Object -Last 1
if (-not $python) { throw "Python 3.10+ is required and could not be installed: get it from https://www.python.org and retry." }
& $python (Join-Path $PSScriptRoot "bootstrap.py") @args
exit $LASTEXITCODE
