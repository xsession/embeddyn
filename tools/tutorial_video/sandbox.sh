#!/bin/bash
# sandbox.sh COMMAND...: run COMMAND with neutral paths, so that no real user name or folder shows in a recording.
#
#   HOME is /home/demo (the folder TUTVID_HOME on disk), this checkout is /home/demo/embeddyn, and every
#   "name=/real/path" of TUTVID_TOOLS appears as /home/demo/tools/name (Renode, toolchains, SDKs). The rest of the
#   file system is unchanged. Needs bwrap (bubblewrap); no root.
#
#   TUTVID_HOME=/big/disk/videos/home TUTVID_TOOLS="renode=/path/to/renode-tree gcc=/path/to/arm-gcc" \
#       tools/tutorial_video/sandbox.sh tools/tutorial_video/lab.sh 8771
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="${EMBEDDYN_HOME:-$(cd "$here/../.." && pwd)}"
home="${TUTVID_HOME:?TUTVID_HOME: the folder to show as /home/demo}"
mkdir -p "$home/embeddyn" "$home/tools"
args=(--dev-bind / / --tmpfs /home --bind "$home" /home/demo --bind "$repo" /home/demo/embeddyn
      --setenv HOME /home/demo --setenv USER demo --setenv LOGNAME demo --setenv HOSTNAME lab
      --setenv PS1 'demo@lab:\w$ '
      # the user's own XDG folders would show in the Lab's settings and caches: the demo home's instead
      --setenv XDG_CACHE_HOME /home/demo/.cache --setenv XDG_DATA_HOME /home/demo/.local/share
      --setenv XDG_CONFIG_HOME /home/demo/.config --setenv XDG_STATE_HOME /home/demo/.local/state)
for pair in ${TUTVID_TOOLS:-}; do
  mkdir -p "$home/tools/${pair%%=*}"
  args+=(--bind "${pair#*=}" "/home/demo/tools/${pair%%=*}")
done
cmd=("$@")
# a command given inside the checkout runs from its /home/demo path
[ "${cmd[0]#"$repo"/}" != "${cmd[0]}" ] && cmd[0]="/home/demo/embeddyn/${cmd[0]#"$repo"/}"
exec bwrap "${args[@]}" --chdir "${TUTVID_CWD:-/home/demo}" "${cmd[@]}"
