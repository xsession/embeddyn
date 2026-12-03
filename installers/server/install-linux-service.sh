#!/bin/sh
# Run embeddyn Lab as a systemd *user* service (starts at login; `loginctl enable-linger` keeps it without one).
#
#   ./install-linux-service.sh                 install + start on 127.0.0.1:8710
#   ./install-linux-service.sh --port 8800     another port
#   ./install-linux-service.sh --remote        listen on 0.0.0.0, with an access token (printed, kept in a file)
#   ./install-linux-service.sh --uninstall
#
# The Python that runs it: EMBEDDYN_PYTHON, else the checkout's .venv, else ~/.local/share/embeddyn-app/venv
# (./install-linux.sh). Logs: journalctl --user -u embeddyn-lab
set -eu
root="$(cd "$(dirname "$0")/../.." && pwd -P)"
unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
conf_dir="${XDG_CONFIG_HOME:-$HOME/.config}/embeddyn"
env_file="$conf_dir/lab-server.env"
token_file="$conf_dir/lab.token"
port=8710
host=127.0.0.1

while [ "$#" -gt 0 ]; do
  case "$1" in
    --port) port="${2:?--port needs a number}"; shift 2 ;;
    --remote) host=0.0.0.0; shift ;;
    --uninstall)
      systemctl --user disable --now embeddyn-lab.service 2>/dev/null || true
      rm -f "$unit_dir/embeddyn-lab.service"
      systemctl --user daemon-reload 2>/dev/null || true
      echo "embeddyn Lab service removed (settings kept in $conf_dir)."
      exit 0 ;;
    -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

python="${EMBEDDYN_PYTHON:-}"
[ -n "$python" ] || { [ -x "$root/.venv/bin/python" ] && python="$root/.venv/bin/python"; } || true
[ -n "$python" ] || python="${XDG_DATA_HOME:-$HOME/.local/share}/embeddyn-app/venv/bin/python"
[ -x "$python" ] || { echo "no embeddyn Python found: run ./run.sh --check or ./install-linux.sh first, or set EMBEDDYN_PYTHON" >&2; exit 1; }
pythonpath=""   # a Python that has embeddyn only from this checkout's folder (not installed): point it there
if ! (cd / && "$python" -c 'import embeddyn.mechatronics.gui.server' 2>/dev/null); then
  (cd / && PYTHONPATH="$root" "$python" -c 'import embeddyn.mechatronics.gui.server') || { echo "$python cannot import embeddyn" >&2; exit 1; }
  pythonpath="Environment=PYTHONPATH=$root"
fi
command -v systemctl >/dev/null 2>&1 || { echo "systemd is required (run 'embeddyn lab' another way)" >&2; exit 1; }

mkdir -p "$unit_dir" "$conf_dir"
umask 077
remote=""
if [ "$host" != "127.0.0.1" ]; then
  remote="--allow-remote --token-file $token_file"
  [ -s "$token_file" ] || "$python" -c 'import secrets; print(secrets.token_hex(24))' > "$token_file"
fi
cat > "$env_file" <<ENV
EMBEDDYN_LAB_HOST=$host
EMBEDDYN_LAB_PORT=$port
ENV
umask 022
cat > "$unit_dir/embeddyn-lab.service" <<UNIT
[Unit]
Description=embeddyn Lab (mechatronic co-simulation and embedded emulation)
After=network.target

[Service]
Type=simple
EnvironmentFile=$env_file
$pythonpath
WorkingDirectory=$HOME
ExecStart=$python -m embeddyn lab --host \${EMBEDDYN_LAB_HOST} --port \${EMBEDDYN_LAB_PORT} $remote
Restart=on-failure
RestartSec=3
NoNewPrivileges=yes

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable embeddyn-lab.service >/dev/null
systemctl --user restart embeddyn-lab.service
sleep 1
systemctl --user --no-pager --lines=0 status embeddyn-lab.service | head -3 || true
shown="$host"; [ "$host" = "0.0.0.0" ] && shown="$(hostname -f 2>/dev/null || hostname)"
if [ -n "$remote" ]; then
  echo "embeddyn Lab: http://$shown:$port/?token=$(cat "$token_file")   (token in $token_file)"
  echo "Put a TLS reverse proxy in front of it before exposing it beyond a trusted network."
else
  echo "embeddyn Lab: http://127.0.0.1:$port/"
fi
