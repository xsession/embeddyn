#!/bin/sh
# Builds haptic-panel-f405.elf from the sources in haptic-panel-f405/. It needs make and arm-none-eabi-gcc.
set -e
make -C "$(dirname "$0")/haptic-panel-f405" "$@"
