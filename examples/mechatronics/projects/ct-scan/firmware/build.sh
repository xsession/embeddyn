#!/bin/sh
# Builds the four .elf files from the folders beside it. It needs make and arm-none-eabi-gcc.
# table-l476 and safety-l476 are copies of those in ../patient-table: the same table, the same safety node.
set -e
cd "$(dirname "$0")"
for board in scan generator table safety; do
    make -C "$board-l476" "$@"
done
