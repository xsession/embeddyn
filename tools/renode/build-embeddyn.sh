#!/usr/bin/env bash
# Build the embeddyn Renode fork (the externals/renode submodule, branch
# merge-renode-1.17.1) into a self-contained portable package:
#
#   externals/renode/output/embeddyn-renode/renode[.exe]
#
# Hosts: Linux, macOS and Windows (Git Bash or MSYS2, with cmake and a MinGW
# gcc). A .NET 10 SDK is installed user-locally when the system one is older.
#
# Usage: tools/renode/build-embeddyn.sh [--force]
# Prints the built executable path on the last line.
#
# embeddyn finds the result by itself (devboards.renode_executable, run.ps1 and
# run.sh look in externals/renode/output/), so no environment setup is needed
# afterwards. To force this build over another Renode, point RENODE_BIN at it.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SRC="$REPO_ROOT/externals/renode"
DEST="$SRC/output/embeddyn-renode"
FORCE=false
[[ "${1:-}" == "--force" ]] && FORCE=true

case "$(uname -s)" in
    Linux*)  HOST=linux ;;
    Darwin*) HOST=osx ;;
    MINGW*|MSYS*|CYGWIN*) HOST=windows ;;
    *) echo "unsupported host $(uname -s)" >&2; exit 1 ;;
esac

[[ -f "$SRC/build.sh" && -d "$SRC/.git" || -f "$SRC/.git" ]] || {
    echo "externals/renode is not checked out: run git submodule update --init externals/renode" >&2
    exit 1
}
[[ -f "$SRC/.renode-root" ]] || { echo "$SRC does not look like a Renode checkout" >&2; exit 1; }

existing() {
    local exe
    for exe in "$DEST/renode.exe" "$DEST/renode" "$DEST/Renode.exe" "$DEST/Renode"; do
        [[ -f "$exe" ]] && { echo "$exe"; return 0; }
    done
    return 1
}
if ! $FORCE && exe="$(existing)"; then
    echo "embeddyn Renode is already built: $exe" >&2
    echo "$exe"
    exit 0
fi

step() { printf '\n==> %s\n' "$*"; }

# before the SDK download
for tool in git cmake; do
    command -v "$tool" >/dev/null 2>&1 || { echo "missing prerequisite: $tool" >&2; exit 1; }
done
if [[ $HOST == windows ]]; then
    command -v mingw32-make >/dev/null 2>&1 || command -v make >/dev/null 2>&1 \
        || { echo "missing prerequisite: MinGW make (mingw32-make) - install MSYS2/MinGW or add it to PATH" >&2; exit 1; }
    command -v gcc >/dev/null 2>&1 || { echo "missing prerequisite: gcc (MinGW)" >&2; exit 1; }
fi

# -- user-local toolchain -----------------------------------------------------------------
if [[ $HOST == windows ]]; then
    DATA_HOME="${LOCALAPPDATA:-$HOME/AppData/Local}/embeddyn"
    # .NET tools want native paths; PATH wants the MSYS form
    DATA_HOME_NATIVE="$(cygpath -w "$DATA_HOME" 2>/dev/null || echo "$DATA_HOME")"
    DATA_HOME_UNIX="$(cygpath -u "$DATA_HOME" 2>/dev/null || echo "$DATA_HOME")"
else
    DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/embeddyn"
    DATA_HOME_NATIVE="$DATA_HOME"
    DATA_HOME_UNIX="$DATA_HOME"
fi
DOTNET_DIR="$DATA_HOME/dotnet"
DOTNET_DIR_NATIVE="$(cygpath -w "$DOTNET_DIR" 2>/dev/null || echo "$DOTNET_DIR")"
DOTNET_DIR_UNIX="$(cygpath -u "$DOTNET_DIR" 2>/dev/null || echo "$DOTNET_DIR")"
mkdir -p "$DATA_HOME"

system_dotnet10=false
if command -v dotnet >/dev/null 2>&1 && dotnet --list-sdks 2>/dev/null | grep -q '^10\.'; then
    system_dotnet10=true
fi

if ! $system_dotnet10 && [[ ! -x "$DOTNET_DIR/dotnet" && ! -f "$DOTNET_DIR/dotnet.exe" ]]; then
    step "Installing .NET 10 SDK into $DOTNET_DIR"
    if [[ $HOST == windows ]]; then
        ps1="$DATA_HOME/dotnet-install.ps1"
        curl -sSfL https://dot.net/v1/dotnet-install.ps1 -o "$ps1"
        powershell -NoProfile -ExecutionPolicy Bypass -File "$(cygpath -w "$ps1")" \
            -Channel 10.0 -InstallDir "$(cygpath -w "$DOTNET_DIR")" -NoPath
    else
        sh="$DATA_HOME/dotnet-install.sh"
        curl -sSfL https://dot.net/v1/dotnet-install.sh -o "$sh"
        bash "$sh" --channel 10.0 --install-dir "$DOTNET_DIR" --no-path
    fi
fi

if [[ $system_dotnet10 != true ]]; then
    export DOTNET_ROOT="$DOTNET_DIR_NATIVE"
    export PATH="$DOTNET_DIR_UNIX:$PATH"
fi
export NUGET_PACKAGES="${NUGET_PACKAGES:-$DATA_HOME_NATIVE/nuget}"
export DOTNET_CLI_HOME="${DOTNET_CLI_HOME:-$DATA_HOME_NATIVE/dotnet-home}"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1
# Checkouts on volumes owned by another user trip git's ownership check.
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0='*'
mkdir -p "$NUGET_PACKAGES" "$DOTNET_CLI_HOME"

# -- build --------------------------------------------------------------------------------
cd "$SRC"
step "Building Renode ($HOST) - this takes a while on first run"
# --no-gui: no WPF/Xwt (keeps the build to the .NET SDK); -t: self-contained portable.
# RestoreSources: some machines have no nuget.org feed configured (only the VS
# offline packages), which fails the restore; pin the public feed for this build.
NUGET_SOURCE="${RENODE_NUGET_SOURCE:-https://api.nuget.org/v3/index.json}"
bash ./build.sh --no-gui -t -- "p:RestoreSources=$NUGET_SOURCE"

# -- unpack the portable package ----------------------------------------------------------
shopt -s nullglob
# Windows makes a .zip, Linux a .tar.gz (renode-<v>.linux-portable[-headless].tar.gz)
zips=( output/packages/renode-*-portable*.zip output/packages/renode-*portable*.tar.gz )
if [[ ${#zips[@]} -eq 0 ]]; then
    echo "build finished but no portable package is in output/packages" >&2
    exit 1
fi
zip="$(ls -t "${zips[@]}" | head -1)"
step "Unpacking $(basename "$zip")"

unpack_dir="$(mktemp -d "$SRC/output/unpack.XXXXXX")"
trap 'rm -rf "$unpack_dir"' EXIT
if [[ $zip == *.tar.gz ]]; then
    tar -xzf "$zip" -C "$unpack_dir"
elif command -v unzip >/dev/null 2>&1; then
    unzip -q "$zip" -d "$unpack_dir"
elif command -v python3 >/dev/null 2>&1; then
    python3 -m zipfile -e "$zip" "$unpack_dir"
elif command -v python >/dev/null 2>&1; then
    python -m zipfile -e "$zip" "$unpack_dir"
else
    tar -xf "$zip" -C "$unpack_dir"     # bsdtar (Windows/macOS) reads zip
fi

pkg=( "$unpack_dir"/renode*/ )                      # renode_<v>-portable or renode_<v>_portable
[[ -d "${pkg[0]}" ]] || { echo "the package has an unexpected layout" >&2; exit 1; }
rm -rf "$DEST"
mkdir -p "$SRC/output"
mv "${pkg[0]%/}" "$DEST"

exe="$(existing)" || { echo "the package has no renode executable" >&2; exit 1; }
step "Smoke test"
"$exe" --version | head -1

echo "embeddyn Renode fork built at $exe" >&2
echo "$exe"
