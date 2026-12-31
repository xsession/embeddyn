#!/bin/sh
# Builds arm-joint-l476.elf from the sources in arm-joint-l476/. It needs make and arm-none-eabi-gcc.
set -e
make -C "$(dirname "$0")/arm-joint-l476" "$@"
