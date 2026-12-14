#!/usr/bin/env bash
# embeddyn launcher (Linux/macOS): sets this checkout up when needed, then starts the Lab in the browser.
#
#   ./run.sh                     set up (first time) + start the Lab, open http://127.0.0.1:8710
#   ./run.sh --check             set up only, do not start
#   ./run.sh --profile full      set up with another bootstrap profile (studio, full, dev, rf)
#   ./run.sh [lab options]       e.g. ./run.sh --port 8800 examples/mechatronics/rc-servo-lab.yaml
#
# Setup = python3 bootstrap.py bootstrap --profile studio (a .venv with the Lab's Python packages) and the
# pin configurator submodule. EMBEDDYN_PYTHON picks another Python environment; EMBEDDYN_PORT another port.
set -euo pipefail
cd "$(dirname "$0")"
# this user's tool paths (Renode, toolchains): python -m embeddyn.mechatronics.devboards user-env
user_env="${XDG_CONFIG_HOME:-$HOME/.config}/embeddyn/env.sh"
# shellcheck disable=SC1090
[ -f "$user_env" ] && . "$user_env"

CHECK=0
PROFILE="${EMBEDDYN_PROFILE:-studio}"
ARGS=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --check) CHECK=1; shift ;;
    --profile) PROFILE="${2:?--profile needs a name}"; shift 2 ;;
    -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
    *) ARGS+=("$1"); shift ;;
  esac
done

step() { printf '\n== %s ==\n' "$1"; }
have() { command -v "$1" >/dev/null 2>&1; }
die() { echo "error: $*" >&2; exit 1; }

find_python() {
  for candidate in python3.13 python3.12 python3.11 python3.10 python3; do
    if have "$candidate" && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
      echo "$candidate"; return 0
    fi
  done
  return 1
}

install_python() {
  echo "Python 3.10+ not found - installing..."
  if have brew; then brew install python@3.12
  elif have apt-get; then sudo apt-get update && sudo apt-get install -y python3 python3-venv python3-pip
  elif have dnf; then sudo dnf install -y python3 python3-pip
  elif have pacman; then sudo pacman -Sy --noconfirm python python-pip
  elif have zypper; then sudo zypper install -y python312 python312-pip
  else die "no supported package manager (brew/apt/dnf/pacman/zypper): install Python 3.10+ and run ./run.sh again"
  fi
}

if [ -n "${EMBEDDYN_PYTHON:-}" ]; then
  python="$EMBEDDYN_PYTHON"
  step "Using $python"
else
  step "Checking prerequisites"
  system_python="$(find_python || true)"
  if [ -z "$system_python" ]; then install_python; system_python="$(find_python)" || die "Python 3.10+ is still missing"; fi
  echo "$("$system_python" --version)"
  have git || die "git not found on PATH: install Git and run ./run.sh again"

  python=.venv/bin/python
  if [ ! -x "$python" ] || ! "$python" -c 'import fastapi, flask' 2>/dev/null; then
    step "Setting up the '$PROFILE' profile (.venv)"
    "$system_python" bootstrap.py bootstrap --profile "$PROFILE" --no-sync --skip-doctor
  fi
fi

if [ -d .git ] || [ -f .git ]; then
  if [ ! -f externals/pin_configurator/run.py ]; then
    step "Fetching the pin configurator"
    git submodule update --init --recursive externals/pin_configurator || echo "note: could not fetch it; the Pins workspace will say how"
  fi
  if [ ! -f externals/openhdl-designer/pnpm-workspace.yaml ]; then
    step "Fetching OpenHDL Designer"
    git submodule update --init --recursive externals/openhdl-designer || echo "note: could not fetch it; the HDL workspace will say how"
  fi
  if [ ! -f externals/route_core/apps/studio/server/main.mjs ]; then
    step "Fetching RouteCore"
    git submodule update --init --recursive externals/route_core || echo "note: could not fetch it; the Harness workspace will say how"
  fi
  if [ ! -f externals/astro_ui_designer/launch-designer.mjs ]; then
    step "Fetching the UI designer"
    git submodule update --init --recursive externals/astro_ui_designer || echo "note: could not fetch it; the UI workspace will say how"
  fi
fi

# the pinned Renode fork build (tools/renode/build-embeddyn.sh) when there is one
if [ -z "${RENODE_BIN:-}" ] && [ "${EMBEDDYN_RENODE:-1}" != "0" ]; then
  for candidate in externals/renode/output/embeddyn-renode/renode \
                  externals/renode/output/embeddyn-renode/Renode \
                  externals/renode/output/bin/Release/renode \
                  externals/renode/output/bin/Release/Renode; do
    if [ -f "$candidate" ]; then
      export RENODE_BIN="$PWD/$candidate"
      echo "RENODE_BIN=$RENODE_BIN (embeddyn Renode fork)"
      break
    fi
  done
  if [ -z "${RENODE_BIN:-}" ] && ! command -v renode >/dev/null 2>&1 && ! command -v Renode >/dev/null 2>&1; then
    echo "note: no Renode found - build the embeddyn fork with tools/renode/build-embeddyn.sh or set RENODE_BIN"
  fi
fi

"$python" -c 'import embeddyn.mechatronics.gui.server' || die "the Lab does not import with $python (run ./run.sh --check again)"

if [ "$CHECK" -eq 1 ]; then
  echo
  echo "Check complete - run ./run.sh (without --check) to start the Lab."
  exit 0
fi

step "Starting embeddyn Lab"
exec "$python" -m embeddyn lab --port "${EMBEDDYN_PORT:-8710}" --open ${ARGS[@]+"${ARGS[@]}"}
