#!/bin/sh
# Install this unpacked embeddyn build for your user (no root): the program in ~/.local/opt/embeddyn, the command
# `embeddyn` in ~/.local/bin, and an "Embeddyn Lab" menu entry.
#   ./install.sh                      install (or update) from this folder, then ask which modules you want
#   ./install.sh --modules LIST       only these modules, without asking: recommended, small, firmware, all, harness,rf, ...
#   ./install.sh --tools LIST         every workspace, and these tools: recommended, all, none, or names (renode,openocd,...)
#   ./install.sh --uninstall          remove it and its tools again; your projects, parts and settings are kept
# The tools (Renode, OpenOCD, GDB, Arm GCC, Node.js and the web tools the Lab shows) are downloaded from this version's
# release and checked against its SHA256SUMS; a "services" folder beside this script (archives + SHA256SUMS) is used
# instead, for a machine without internet. Later: Modules in the Lab, or `embeddyn modules list | install | remove`.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
target="$HOME/.local/opt/embeddyn"
bin="$HOME/.local/bin"

tools=""
modules=""
case "${1:-}" in
  --modules) modules="${2:-}"; [ -n "$modules" ] || { echo "--modules needs a list" >&2; exit 2; }; shift 2; set -- "$@" ;;
  --modules=*) modules="${1#--modules=}"; shift; set -- "$@" ;;
  --tools) tools="${2:-}"; [ -n "$tools" ] || { echo "--tools needs a list" >&2; exit 2; }; shift 2; set -- "$@" ;;
  --tools=*) tools="${1#--tools=}"; shift; set -- "$@" ;;
esac

case "${1:-}" in
  -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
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
if [ -x "$target/desktop/embeddyn-window" ]; then      # the Lab in its own window; in the browser where that cannot be
  start="s|^Exec=.*|Exec=$target/desktop/embeddyn-window $target/embeddyn|"
else                                                   # in the browser, with a terminal to stop it
  start="s|^Exec=.*|Exec=$target/embeddyn|; s|^Terminal=.*|Terminal=true|"
fi
sed "$start" "$target/share/embeddyn.desktop" > "$data/applications/embeddyn-standalone.desktop"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q "$data/applications" 2>/dev/null || true
echo "installed in $target; open Embeddyn Lab from the menu, or run 'embeddyn' for the Lab in the browser"
case ":$PATH:" in *":$bin:"*) ;; *) echo "note: add $bin to your PATH" ;; esac

# the modules: the workspaces the Lab shows, and the outside tools they need
offline=""
[ -f "$here/services/SHA256SUMS" ] && offline="$here/services"
if [ -n "$tools" ]; then
  if [ "$tools" != none ]; then
    set -- $(echo "$tools" | tr ',' ' ')
    if [ -n "$offline" ]; then set -- "$@" --from "$offline"; fi
    "$target/embeddyn" services install "$@" || echo "the tools were not all installed: run 'embeddyn services install $tools' again later" >&2
  fi
elif [ -z "$modules" ] && [ -t 0 ] && [ -t 1 ] && [ -z "$offline" ]; then
  "$target/embeddyn" modules choose || echo "not everything was installed: open Modules in the Lab to try again" >&2
else
  if [ -n "$modules" ]; then set -- "$modules" --only        # exactly these
  else modules=recommended; set -- recommended; fi           # nobody to ask: these, beside what was chosen before
  if [ -n "$offline" ]; then set -- "$@" --from "$offline"; fi
  "$target/embeddyn" modules install "$@" || echo "not everything was installed: open Modules in the Lab, or run 'embeddyn modules install $modules' again" >&2
fi
how_to_get() { echo "your distribution's package"; }
[ ! -f "$target/share/linux-packages.sh" ] || . "$target/share/linux-packages.sh"
if ! { ldconfig -p 2>/dev/null | grep -q libngspice; }; then
  echo "note: the analog parts need ngspice's library: $(how_to_get ngspice)"
fi
