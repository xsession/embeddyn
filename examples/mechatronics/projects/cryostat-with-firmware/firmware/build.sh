#!/bin/sh
# Builds cryo-controller.elf from the sources in cryo-controller/. It needs make and arm-none-eabi-gcc.
set -e
make -C "$(dirname "$0")/cryo-controller" "$@"
