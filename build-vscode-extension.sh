#!/usr/bin/env bash
# Build the embeddyn VS Code extension.
#
#   ./build-vscode-extension.sh
#
# The VSIX is written to packaging/vscode/dist/embeddyn-vscode.vsix.
set -euo pipefail
cd "$(dirname "$0")"

case "${1:-}" in
  -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
  "") ;;
  *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
esac
if [ "$#" -gt 1 ]; then echo "unknown options: $* (see --help)" >&2; exit 2; fi

step() { printf '\n== %s ==\n' "$1"; }
have() { command -v "$1" >/dev/null 2>&1; }

step "Checking Node.js"
major=""
if have node; then major="$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || true)"; fi
if [ -z "$major" ] || [ "$major" -lt 20 ]; then
  echo "error: Node.js 20+ not found: install it from https://nodejs.org and run again" >&2
  exit 1
fi
echo "node $(node --version), npm $(npm --version)"

step "Checking the VS Code extension build dependencies"
lock_hash="$(node -e "console.log(require('node:crypto').createHash('sha256').update(require('node:fs').readFileSync('packaging/vscode/package-lock.json')).digest('hex'))")"
stamp_file="packaging/vscode/node_modules/.package-lock-sha256"
current_hash=""
if [ -f "$stamp_file" ]; then current_hash="$(cat "$stamp_file")"; fi
if [ "$current_hash" != "$lock_hash" ]; then
  npm --prefix packaging/vscode ci --ignore-scripts
  printf '%s' "$lock_hash" > "$stamp_file"
else
  echo "dependencies unchanged"
fi

step "Building the VSIX"
npm --prefix packaging/vscode run package:vsix

printf '\nBuilt %s\n' packaging/vscode/dist/embeddyn-vscode.vsix
