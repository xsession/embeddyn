<#
embeddyn desktop starter (Windows): the Lab in its own window (Electron).

  .\starter-electron.ps1             set up (.venv + Electron) + launch
  .\starter-electron.ps1 -Check      set up only, do not launch
  .\starter-electron.ps1 -Packager   build the bundled backend (PyInstaller) + the NSIS installer into dist\electron\

The Electron main process starts the Lab backend itself on a free loopback port with a private token.
#>
param([switch]$Check, [switch]$Packager)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Step($text) { Write-Host "`n== $text ==" }
function Have($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }

& (Join-Path $PSScriptRoot 'run.ps1') -Check
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$python = if ($env:EMBEDDYN_PYTHON) { $env:EMBEDDYN_PYTHON } else { Join-Path $PSScriptRoot '.venv\Scripts\python.exe' }

Step 'Checking Node.js'
$major = 0
if (Have 'node') { $major = [int](node -p "process.versions.node.split('.')[0]") }
if ($major -lt 22) {
  if (-not (Have 'winget')) { throw 'Node.js 22+ not found: install it from https://nodejs.org and run again' }
  winget install --id OpenJS.NodeJS.LTS --exact --silent --accept-package-agreements --accept-source-agreements
  $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}
Write-Host "node $(node --version), npm $(npm --version)"

Step 'Installing Electron'
if (-not (Test-Path packaging\electron\node_modules\.bin\electron.cmd)) {
  npm --prefix packaging/electron ci
  if ($LASTEXITCODE -ne 0) { throw 'npm ci failed' }
}

Step 'Preparing workspace services'
$openhdl = Join-Path $PSScriptRoot 'externals\openhdl-designer'
if ((Test-Path (Join-Path $openhdl 'pnpm-workspace.yaml')) -and
    (-not (Test-Path (Join-Path $openhdl 'apps\server\dist\index.js')) -or
     -not (Test-Path (Join-Path $openhdl 'apps\web\dist\index.html')) -or
     -not (Test-Path (Join-Path $openhdl 'apps\server\node_modules\fastify')))) {
  Write-Host 'building OpenHDL Designer (first time only)'
  Push-Location $openhdl
  try {
    corepack pnpm install --frozen-lockfile
    if ($LASTEXITCODE -ne 0) { throw 'OpenHDL Designer dependency install failed' }
    corepack pnpm build
    if ($LASTEXITCODE -ne 0) { throw 'OpenHDL Designer build failed' }
  } finally {
    Pop-Location
  }
}
$routecore = Join-Path $PSScriptRoot 'externals\route_core'
if ((Test-Path (Join-Path $routecore 'apps\studio\server\main.mjs')) -and
    (-not (Test-Path (Join-Path $routecore 'packages\harness-editor-core\dist\index.js')) -or
     -not (Test-Path (Join-Path $routecore 'apps\studio\public\js\main.js')))) {
  Write-Host 'building RouteCore (first time only)'
  Push-Location $routecore
  try {
    npm ci
    if ($LASTEXITCODE -ne 0) { throw 'RouteCore dependency install failed' }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'RouteCore build failed' }
  } finally {
    Pop-Location
  }
}

if ($Check) { Write-Host "`nCheck complete - run .\starter-electron.ps1 to open the desktop app."; exit 0 }

if ($Packager) {
  Step 'Building the bundled backend (PyInstaller)'
  & $python -m pip install --disable-pip-version-check pyinstaller      # does nothing when it is there
  if ($LASTEXITCODE -ne 0) { throw 'installing PyInstaller failed' }
  & $python packaging/build_desktop.py --clean --onedir --name embeddyn-studio-backend
  if ($LASTEXITCODE -ne 0) { throw 'backend build failed' }
  Step 'Building the installer'
  npm --prefix packaging/electron run dist -- --win
  Get-ChildItem dist\electron\*.exe | ForEach-Object { $_.FullName }
  exit $LASTEXITCODE
}

Step 'Starting the embeddyn desktop app'
$env:EMBEDDYN_PYTHON = $python
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
& packaging\electron\node_modules\.bin\electron.cmd packaging\electron
exit $LASTEXITCODE
