#!/bin/sh
# Install embeddyn on Linux or macOS: opens a page in which you tick the modules you want. Options: installer.py --help
cd "$(dirname "$0")" || exit 1
for python in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$python" >/dev/null 2>&1 && "$python" -c 'import sys, venv; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    exec "$python" installer.py "$@"
  fi
done
echo "embeddyn needs Python 3.10 or newer with venv:" >&2
if [ "$(uname -s)" = Darwin ]; then echo "  brew install python    (or python.org)" >&2
else echo "  sudo apt install python3 python3-venv    (or your distribution's packages)" >&2; fi
exit 1
