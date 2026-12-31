param([switch]$Quiet, [switch]$Force)
<#
Builds (or finds) embeddyn's Renode fork - the externals/renode submodule on
branch merge-renode-1.17.1 - as a self-contained portable package at
externals/renode/output/embeddyn-renode/renode.exe.

Stock Renode is not enough: embeddyn's own boards and parts need the fork's
custom cores and platform files. The first build takes a while (it compiles
the CPU cores and needs a .NET 10 SDK, which tools/renode/build-embeddyn.sh
installs user-locally when missing). Afterwards the result is reused.
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Src = Join-Path $Root 'externals\renode'
$Exe = Join-Path $Src 'output\embeddyn-renode\renode.exe'

if ((Test-Path -LiteralPath $Exe) -and -not $Force) {
  if (-not $Quiet) { Write-Host "embeddyn Renode is already built at $Exe" }
  Write-Output $Exe
  exit 0
}
if (-not (Test-Path -LiteralPath (Join-Path $Src 'build.sh'))) {
  throw "externals/renode is not checked out: run 'git submodule update --init externals/renode' first"
}

# Git Bash, not WSL: build-embeddyn.sh needs the Windows-native toolchain view.
$bash = $null
$git = Get-Command git -ErrorAction SilentlyContinue
if ($git) {
  $candidate = Join-Path (Split-Path -Parent (Split-Path -Parent $git.Source)) 'usr\bin\bash.exe'
  if (Test-Path -LiteralPath $candidate) { $bash = $candidate }
}
foreach ($candidate in @("$env:ProgramFiles\Git\usr\bin\bash.exe", "${env:ProgramFiles(x86)}\Git\usr\bin\bash.exe")) {
  if (-not $bash -and (Test-Path -LiteralPath $candidate)) { $bash = $candidate }
}
if (-not $bash) { $found = Get-Command bash -ErrorAction SilentlyContinue; if ($found) { $bash = $found.Source } }
if (-not $bash) { throw 'Git Bash not found: install Git for Windows (it brings bash; Renode also needs cmake and MinGW: gcc, mingw32-make)' }
# From here on programs write to a redirected stderr, which ends the script in Windows PowerShell 5.1 under 'Stop'.
$ErrorActionPreference = 'Continue'
# -l: usr\bin\bash.exe has its own tools (uname, cygpath) on PATH only as a login shell
$uname = (& $bash -lc 'uname -s' 2>$null | Select-Object -Last 1)
if ($uname -notmatch '^(MINGW|MSYS|CYGWIN)') {
  throw "bash at $bash is not Git Bash/MSYS2 (uname: $uname); install Git for Windows or MSYS2"
}

$script = Join-Path $Root 'tools\renode\build-embeddyn.sh'
$unixScript = (& $bash -lc "cygpath -u '$(($script -replace '\\', '/'))'" 2>$null)
if (-not $unixScript) { $unixScript = $script }
$options = if ($Force) { '--force' } else { '' }
if (-not $Quiet) { Write-Host "Building the embeddyn Renode fork (first build takes a while)..." }
& $bash -lc "bash '$unixScript' $options" 2>&1 | ForEach-Object { if (-not $Quiet) { Write-Host $_ } }
if ($LASTEXITCODE -ne 0) { throw "the Renode fork build failed ($LASTEXITCODE); see the output above" }

if (-not (Test-Path -LiteralPath $Exe)) {
  $found = Get-ChildItem -LiteralPath (Join-Path $Src 'output') -Recurse -Filter 'renode.exe' -ErrorAction SilentlyContinue |
           Where-Object { $_.FullName -like '*embeddyn-renode*' } | Select-Object -First 1
  if ($found) { $Exe = $found.FullName }
}
if (-not (Test-Path -LiteralPath $Exe)) { throw 'the build finished but renode.exe was not found under externals/renode/output' }
& $Exe --version | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'the built Renode does not start' }
if (-not $Quiet) { Write-Host "embeddyn Renode fork is ready at $Exe" }
Write-Output $Exe
