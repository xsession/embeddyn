#!/usr/bin/env sh
set -eu
cd -- "$(dirname -- "$0")"

if [ -n "${EMBEDDYN_PYTHON:-}" ]; then
    python=$EMBEDDYN_PYTHON
elif [ -x .venv/bin/python ]; then
    python=.venv/bin/python
else
    python=python3
fi

exec "$python" -m embeddyn.local.cli run "$@"
