#!/bin/sh
# Builds klipper-f407.elf from the sources in klipper-f407/. It needs make, python3 and arm-none-eabi-gcc (tried with 15.2).
set -e
make -C "$(dirname "$0")/klipper-f407" "$@"
