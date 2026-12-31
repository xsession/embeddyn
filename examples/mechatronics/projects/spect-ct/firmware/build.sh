#!/bin/sh
# Builds the six .elf files from the folders beside it. It needs make and arm-none-eabi-gcc.
# Only hybrid-l476 belongs to this example alone: gantry-l476 is a copy of the one in ../spect-scanner, the other four are those of ../ct-scan.
set -e
cd "$(dirname "$0")"
for board in hybrid scan generator table safety gantry; do
    make -C "$board-l476" "$@"
done
