#!/bin/sh
# Builds cat-eye-h747.elf from the sources in cat-eye-h747/. It needs make and arm-none-eabi-gcc.
set -e
make -C "$(dirname "$0")/cat-eye-h747" "$@"
