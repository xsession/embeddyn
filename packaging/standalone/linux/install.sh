#!/bin/sh
# Install this unpacked embeddyn build for your user (no root): the program in ~/.local/opt/embeddyn, the command
# `embeddyn` in ~/.local/bin, and an "Embeddyn Lab" menu entry.
#   ./install.sh                      install (or update) from this folder, then the recommended outside tools
#   ./install.sh --tools LIST         which tools: recommended (default), all, none, or names (renode,openocd,...)
#   ./install.sh --uninstall          remove it and its tools again; your projects, parts and settings are kept
# The tools (Renode, OpenOCD, GDB, Arm GCC, Node.js and the web tools the Lab shows) are downloaded from this version's
# release and checked against its SHA256SUMS; a "services" folder beside this script (archives + SHA256SUMS) is used
# instead, for a machine without internet. Later: `embeddyn services list | install | remove`.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
target="$HOME/.local/opt/embeddyn"
bin="$HOME/.local/bin"

tools=recommended
case "${1:-}" in
  --tools) tools="${2:-}"; [ -n "$tools" ] || { echo "--tools needs a list" >&2; exit 2; }; shift 2; set -- "$@" ;;
  --tools=*) tools="${1#--tools=}"; shift; set -- "$@" ;;
esac

case "${1:-}" in
  -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
  --uninstall)
    if [ "$here" = "$target" ]; then               # the shell keeps this file open: run from a copy outside $target
      copy="$(mktemp "${TMPDIR:-/tmp}/embeddyn-uninstall.XXXXXX")"
      cp "$0" "$copy"
      exec sh "$copy" --uninstall
    fi
    case "$0" in "${TMPDIR:-/tmp}"/embeddyn-uninstall.*) rm -f "$0" ;; esac
    [ -x "$target/embeddyn" ] && "$target/embeddyn" services remove all >/dev/null 2>&1 || true
    rm -rf "$target"
    rm -f "$bin/embeddyn" "$data/applications/embeddyn-standalone.desktop" \
          "$data/icons/hicolor/512x512/apps/embeddyn.png" "$data/icons/hicolor/scalable/apps/embeddyn.svg"
    echo "embeddyn and its tools removed (projects, parts and settings are kept)"
    exit 0 ;;
  "") ;;
  *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
esac

[ -x "$here/embeddyn" ] || { echo "run install.sh from the unpacked embeddyn folder" >&2; exit 1; }
if [ "$here" != "$target" ]; then
  rm -rf "$target.new"
  mkdir -p "$target.new"
  (cd "$here" && tar --exclude=./services -cf - .) | (cd "$target.new" && tar -xf -)   # not the offline tools folder
  rm -rf "$target"
  mv "$target.new" "$target"
fi
mkdir -p "$bin" "$data/applications" "$data/icons/hicolor/512x512/apps" "$data/icons/hicolor/scalable/apps"
ln -sf "$target/embeddyn" "$bin/embeddyn"
cp "$target/share/embeddyn.png" "$data/icons/hicolor/512x512/apps/embeddyn.png" 2>/dev/null || true
cp "$target/share/embeddyn.svg" "$data/icons/hicolor/scalable/apps/embeddyn.svg" 2>/dev/null || true
sed "s|^Exec=.*|Exec=$target/embeddyn|" "$target/share/embeddyn.desktop" > "$data/applications/embeddyn-standalone.desktop"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q "$data/applications" 2>/dev/null || true
echo "installed in $target; run 'embeddyn' (or the Embeddyn Lab menu entry)"
case ":$PATH:" in *":$bin:"*) ;; *) echo "note: add $bin to your PATH" ;; esac

# the outside tools the Lab runs
if [ "$tools" = recommended ] && [ -t 0 ]; then
  printf 'Install the recommended tools too (Renode, OpenOCD, GDB, Arm GCC, Node.js, the web tools; about 1 GB download)? [Y/n] '
  read -r answer || answer=n
  case "$answer" in n*|N*) tools=none ;; esac
fi
if [ "$tools" != none ]; then
  set -- $(echo "$tools" | tr ',' ' ')
  if [ -f "$here/services/SHA256SUMS" ]; then set -- "$@" --from "$here/services"; fi
  if ! "$target/embeddyn" services install "$@"; then
    echo "the tools were not all installed: run 'embeddyn services install $tools' again later" >&2
  fi
else
  echo "no tools installed: 'embeddyn services install' adds them later"
fi
if ! { ldconfig -p 2>/dev/null | grep -q libngspice; }; then
  echo "note: the analog parts need ngspice's library: sudo apt install libngspice0 (or your distribution's package)"
fi
