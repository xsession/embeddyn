#!/bin/bash
# The tutorial's own Lab: data in ~/embeddyn-tutorial/data, workspace ~/embeddyn-tutorial, Renode from the user env,
# ngspice from NGSPICE_LIBRARY (set it when libngspice is not installed system-wide).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="${EMBEDDYN_HOME:-$(cd "$here/../.." && pwd)}"
user_env="${XDG_CONFIG_HOME:-$HOME/.config}/embeddyn/env.sh"
# shellcheck disable=SC1090
[ -f "$user_env" ] && . "$user_env"
export EMBEDDYN_LOCAL_DATA_DIR="$HOME/embeddyn-tutorial/data"
export EMBEDDYN_PARTS_DIR="$HOME/embeddyn-tutorial/data/parts"
mkdir -p "$EMBEDDYN_LOCAL_DATA_DIR"
cd "$HOME/embeddyn-tutorial"
# EMBEDDYN_PYTHON: another Python environment (one without embeddyn installed finds it in this checkout)
export PYTHONPATH="$repo${PYTHONPATH:+:$PYTHONPATH}"
exec "${EMBEDDYN_PYTHON:-$repo/.venv/bin/python}" -m embeddyn lab --port "${1:-8792}"
