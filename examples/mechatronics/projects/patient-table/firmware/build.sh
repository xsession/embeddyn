#!/bin/sh
# Builds table-l476.elf and safety-l476.elf from the folders beside it. It needs make and arm-none-eabi-gcc.
set -e
cd "$(dirname "$0")"
make -C table-l476 "$@"
make -C safety-l476 "$@"
