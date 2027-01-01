#!/bin/sh
# Builds the seven .elf files from the folders beside it. It needs make and arm-none-eabi-gcc.
# Only machine-l476 belongs to this example alone: the others are copies: gantry-l476 of ../../spect-scanner, pet-l476 of ../../pet-scan, the other four of ../../ct-scan.
set -e
cd "$(dirname "$0")"
for board in machine scan generator table safety gantry pet; do
    make -C "$board-l476" "$@"
done
