#!/usr/bin/env bash
# embeddyn desktop starter (Linux/macOS): the Lab in its own window (Electron).
#
# Sets up the checkout's .venv (./run.sh --check) and Electron, then opens the desktop app. The Electron main process
# starts the Lab backend itself on a free loopback port with a private token, so nothing else needs to run.
#
#   ./starter-electron.sh             set up + launch (backend from .venv, or EMBEDDYN_PYTHON)
#   ./starter-electron.sh --check     set up only, do not launch
#   ./starter-electron.sh --packager  build the bundled backend (PyInstaller) + the installers into dist/electron/
#                                     (Linux: AppImage, .deb, .rpm, .tar.gz; macOS: .dmg); --packager deb for one
set -euo pipefail
cd "$(dirname "$0")"
here="$(pwd -P)"

MODE="run"
TARGETS=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --check) MODE="check"; shift ;;
    --packager) MODE="packager"; shift; while [ "$#" -gt 0 ] && [ "${1#-}" = "$1" ]; do TARGETS+=("$1"); shift; done ;;
    -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
    *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
done

step() { printf '\n== %s ==\n' "$1"; }
have() { command -v "$1" >/dev/null 2>&1; }
die() { echo "error: $*" >&2; exit 1; }

./run.sh --check
python="${EMBEDDYN_PYTHON:-$here/.venv/bin/python}"

step "Checking Node.js"
major=""
if have node; then major="$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || true)"; fi
if [ -z "$major" ] || [ "$major" -lt 20 ]; then
  echo "Node.js 20+ not found - installing..."
  if have brew; then brew install node
  elif have apt-get; then curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt-get install -y nodejs
  elif have dnf; then curl -fsSL https://rpm.nodesource.com/setup_22.x | sudo bash - && sudo dnf install -y nodejs
  elif have pacman; then sudo pacman -Sy --noconfirm nodejs-lts-jod npm
  else die "install Node.js 20+ from https://nodejs.org and run ./starter-electron.sh again"
  fi
fi
echo "node $(node --version), npm $(npm --version)"

step "Installing Electron"
if [ ! -x packaging/electron/node_modules/.bin/electron ] || [ packaging/electron/package-lock.json -nt packaging/electron/node_modules ]; then
  npm --prefix packaging/electron ci
fi

case "$MODE" in
  check)
    echo
    echo "Check complete - run ./starter-electron.sh to open the desktop app." ;;
  run)
    step "Starting the embeddyn desktop app"
    electron_args=()
    if [ "$(uname -s)" = "Linux" ]; then
      # Chromium's sandbox needs either unprivileged user namespaces (blocked by AppArmor on Ubuntu 23.10+) or a
      # chrome-sandbox helper owned by root with mode 4755 (impossible without sudo, and on NTFS/FAT/fuse checkouts at
      # all). Without either, Electron aborts with SIGTRAP; fall back to --no-sandbox. The window only loads the Lab
      # from its own loopback backend.
      sandbox="packaging/electron/node_modules/electron/dist/chrome-sandbox"
      userns_ok=1
      [ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null || echo 0)" = "1" ] && userns_ok=0
      [ "$(cat /proc/sys/kernel/unprivileged_userns_clone 2>/dev/null || echo 1)" = "0" ] && userns_ok=0
      suid_ok=0
      if [ -f "$sandbox" ] && [ "$(stat -c '%u %a' "$sandbox" 2>/dev/null)" = "0 4755" ]; then suid_ok=1; fi
      if [ "$suid_ok" = 0 ] && [ "$userns_ok" = 0 ]; then
        echo "note: Chromium sandbox unavailable here (user namespaces restricted, $sandbox not root-owned 4755);"
        echo "      starting with --no-sandbox. To keep the sandbox, run once (on a Linux filesystem, not NTFS):"
        echo "      sudo chown root:root $sandbox && sudo chmod 4755 $sandbox"
        electron_args+=(--no-sandbox)
      fi
    fi
    # Chromium's single-instance lock makes a Unix socket in a private dir under $TMPDIR and aborts (SIGTRAP) unless
    # that dir is owned by the user with mode 0700 - never true on NTFS/exFAT/fuse mounts (root-owned, 777). Give
    # Electron a temp dir that keeps Unix ownership; the backend gets the original TMPDIR back.
    electron_tmp="${TMPDIR:-/tmp}"
    if ! "$python" -c 'import socket, sys, tempfile, os, stat
d = tempfile.mkdtemp(dir=sys.argv[1])
try:
    os.chmod(d, 0o700); st = os.stat(d)
    assert st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode) == 0o700
    s = socket.socket(socket.AF_UNIX); s.bind(os.path.join(d, "s")); s.close()
finally:
    for f in os.listdir(d): os.unlink(os.path.join(d, f))
    os.rmdir(d)' "$electron_tmp" 2>/dev/null; then
      for candidate in "${XDG_RUNTIME_DIR:-}" /tmp /dev/shm; do
        if [ -n "$candidate" ] && [ -d "$candidate" ] && [ -w "$candidate" ]; then
          echo "note: $electron_tmp keeps no Unix ownership (Chromium needs it for its lock socket); Electron uses $candidate for its temp files."
          electron_tmp="$candidate"; break
        fi
      done
    fi
    EMBEDDYN_PYTHON="$python" EMBEDDYN_BACKEND_TMPDIR="${TMPDIR:-}" TMPDIR="$electron_tmp" \
      exec packaging/electron/node_modules/.bin/electron packaging/electron ${electron_args[@]+"${electron_args[@]}"} ;;
  packager)
    step "Building the bundled backend (PyInstaller)"
    "$python" -c 'import PyInstaller' 2>/dev/null || "$python" -m pip install pyinstaller
    "$python" packaging/build_desktop.py --clean --onedir --name embeddyn-studio-backend
    step "Building the installers"
    os_flag="--linux"; [ "$(uname -s)" = "Darwin" ] && os_flag="--mac"
    npm --prefix packaging/electron run dist -- "$os_flag" ${TARGETS[@]+"${TARGETS[@]}"}
    echo
    for built in dist/electron/*.AppImage dist/electron/*.deb dist/electron/*.rpm dist/electron/*.tar.gz dist/electron/*.dmg; do
      if [ -f "$built" ]; then echo "$built"; fi
    done ;;
esac
