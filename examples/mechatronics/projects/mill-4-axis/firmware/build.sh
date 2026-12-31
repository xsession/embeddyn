#!/bin/sh
# Builds grblhal-f446-4axis.elf from the sources in grblhal-f446-4axis/. It needs make and arm-none-eabi-gcc with newlib (tried with 15.2).
set -e
make -C "$(dirname "$0")/grblhal-f446-4axis" AXES=4 "$@"
