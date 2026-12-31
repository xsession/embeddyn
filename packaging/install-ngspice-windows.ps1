<#
Fetch ngspice's shared library for Windows, per user, and point this process at it.

The official shared-library archive has ngspice.dll but not two of its runtime DLLs (sndfile.dll and
samplerate.dll); those are in the companion executable archive. Both archives are pinned by SHA-256. The result
lives in %LOCALAPPDATA%\embeddyn\ngspice-47 and needs no administrator rights.
#>
param([string]$Python = '')
$ErrorActionPreference = 'Stop'

$version = '47'
$installHome = Join-Path $env:LOCALAPPDATA "embeddyn\ngspice-$version"
$dll = Join-Path $installHome 'Spice64_dll\dll-vs\ngspice.dll'
$urls = @{
  'ngspice-47_dll_64.7z' = @{
    Url = 'https://phoenixnap.dl.sourceforge.net/project/ngspice/ng-spice-rework/47/ngspice-47_dll_64.7z'
    Sha256 = '5BF5EEC7DB989F74849CDB32F7DF62693F4F149CCEEEBCBD222EB35C2BB821EB'
  }
  'ngspice-47_64.7z' = @{
    Url = 'https://phoenixnap.dl.sourceforge.net/project/ngspice/ng-spice-rework/47/ngspice-47_64.7z'
    Sha256 = '59225971BD68CDD1199443649AA4615A9E6D684933F205AB49006A3942518F5A'
  }
}

function Repair-ManagedTree {
  # The archive's spinit points at C:/Spice64 even when the library was unpacked per user. That file is
  # managed by this script, so point it at the real code-model folder; ngspice finds it through SPICE_SCRIPTS.
  $spinit = Join-Path $installHome 'Spice64_dll\share\ngspice\scripts\spinit'
  $models = Join-Path $installHome 'Spice64_dll\lib\ngspice'
  if ((Test-Path $spinit) -and (Test-Path $models)) {
    $modelRoot = ($models -replace '\\', '/')
    $text = Get-Content -Raw -LiteralPath $spinit
    $fixed = $text.Replace('C:/Spice64/lib/ngspice', $modelRoot)
    if ($fixed -ne $text) { Set-Content -LiteralPath $spinit -Value $fixed -Encoding ascii }
  }
}

function Test-Library([string]$Path) {
  $ErrorActionPreference = 'Continue'    # with 'Stop', Windows PowerShell 5.1 ends at the first line on a redirected stderr
  if (-not $Path -or -not (Test-Path -LiteralPath $Path)) { return $false }
  $interpreters = @()
  if ($Python) { $interpreters += $Python }
  $interpreters += @('python', 'py')
  foreach ($interpreter in $interpreters) {
    if (-not (Get-Command $interpreter -ErrorAction SilentlyContinue)) { continue }
    $argv = @()
    if ($interpreter -eq 'py') { $argv += '-3' }
    $argv += @('-c', "import ctypes,os,sys; p=sys.argv[1]; os.add_dll_directory(os.path.dirname(p)); ctypes.CDLL(p)", $Path)
    & $interpreter @argv 2>$null
    if ($LASTEXITCODE -eq 0) { return $true }
  }
  return $false
}

function Use-Library([string]$Path) {
  $env:NGSPICE_LIBRARY = (Resolve-Path -LiteralPath $Path).Path
  Write-Host "ngspice shared library: $env:NGSPICE_LIBRARY"
}

if ($env:NGSPICE_LIBRARY) {
  if (Test-Library $env:NGSPICE_LIBRARY) {
    Use-Library $env:NGSPICE_LIBRARY
    exit 0
  }
  Write-Host "note: NGSPICE_LIBRARY does not load here: $env:NGSPICE_LIBRARY"
}

Repair-ManagedTree
if (Test-Library $dll) {
  Use-Library $dll
  exit 0
}

$sevenZip = $null
foreach ($name in '7z.exe', '7z') {
  $command = Get-Command $name -ErrorAction SilentlyContinue
  if ($command) { $sevenZip = $command.Source; break }
}
if (-not $sevenZip -and (Test-Path 'C:\Program Files\7-Zip\7z.exe')) { $sevenZip = 'C:\Program Files\7-Zip\7z.exe' }
if (-not $sevenZip) {
  if (Get-Command winget -ErrorAction SilentlyContinue) {
    winget install --id 7zip.7zip --exact --silent --accept-package-agreements --accept-source-agreements
  } elseif (Get-Command choco -ErrorAction SilentlyContinue) {
    choco install 7zip -y --no-progress
  }
  $command = Get-Command 7z.exe -ErrorAction SilentlyContinue
  if ($command) { $sevenZip = $command.Source }
  if (-not $sevenZip -and (Test-Path 'C:\Program Files\7-Zip\7z.exe')) { $sevenZip = 'C:\Program Files\7-Zip\7z.exe' }
}
if (-not $sevenZip) { throw '7-Zip is needed to unpack ngspice: install it from https://7-zip.org and run again' }

$work = Join-Path $env:TEMP ("embeddyn-ngspice-" + [guid]::NewGuid())
New-Item -ItemType Directory -Force -Path $work | Out-Null
try {
  foreach ($name in $urls.Keys) {
    $target = Join-Path $work $name
    if (-not (Test-Path $target)) {
      Write-Host "downloading $name"
      Invoke-WebRequest -Uri $urls[$name].Url -OutFile $target -Headers @{ 'User-Agent' = 'embeddyn-setup' }
    }
    $hash = (Get-FileHash -Algorithm SHA256 $target).Hash
    if ($hash -ne $urls[$name].Sha256) { throw "$name has SHA-256 $hash, expected $($urls[$name].Sha256)" }
  }

  $dllStage = Join-Path $work 'dll'
  $depsStage = Join-Path $work 'deps'
  New-Item -ItemType Directory -Force -Path $dllStage, $depsStage | Out-Null
  & $sevenZip 'x' '-y' "-o$dllStage" (Join-Path $work 'ngspice-47_dll_64.7z') | Out-Null
  if ($LASTEXITCODE -ne 0) { throw 'unpacking the ngspice shared-library archive failed' }
  & $sevenZip 'e' '-y' "-o$depsStage" (Join-Path $work 'ngspice-47_64.7z') 'Spice64/bin/sndfile.dll' 'Spice64/bin/samplerate.dll' | Out-Null
  if ($LASTEXITCODE -ne 0) { throw 'unpacking the ngspice runtime DLLs failed' }

  New-Item -ItemType Directory -Force -Path $installHome | Out-Null
  Copy-Item -Recurse -Force (Join-Path $dllStage 'Spice64_dll') $installHome
  Copy-Item -Force -Path (Join-Path $depsStage 'sndfile.dll'), (Join-Path $depsStage 'samplerate.dll') -Destination (Join-Path $installHome 'Spice64_dll\dll-vs')

  Repair-ManagedTree
  if (-not (Test-Library $dll)) { throw "the fetched ngspice library does not load: $dll" }
  Use-Library $dll
  exit 0
} finally {
  Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
}
