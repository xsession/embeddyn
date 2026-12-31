#!/bin/sh
# Builds laptop-ec.elf from the sources in laptop-ec/. It needs make and arm-none-eabi-gcc.
set -e
make -C "$(dirname "$0")/laptop-ec" "$@"
