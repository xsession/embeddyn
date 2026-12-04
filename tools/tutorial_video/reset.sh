#!/bin/bash
# A clean state for a take: no project folder, no saved part, a fresh Lab (and pin configurator) on the port.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
port="${1:-8792}"
work="${TUTVID_DIR:-/dev/shm/embeddyn-tutvid}"
mkdir -p "$work"
pid=$(ss -ltnp 2>/dev/null | grep ":$port " | grep -o 'pid=[0-9]*' | cut -d= -f2)
[ -n "$pid" ] && kill "$pid" && sleep 1.5
rm -rf "$HOME/embeddyn-tutorial/mspm0-motor" "$HOME/embeddyn-tutorial/uartnet-demo" "$HOME/embeddyn-tutorial/data/parts"
nohup "$here/lab.sh" "$port" > "$work/lab.log" 2>&1 &
for _ in $(seq 30); do curl -s "localhost:$port/api/health" >/dev/null && break; sleep 0.5; done
sid=$(cat "$work/sid" 2>/dev/null || true)
[ -n "$sid" ] && curl -s -X DELETE "${GECKODRIVER_URL:-http://localhost:4455}/session/$sid" >/dev/null
echo "Lab on http://127.0.0.1:$port/"
