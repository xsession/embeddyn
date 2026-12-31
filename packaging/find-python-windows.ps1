<#
Prints the full path of a Python 3.10+ (with venv), and installs one for this user when there is none.

  $python = & packaging\find-python-windows.ps1              find it, or install it
  $python = & packaging\find-python-windows.ps1 -NoInstall   only look
  packaging\find-python-windows.ps1 -Run file.py ...                   find or install it, then start this with it
                                                                       (a .cmd file cannot read a path with accents)

A python.exe on PATH proves nothing: Windows has an alias of that name that only points to the Microsoft Store. So each
candidate is started.
#>
param([switch]$NoInstall, [switch]$Run, [Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
# Not 'Stop': Windows PowerShell 5.1 then ends the script at the first line a program writes to a redirected stderr.
$ErrorActionPreference = 'Continue'
$release = '3.12.10'

function Test-Python([string]$exe, [string[]]$before = @()) {
  # base64: a path with accents does not survive the console's code page
  $code = 'import sys, venv, base64; sys.exit(1) if sys.version_info < (3, 10) else print(base64.b64encode(sys.executable.encode()).decode())'
  $argv = $before + @('-c', $code)
  $global:LASTEXITCODE = 1
  try { $text = & $exe @argv 2>$null | Select-Object -Last 1 } catch { return $null }
  if ($LASTEXITCODE -ne 0 -or -not $text) { return $null }
  try { return [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String("$text".Trim())) } catch { return $null }
}

function Find-Python {
  foreach ($name in 'py', 'python', 'python3') {
    if (-not (Get-Command $name -CommandType Application -ErrorAction SilentlyContinue)) { continue }
    $found = Test-Python $name $(if ($name -eq 'py') { @('-3') } else { @() })
    if ($found) { return $found }
  }
  # installed, but not on this terminal's PATH
  $folders = @("$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "$env:ProgramFiles\Python3*\python.exe")
  foreach ($file in @(Get-ChildItem -Path $folders -ErrorAction SilentlyContinue | Sort-Object { $_.VersionInfo.FileVersionRaw } -Descending)) {
    $found = Test-Python $file.FullName
    if ($found) { return $found }
  }
  return $null
}

$python = Find-Python
if (-not $python -and -not $NoInstall) {
  if (Get-Command winget -ErrorAction SilentlyContinue) {
    Write-Host 'Python 3.10+ not found: installing Python 3.12 with winget'
    winget install --id Python.Python.3.12 --exact --silent --scope user --accept-package-agreements --accept-source-agreements | Out-Host
    $python = Find-Python
  }
  if (-not $python) {
    Write-Host "Python 3.10+ not found: installing Python $release from python.org for this user"
    $setup = Join-Path $env:TEMP "embeddyn-python-$release.exe"
    try {
      [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
      $ProgressPreference = 'SilentlyContinue'          # the progress bar makes the download many times slower
      Invoke-WebRequest -UseBasicParsing -Uri "https://www.python.org/ftp/python/$release/python-$release-amd64.exe" -OutFile $setup -ErrorAction Stop
      $signature = Get-AuthenticodeSignature -LiteralPath $setup
      if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
        throw 'the downloaded installer is not signed by the Python Software Foundation'
      }
      $run = Start-Process -FilePath $setup -ArgumentList '/quiet', 'InstallAllUsers=0', 'PrependPath=1', 'Include_test=0' -Wait -PassThru
      if ($run.ExitCode -ne 0) { throw "the Python installer ended with code $($run.ExitCode)" }
    } catch {
      Write-Host "installing Python failed: $($_.Exception.Message)"
    } finally {
      Remove-Item -LiteralPath $setup -Force -ErrorAction SilentlyContinue
    }
    $python = Find-Python
  }
}
if (-not $python) { if (-not $NoInstall) { Write-Host 'Python could not be installed: get it from https://www.python.org, then start this again' }; exit 1 }
if ($Run) { & $python @Arguments; exit $LASTEXITCODE }
Write-Output $python
exit 0
