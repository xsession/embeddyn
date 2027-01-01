#!/bin/sh
# Builds the three .elf files from the folders beside it. It needs make and arm-none-eabi-gcc.
# Only pet-l476 belongs to this example alone: the other two are those of ../patient-table.
set -e
cd "$(dirname "$0")"
for board in pet table safety; do
    make -C "$board-l476" "$@"
done
