<#
Build the embeddyn VS Code extension.

  .\build-vscode-extension.ps1

The VSIX is written to packaging\vscode\dist\embeddyn-vscode.vsix.
#>
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Step($text) { Write-Host "`n== $text ==" }
function Have($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }

Step 'Checking Node.js'
$major = 0
if (Have 'node') { $major = [int](node -p "process.versions.node.split('.')[0]") }
if ($major -lt 20) { throw 'Node.js 20+ not found: install it from https://nodejs.org and run again' }
Write-Host "node $(node --version), npm $(npm --version)"

Step 'Checking the VS Code extension build dependencies'
$lockFile = 'packaging\vscode\package-lock.json'
$lockHash = (Get-FileHash $lockFile -Algorithm SHA256).Hash.ToLowerInvariant()
$stampFile = 'packaging\vscode\node_modules\.package-lock-sha256'
$currentHash = if (Test-Path $stampFile) { (Get-Content $stampFile -Raw).Trim() } else { '' }
if ($currentHash -ne $lockHash) {
  npm --prefix packaging/vscode ci --ignore-scripts
  if ($LASTEXITCODE -ne 0) { throw 'npm ci failed' }
  Set-Content -Path $stampFile -Value $lockHash -NoNewline
} else {
  Write-Host 'dependencies unchanged'
}

Step 'Building the VSIX'
npm --prefix packaging/vscode run package:vsix
if ($LASTEXITCODE -ne 0) { throw 'VSIX build failed' }

$vsix = Get-ChildItem packaging\vscode\dist\*.vsix | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $vsix) { throw 'no VSIX was produced' }
Write-Host "`nBuilt $($vsix.FullName)"
