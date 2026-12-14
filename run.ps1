<#
embeddyn launcher (Windows): sets this checkout up when needed, then starts the Lab in the browser.

  .\run.ps1                     set up (first time) + start the Lab, open http://127.0.0.1:8710
  .\run.ps1 -Check              set up only, do not start
  .\run.ps1 -Profile full       set up with another bootstrap profile (studio, full, dev, rf)
  .\run.ps1 --port 8800         other arguments go to `embeddyn lab`

Setup = bootstrap.py bootstrap --profile studio (a .venv with the Lab's Python packages) and the pin configurator
submodule. EMBEDDYN_PYTHON picks another Python environment; EMBEDDYN_PORT another port.
#>
param(
  [switch]$Check,
  [Alias('Profile')][string]$SetupProfile = $(if ($env:EMBEDDYN_PROFILE) { $env:EMBEDDYN_PROFILE } else { 'studio' }),
  [Parameter(ValueFromRemainingArguments = $true)][string[]]$LabArgs
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
# this user's tool paths (Renode, toolchains): python -m embeddyn.mechatronics.devboards user-env
$userEnv = Join-Path $(if ($env:XDG_CONFIG_HOME) { $env:XDG_CONFIG_HOME } else { Join-Path $HOME '.config' }) 'embeddyn\env.ps1'
if (Test-Path -LiteralPath $userEnv) { . $userEnv }

function Step($text) { Write-Host "`n== $text ==" }
function Renode-Version($exe) {
  try {
    $text = (& $exe --version 2>$null | Select-Object -First 1)
    if ($text -match '(\d+)\.(\d+)\.(\d+)') { return [version]$Matches[0] }
  } catch {}
  return $null
}
function Renode-Root($exe) {
  try { $path = (Resolve-Path -LiteralPath $exe).Path } catch { return $null }
  $dir = Split-Path -Parent $path
  while ($dir) {
    if (Test-Path (Join-Path $dir 'platforms\boards')) { return $dir }
    $parent = Split-Path -Parent $dir
    if ($parent -eq $dir) { break }
    $dir = $parent
  }
  return $null
}

if (-not $env:RENODE_BIN -and $env:EMBEDDYN_RENODE -ne '0') {
  # the pinned fork build (tools/renode/build-embeddyn.sh) carries the custom cores and boards
  $forkExe = Join-Path $PSScriptRoot 'externals\renode\output\embeddyn-renode\renode.exe'
  if (-not (Test-Path -LiteralPath $forkExe)) {
    $forkExe = Join-Path $PSScriptRoot 'externals\renode\output\bin\Release\renode.exe'
  }
  if (Test-Path -LiteralPath $forkExe) {
    $env:RENODE_BIN = (Resolve-Path -LiteralPath $forkExe).Path
    Write-Host "RENODE_BIN=$env:RENODE_BIN (embeddyn Renode fork)"
  } else {
  $candidate = $null
  if (Get-Command renode -ErrorAction SilentlyContinue) { $candidate = (Get-Command renode).Source }
  if (-not $candidate) {
    $installed = Join-Path ${env:ProgramFiles} 'Renode\bin\renode.exe'
    if (Test-Path -LiteralPath $installed) { $candidate = $installed }
  }
  $useCandidate = $false
  if ($candidate) {
    $version = Renode-Version $candidate
    $root = Renode-Root $candidate
    $custom = $root -and ((Test-Path (Join-Path $root 'platforms\boards\ti\ek-lm3s2965.repl')) -or
                          (Test-Path (Join-Path $root 'platforms\cpus\microchip\dspic30f5011.repl')) -or
                          (Test-Path (Join-Path $root 'platforms\boards\st\nucleo_l476rg.repl')))
    $useCandidate = $custom -or ($version -and $version -ge [version]'1.17.0')
  }
  if ($useCandidate) {
    $env:RENODE_BIN = (Resolve-Path -LiteralPath $candidate).Path
  } else {
    Step 'Checking embeddyn-compatible Renode'
    $renodeExe = & (Join-Path $PSScriptRoot 'packaging\install-renode-windows.ps1') -Quiet | Select-Object -Last 1
    if ($renodeExe) { $env:RENODE_BIN = "$renodeExe" }
  }
  if ($env:RENODE_BIN) { Write-Host "RENODE_BIN=$env:RENODE_BIN" }
  }
}
function Have($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }

function Find-Python {
  foreach ($candidate in @(@('py', '-3'), @('python'), @('python3'))) {
    if (-not (Have $candidate[0])) { continue }
    $argv = @($candidate | Select-Object -Skip 1) + @('-c', 'import sys; sys.exit(sys.version_info < (3, 10))')
    & $candidate[0] @argv 2>$null
    if ($LASTEXITCODE -eq 0) { return , $candidate }
  }
  return $null
}

if ($env:EMBEDDYN_PYTHON) {
  $python = $env:EMBEDDYN_PYTHON
  Step "Using $python"
} else {
  Step 'Checking prerequisites'
  $system = Find-Python
  if (-not $system) {
    if (-not (Have 'winget')) { throw 'Python 3.10+ not found and winget is missing: install Python from python.org and run .\run.ps1 again' }
    Write-Host 'Python 3.10+ not found - installing with winget...'
    winget install --id Python.Python.3.12 --exact --silent --accept-package-agreements --accept-source-agreements
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
    $system = Find-Python
    if (-not $system) { throw 'Python 3.10+ is still missing (open a new terminal and try again)' }
  }
  if (-not (Have 'git')) { throw 'git not found on PATH: install Git and run .\run.ps1 again' }
  $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
  $ready = $false
  if (Test-Path $python) { & $python -c 'import fastapi, flask' 2>$null; $ready = ($LASTEXITCODE -eq 0) }
  if (-not $ready) {
    Step "Setting up the '$SetupProfile' profile (.venv)"
    $bootstrap = @($system | Select-Object -Skip 1) + @('bootstrap.py', 'bootstrap', '--profile', $SetupProfile, '--no-sync', '--skip-doctor')
    & $system[0] @bootstrap
    if ($LASTEXITCODE -ne 0) { throw "bootstrap failed ($LASTEXITCODE)" }
  }
}

if (Test-Path .git) {
  $submodules = @(
    @('externals\pin_configurator\run.py', 'externals/pin_configurator', 'the pin configurator'),
    @('externals\openhdl-designer\pnpm-workspace.yaml', 'externals/openhdl-designer', 'OpenHDL Designer'),
    @('externals\route_core\apps\studio\server\main.mjs', 'externals/route_core', 'RouteCore'),
    @('externals\astro_ui_designer\launch-designer.mjs', 'externals/astro_ui_designer', 'the UI designer')
  )
  foreach ($item in $submodules) {
    if (-not (Test-Path $item[0])) {
      Step "Fetching $($item[2])"
      git submodule update --init --recursive $item[1]
      if ($LASTEXITCODE -ne 0) { Write-Host "note: could not fetch it; its workspace will say how" }
    }
  }
}

if ($env:EMBEDDYN_NGSPICE -ne '0') {
  Step 'Checking ngspice'
  try {
    & (Join-Path $PSScriptRoot 'packaging\install-ngspice-windows.ps1') -Python $python
    if ($LASTEXITCODE -ne 0) { Write-Host 'note: ngspice is not ready; electrical workspaces will say how' }
  } catch {
    Write-Host "note: ngspice is not ready: $($_.Exception.Message)"
  }
}

& $python -c 'import embeddyn.mechatronics.gui.server'
if ($LASTEXITCODE -ne 0) { throw "the Lab does not import with $python (run .\run.ps1 -Check again)" }

if ($Check) { Write-Host "`nCheck complete - run .\run.ps1 (without -Check) to start the Lab."; exit 0 }

Step 'Starting embeddyn Lab'
$port = if ($env:EMBEDDYN_PORT) { $env:EMBEDDYN_PORT } else { '8710' }
& $python -m embeddyn lab --port $port --open @LabArgs
exit $LASTEXITCODE
