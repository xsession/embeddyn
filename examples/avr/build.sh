#!/usr/bin/env bash
# Build build/firmware.elf for $MCU from $PROGRAM_SOURCE (default: Renode's tools/avr/baremetal/$PROGRAM.c), -Og -g.
set -euo pipefail
cd "$(dirname "$0")"
[ -f env.sh ] && . ./env.sh
mcu=${MCU:-atmega328p}
src=${PROGRAM_SOURCE:-$RENODE_ROOT/tools/avr/baremetal/${PROGRAM:-timer_irq}.c}
mkdir -p build
"${AVR_BIN:+$AVR_BIN/}avr-gcc" -mmcu="$mcu" -DF_CPU=16000000UL -Og -g3 -std=gnu99 -I"$RENODE_ROOT/tools/avr/baremetal" \
    -o build/firmware.elf "$src"
echo "build/firmware.elf ($mcu, $src)"
