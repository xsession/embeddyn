#!/bin/sh
# Builds gantry-l476.elf and body-contour-l476.elf from the folders beside it. It needs make and arm-none-eabi-gcc.
set -e
cd "$(dirname "$0")"
make -C gantry-l476 "$@"
make -C body-contour-l476 "$@"
