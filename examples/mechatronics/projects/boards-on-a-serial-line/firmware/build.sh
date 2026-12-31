#!/bin/sh
# Builds serial-link-f405.elf from the sources in serial-link-f405/. It needs make and arm-none-eabi-gcc.
set -e
make -C "$(dirname "$0")/serial-link-f405" "$@"
