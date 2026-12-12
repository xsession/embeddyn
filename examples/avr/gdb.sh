#!/usr/bin/env bash
# avr-gdb from env.sh's AVR_GDB: cortex-debug's gdbPath points here, so VS Code needs no setup.
here="$(cd "$(dirname "$0")" && pwd)"
[ -f "$here/env.sh" ] && . "$here/env.sh"
exec "${AVR_GDB:-avr-gdb}" "$@"
