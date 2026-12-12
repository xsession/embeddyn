#!/usr/bin/env bash
# Renode running build/firmware.elf on $MCU with a GDB server on :3333 (GDB_PORT). The core waits at the reset vector
# until a debugger connects: VS Code (F5, cortex-debug) or ./gdb.sh build/firmware.elf -ex "target remote :3333".
# The UART output goes to build/uart.txt (tail -f it). `quit` in the monitor ends the session.
set -euo pipefail
cd "$(dirname "$0")"
[ -f env.sh ] && . ./env.sh
mcu=${MCU:-atmega328p}
elf="$(pwd)/build/firmware.elf"
[ -f "$elf" ] || { echo "error: $elf is missing: run ./build.sh first" >&2; exit 1; }
uart=$(grep -o '"uart": *"[a-z0-9]*"' "../../embeddyn/agents/mcu_emu/profiles/$mcu.json" 2>/dev/null | grep -o '[a-z0-9]*"$' | tr -d '"')
uart=${uart:-usart0}
script="$(pwd)/build/debug.resc"
cat > "$script" <<RESC
mach create "$mcu"
machine LoadPlatformDescription @platforms/cpus/microchip/$mcu.repl
sysbus LoadELF @$elf
$uart CreateFileBackend @$(pwd)/build/uart.txt true
cpu ExecutionMode SingleStep
machine StartGdbServer ${GDB_PORT:-3333} true
RESC
echo "start Renode with $script"
cd "$RENODE_ROOT"
exec "$RENODE_BIN" --disable-xwt --console -e "include @$script"
