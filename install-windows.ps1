<#
embeddyn installer for Windows (per user, no administrator rights).

  .\install-windows.ps1                     install this checkout: `embeddyn`, `embeddyn-lab` and a Start menu entry
  .\install-windows.ps1 -Modules LIST       the same with only these modules and their tools ('firmware', 'harness,rf'; the
                                            list: py installer.py --list; to choose in a page: install.cmd)
  .\install-windows.ps1 -Desktop            build the desktop app (Electron) here and run its installer
  .\install-windows.ps1 -Release [vX.Y.Z]   download the desktop app's installer from a GitHub release (latest if no tag)
  .\install-windows.ps1 -File <setup.exe>   run a desktop installer you already have
  .\install-windows.ps1 -Service            also start the Lab at logon in the background (installers\server\)
  .\install-windows.ps1 -Uninstall          remove the checkout install (projects and settings are kept)

The checkout install keeps a virtual environment in %LOCALAPPDATA%\embeddyn-app\venv with this checkout installed in
editable mode (a `git pull` updates it; run the script again when dependencies change). The commands go to
%LOCALAPPDATA%\embeddyn-app\bin, which is added to your PATH.
#>
param(
  [switch]$Desktop,
  [switch]$Release,
  [string]$Tag = '',
  [string]$File = '',
  [string[]]$Modules = @(),
  [switch]$Service,
  [switch]$Uninstall
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$repo = 'xsession/embeddyn'
$appHome = Join-Path $env:LOCALAPPDATA 'embeddyn-app'
$venv = Join-Path $appHome 'venv'
$binDir = Join-Path $appHome 'bin'
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Embeddyn Lab.lnk'

function Step($text) { Write-Host "`n== $text ==" }
function Have($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }

function Set-UserPath([string]$folder, [bool]$add) {
  $current = [Environment]::GetEnvironmentVariable('Path', 'User')
  $parts = @($current -split ';' | Where-Object { $_ -and $_ -ne $folder })
  if ($add) { $parts += $folder }
  [Environment]::SetEnvironmentVariable('Path', ($parts -join ';'), 'User')
}

# The Lab from the Start menu has no window of its own, and Windows keeps the files of a running program. A virtual
# environment's python.exe only starts the real one, so its Python children belong to it; a browser it opened does not.
function Get-Running {
  $all = @(Get-CimInstance Win32_Process)
  $own = Join-Path $env:LOCALAPPDATA 'CodeLayer\embeddyn\window'
  $ours = @($all | Where-Object { $_.ExecutablePath -and ($_.ExecutablePath.StartsWith("$venv\", 'OrdinalIgnoreCase') -or $_.ExecutablePath.StartsWith("$own\", 'OrdinalIgnoreCase')) })
  for ($i = 0; $i -lt $ours.Count; $i++) {
    $parent = $ours[$i]
    $ours += @($all | Where-Object { $_.ParentProcessId -eq $parent.ProcessId -and $_.Name -like 'python*' -and
        $_.CreationDate -ge $parent.CreationDate -and $ours.ProcessId -notcontains $_.ProcessId })
  }
  $ours
}

if ($Uninstall) {
  Step 'Removing embeddyn'
  & (Join-Path $PSScriptRoot 'installers\server\install-windows-service.ps1') -Uninstall
  $running = @(Get-Running)
  if ($running) {
    Write-Host 'embeddyn is still running: stopping it'
    $running | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    for ($i = 0; $i -lt 20 -and @(Get-Running); $i++) { Start-Sleep -Milliseconds 250 }
  }
  if (Test-Path $venv) { Remove-Item -Recurse -Force $venv }
  if (Test-Path $binDir) { Remove-Item -Recurse -Force $binDir }
  $own = Join-Path $env:LOCALAPPDATA 'CodeLayer\embeddyn\window'
  if (Test-Path $own) { Remove-Item -Recurse -Force $own }
  if (Test-Path $menu) { Remove-Item -Force $menu }
  Set-UserPath $binDir $false
  Write-Host 'Removed the checkout install. The desktop app (if installed) is removed under Settings > Apps > Embeddyn.'
  Write-Host 'Projects, parts and Studio data are kept.'
  exit 0
}

# --- the desktop app ---------------------------------------------------------------------------------------------
if ($Modules -and ($Desktop -or $Release -or $File)) { throw '-Modules is for installing this checkout. The desktop app asks for the modules when it is first opened' }
if ($Desktop -or $Release -or $File) {
  $setup = $File
  if ($Release) {
    Step "Looking up the $(if ($Tag) { $Tag } else { 'latest' }) release of $repo"
    $api = if ($Tag) { "https://api.github.com/repos/$repo/releases/tags/$Tag" } else { "https://api.github.com/repos/$repo/releases/latest" }
    $info = Invoke-RestMethod -Uri $api -Headers @{ 'User-Agent' = 'embeddyn-installer' }
    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'arm64' } else { 'x64' }
    $asset = $info.assets | Where-Object { $_.name -match "win-$arch\.exe$" } | Select-Object -First 1
    if (-not $asset) { $asset = $info.assets | Where-Object { $_.name -match '\.exe$' } | Select-Object -First 1 }
    if (-not $asset) { throw "no Windows installer in the $(if ($Tag) { $Tag } else { 'latest' }) release (build it here: .\install-windows.ps1 -Desktop)" }
    $setup = Join-Path $env:TEMP $asset.name
    Write-Host "downloading $($asset.name)"
    Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $setup -Headers @{ 'User-Agent' = 'embeddyn-installer' }
  } elseif ($Desktop) {
    & (Join-Path $PSScriptRoot 'starter-electron.ps1') -Packager
    if ($LASTEXITCODE -ne 0) { throw 'building the desktop app failed' }
    $setup = (Get-ChildItem dist\electron\*.exe | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
  }
  if (-not $setup -or -not (Test-Path $setup)) { throw "no installer found: $setup" }
  Step "Running $(Split-Path -Leaf $setup)"
  Start-Process -FilePath $setup -Wait
  Write-Host 'The desktop app is installed: Start menu > Embeddyn. The Pins workspace runs the pin configurator with a'
  Write-Host 'Python that has Flask and pdfplumber (or set PIN_CONFIGURATOR_PYTHON).'
  exit 0
}

# --- the checkout install ----------------------------------------------------------------------------------------
if (-not (Test-Path 'pyproject.toml') -or -not (Test-Path 'embeddyn\mechatronics\gui')) {
  throw 'run this from an embeddyn checkout, or use -Release / -File'
}
$python = $null
foreach ($candidate in @(@('py', '-3'), @('python'))) {
  if (-not (Have $candidate[0])) { continue }
  $argv = @($candidate | Select-Object -Skip 1) + @('-c', 'import sys, venv; sys.exit(sys.version_info < (3, 10))')
  & $candidate[0] @argv 2>$null
  if ($LASTEXITCODE -eq 0) { $python = $candidate; break }
}
if (-not $python) { throw 'Python 3.10+ is required: winget install Python.Python.3.12 (or python.org), then run again' }
$chosen = $Modules -join ','
$extras = 'studio,pins,boards'
if ($chosen) {
  $argv = @($python | Select-Object -Skip 1) + @('-m', 'embeddyn.modules', $chosen)
  $extras = & $python[0] @argv
  if ($LASTEXITCODE -ne 0) { throw 'these modules cannot be installed (see above)' }
} elseif ((Test-Path .git) -and -not (Test-Path externals\pin_configurator\run.py)) { git submodule update --init externals/pin_configurator }

Step "Creating $venv"
New-Item -ItemType Directory -Force -Path $appHome, $binDir | Out-Null
$venvPython = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
  $argv = @($python | Select-Object -Skip 1) + @('-m', 'venv', $venv)
  & $python[0] @argv
  if ($LASTEXITCODE -ne 0) { throw 'creating the virtual environment failed' }
}
& $venvPython -m pip install --upgrade pip | Out-Null
Step "Installing this checkout ($($extras -replace ',', ' + '))"
# The build reads git metadata (setuptools-scm, which drops GIT_* variables): trust this checkout for that step even
# when its folder belongs to another user. Git also reads $XDG_CONFIG_HOME/git/config as global configuration.
$buildConfig = Join-Path $env:TEMP ("embeddyn-build-" + [guid]::NewGuid())
New-Item -ItemType Directory -Force -Path (Join-Path $buildConfig 'git') | Out-Null
Set-Content -Path (Join-Path $buildConfig 'git\config') -Value "[safe]`n`tdirectory = $($PSScriptRoot -replace '\\', '/')" -Encoding ascii
$previous = $env:XDG_CONFIG_HOME
$env:XDG_CONFIG_HOME = $buildConfig
& $venvPython -m pip install -e "$PSScriptRoot[$extras]"
$env:XDG_CONFIG_HOME = $previous
Remove-Item -Recurse -Force $buildConfig
if ($LASTEXITCODE -ne 0) {
  if (@(Get-Running)) { throw 'pip install failed (see above). embeddyn is running, and Windows keeps files in use: end its Python in the Task Manager, or restart Windows, then run this again' }
  throw 'pip install failed'
}

Set-Content -Path (Join-Path $binDir 'embeddyn.cmd') -Value "@`"$venvPython`" -m embeddyn %*" -Encoding ascii
Set-Content -Path (Join-Path $binDir 'embeddyn-lab.cmd') -Value "@`"$venvPython`" -m embeddyn lab --open %*" -Encoding ascii
Set-UserPath $binDir $true

$pythonw = Join-Path $venv 'Scripts\pythonw.exe'
# The Lab in a window of its own: Electron. Without it (no network) the menu entry opens the Lab in the browser.
Step 'Getting the window of the Lab (Electron)'
$window = & $venvPython -m embeddyn.desktopwindow | Select-Object -Last 1
if ($LASTEXITCODE -ne 0 -or -not $window) { $window = $null; Write-Warning 'No window of its own: the Lab opens in the browser. Run this again to try once more.' }
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($menu)
$link.TargetPath = if ($window) { $window } else { $pythonw }
$link.Arguments = if ($window) { '' } else { '-m embeddyn lab --open' }
$link.WorkingDirectory = $env:USERPROFILE
$link.IconLocation = (Join-Path $PSScriptRoot 'packaging\icons\embeddyn.ico')
$link.Description = 'Mechatronic co-simulation and embedded emulation lab'
$link.Save()

$incomplete = $false
if ($chosen) {
  Step 'Getting the tools of the modules'
  & $venvPython -m embeddyn modules install $chosen --only
  $incomplete = $LASTEXITCODE -ne 0
}

if ($Service) {
  $env:EMBEDDYN_PYTHON = $venvPython
  & (Join-Path $PSScriptRoot 'installers\server\install-windows-service.ps1')
}
$version = & $venvPython -c "from importlib.metadata import version; print(version('embeddyn'))"
Write-Host "`nembeddyn $version installed for $($env:USERNAME): $venv (editable: $PSScriptRoot)"
Write-Host 'Start the Lab: embeddyn-lab (new terminal), or Start menu > Embeddyn Lab.   CLI: embeddyn --help'
if ($incomplete) {
  Write-Host "Some tools could not be installed (see above). Try again in the Lab under Modules, or: embeddyn modules install $chosen"
  exit 1
}
