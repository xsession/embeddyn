#!/usr/bin/env bash
# embeddyn installer for macOS: this checkout for your user, no administrator password.
#
#   ./install-macos.sh                    `embeddyn`, `embeddyn-lab` in ~/.local/bin and "Embeddyn Lab" in ~/Applications
#   ./install-macos.sh --modules LIST     the same with only these modules and their tools (firmware, harness,rf, ...; the
#                                         list: python3 installer.py --list; to choose in a page: ./install.sh)
#   ./install-macos.sh --uninstall        remove what this script installed (projects and settings are kept)
#
# It keeps a virtual environment in ~/.local/share/embeddyn-app/venv with this checkout installed in editable mode (a
# `git pull` updates it; run the script again when dependencies change). The releases have no ready-made tools for macOS:
# what the web workspaces need is built from this checkout; Renode, OpenOCD, the Arm compiler and Node.js come from
# Homebrew or their makers, and the list says so.
set -euo pipefail
cd "$(dirname "$0")"
here="$(pwd -P)"
app_home="${XDG_DATA_HOME:-$HOME/.local/share}/embeddyn-app"
venv="$app_home/venv"
bin_dir="$HOME/.local/bin"
app="$HOME/Applications/Embeddyn Lab.app"
modules=""
uninstall=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --modules) modules="${2:?--modules needs a list}"; shift 2 ;;
    --modules=*) modules="${1#--modules=}"; shift ;;
    --uninstall) uninstall=1; shift ;;
    -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
    *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
done
step() { printf '\n== %s ==\n' "$1"; }
die() { echo "error: $*" >&2; exit 1; }

if [ "$uninstall" -eq 1 ]; then
  rm -f "$bin_dir/embeddyn" "$bin_dir/embeddyn-lab"
  rm -rf "$app_home" "$app"
  echo "embeddyn is removed. Projects, parts and data are kept."
  exit 0
fi

[ -f pyproject.toml ] && [ -d embeddyn/mechatronics/gui ] || die "run this from an embeddyn checkout"
python=""
for candidate in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys, venv; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then python="$candidate"; break; fi
done
[ -n "$python" ] || die "Python 3.10 or newer is needed: brew install python, or python.org"
extras="studio,pins,boards"
if [ -n "$modules" ]; then
  extras="$("$python" -m embeddyn.modules "$modules")" || exit 2
elif [ -e .git ] && [ ! -f externals/pin_configurator/run.py ]; then
  git submodule update --init externals/pin_configurator || true
fi

step "Creating $venv ($("$python" --version))"
mkdir -p "$app_home" "$bin_dir" "$HOME/Applications"
[ -x "$venv/bin/python" ] || "$python" -m venv "$venv"
"$venv/bin/python" -m pip install --upgrade pip >/dev/null
step "Installing this checkout ($(echo "$extras" | sed 's/,/ + /g'))"
# the build reads git metadata: trust this checkout for that step even when its folder belongs to another user
build_config="$(mktemp -d)"
trap 'rm -rf "$build_config"' EXIT
mkdir -p "$build_config/git"
printf '[safe]\n\tdirectory = %s\n' "$here" > "$build_config/git/config"
XDG_CONFIG_HOME="$build_config" "$venv/bin/python" -m pip install -e "${here}[$extras]"

# the launchers load this user's tool paths, and find Homebrew's programs when they are opened from the Finder
load='PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"; e="${XDG_CONFIG_HOME:-$HOME/.config}/embeddyn/env.sh"; [ -f "$e" ] && . "$e"'
printf '#!/bin/sh\n%s\nexec "%s" -m embeddyn "$@"\n' "$load" "$venv/bin/python" > "$bin_dir/embeddyn"
printf '#!/bin/sh\n%s\nexec "%s" -m embeddyn lab --open "$@"\n' "$load" "$venv/bin/python" > "$bin_dir/embeddyn-lab"
chmod 0755 "$bin_dir/embeddyn" "$bin_dir/embeddyn-lab"

rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
sips -s format icns packaging/icons/512x512.png --out "$app/Contents/Resources/embeddyn.icns" >/dev/null 2>&1 || true
printf '#!/bin/sh\nexec "%s"\n' "$bin_dir/embeddyn-lab" > "$app/Contents/MacOS/embeddyn-lab"
chmod 0755 "$app/Contents/MacOS/embeddyn-lab"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Embeddyn Lab</string>
<key>CFBundleIdentifier</key><string>dev.embeddyn.lab</string>
<key>CFBundleExecutable</key><string>embeddyn-lab</string>
<key>CFBundleIconFile</key><string>embeddyn</string>
<key>CFBundlePackageType</key><string>APPL</string>
</dict></plist>
PLIST

incomplete=0
if [ -n "$modules" ]; then
  step "Getting the tools of the modules"
  "$venv/bin/python" -m embeddyn modules install "$modules" --only || incomplete=1
fi
echo
echo "embeddyn is installed: $venv (editable: $here)"
echo "Start the Lab: embeddyn-lab, or Embeddyn Lab in ~/Applications    CLI: embeddyn --help"
case ":$PATH:" in *":$bin_dir:"*) ;; *) echo "note: add $bin_dir to PATH to run them from a terminal." ;; esac
if [ "$incomplete" -eq 1 ]; then
  echo "Some tools could not be installed (see above). Try again in the Lab under Modules, or: embeddyn modules install $modules" >&2
  exit 1
fi
