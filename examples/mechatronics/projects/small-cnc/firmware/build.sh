#!/bin/sh
# Builds grblhal-f446.elf from the sources in grblhal-f446/. It needs make and arm-none-eabi-gcc with newlib (tried with 15.2).
set -e
make -C "$(dirname "$0")/grblhal-f446" "$@"
