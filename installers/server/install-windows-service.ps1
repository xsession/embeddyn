<#
Run embeddyn Lab in the background on Windows: a scheduled task that starts it at logon (no administrator rights).

  .\install-windows-service.ps1                 install + start on 127.0.0.1:8710
  .\install-windows-service.ps1 -Port 8800      another port
  .\install-windows-service.ps1 -Remote         listen on 0.0.0.0, with an access token (printed, kept in a file)
  .\install-windows-service.ps1 -Uninstall

The Python that runs it: EMBEDDYN_PYTHON, else the checkout's .venv, else %LOCALAPPDATA%\embeddyn-app\venv
(install-windows.ps1).
#>
param([int]$Port = 8710, [switch]$Remote, [switch]$Uninstall)
$ErrorActionPreference = 'Stop'
$task = 'embeddyn Lab'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$confDir = Join-Path $env:APPDATA 'embeddyn'
$tokenFile = Join-Path $confDir 'lab.token'

if ($Uninstall) {
  Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
  Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "embeddyn Lab task removed (settings kept in $confDir)."
  exit 0
}

$python = $env:EMBEDDYN_PYTHON
if (-not $python) { $candidate = Join-Path $root '.venv\Scripts\python.exe'; if (Test-Path $candidate) { $python = $candidate } }
if (-not $python) { $python = Join-Path $env:LOCALAPPDATA 'embeddyn-app\venv\Scripts\python.exe' }
if (-not (Test-Path $python)) { throw 'no embeddyn Python found: run .\run.ps1 -Check or .\install-windows.ps1 first, or set EMBEDDYN_PYTHON' }
$pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
if (-not (Test-Path $pythonw)) { $pythonw = $python }

New-Item -ItemType Directory -Force -Path $confDir | Out-Null
$hostName = '127.0.0.1'
$extra = ''
if ($Remote) {
  $hostName = '0.0.0.0'
  $extra = " --allow-remote --token-file `"$tokenFile`""
  if (-not (Test-Path $tokenFile) -or -not (Get-Content $tokenFile)) {
    $bytes = New-Object byte[] 24; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    Set-Content -Path $tokenFile -Value (($bytes | ForEach-Object { $_.ToString('x2') }) -join '') -NoNewline
  }
}
$arguments = "-m embeddyn lab --host $hostName --port $Port$extra"
# a Python that has embeddyn only from this checkout's folder (not installed) runs there
Push-Location $env:USERPROFILE
$ErrorActionPreference = 'Continue'      # with 'Stop', Windows PowerShell 5.1 ends at the first line on a redirected stderr
& $python -c 'import embeddyn.mechatronics.gui.server' 2>$null
$installed = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = 'Stop'
Pop-Location
$workdir = if ($installed) { $env:USERPROFILE } else { $root }
$action = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $workdir
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Settings $settings -Description 'embeddyn Lab web server' -Force | Out-Null
Start-ScheduledTask -TaskName $task
if ($Remote) { Write-Host "embeddyn Lab: http://$($env:COMPUTERNAME):$Port/?token=$(Get-Content $tokenFile)   (token in $tokenFile)" }
else { Write-Host "embeddyn Lab: http://127.0.0.1:$Port/" }
