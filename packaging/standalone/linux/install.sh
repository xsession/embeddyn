#!/bin/sh
# Install this unpacked embeddyn build for your user (no root): the program in ~/.local/opt/embeddyn, the command
# `embeddyn` in ~/.local/bin, and an "Embeddyn Lab" menu entry.
#   ./install.sh               install (or update) from this folder
#   ./install.sh --uninstall   remove it again; your projects, parts and settings are kept
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
target="$HOME/.local/opt/embeddyn"
bin="$HOME/.local/bin"

case "${1:-}" in
  -h|--help) sed -n '2,5p' "$0"; exit 0 ;;
  --uninstall)
    if [ "$here" = "$target" ]; then               # the shell keeps this file open: run from a copy outside $target
      copy="$(mktemp "${TMPDIR:-/tmp}/embeddyn-uninstall.XXXXXX")"
      cp "$0" "$copy"
      exec sh "$copy" --uninstall
    fi
    case "$0" in "${TMPDIR:-/tmp}"/embeddyn-uninstall.*) rm -f "$0" ;; esac
    rm -rf "$target"
    rm -f "$bin/embeddyn" "$data/applications/embeddyn-standalone.desktop" \
          "$data/icons/hicolor/512x512/apps/embeddyn.png" "$data/icons/hicolor/scalable/apps/embeddyn.svg"
    echo "embeddyn removed (projects, parts and settings are kept)"
    exit 0 ;;
  "") ;;
  *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
esac

[ -x "$here/embeddyn" ] || { echo "run install.sh from the unpacked embeddyn folder" >&2; exit 1; }
if [ "$here" != "$target" ]; then
  rm -rf "$target.new"
  mkdir -p "$target.new"
  cp -a "$here/." "$target.new/"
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
