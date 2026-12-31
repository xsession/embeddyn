#!/usr/bin/env bash
# monitor.elf (or another program: ./build.sh mine.c), with what a debugger needs. RISCV_GCC names the compiler.
# The debugger loads the ELF file into the FPGA's memory. To put the program into the design itself, write hdl/riscv_memory.v:
# see docs/guides/soft-mcu-in-fpga.md.
set -e
cd "$(dirname "$0")"
for gcc in "$RISCV_GCC" riscv-none-elf-gcc riscv64-unknown-elf-gcc riscv32-unknown-elf-gcc; do
    [ -n "$gcc" ] && command -v "$gcc" >/dev/null && break
    gcc=
done
[ -n "$gcc" ] || { echo "No RISC-V compiler: set RISCV_GCC to the path of riscv-none-elf-gcc" >&2; exit 1; }
source="${1:-monitor.c}"
"$gcc" -march=rv32im -mabi=ilp32 ${OPTIMIZE:--Os} -g -Wall -Wextra -ffreestanding -nostartfiles -nostdlib "-ffile-prefix-map=$PWD=." \
    "-ffile-prefix-map=$(dirname "$(dirname "$(command -v "$gcc")")")=/gcc" \
    -T riscv_soc.ld -Wl,--no-warn-rwx-segments -o "$(basename "${source%.*}").elf" start.S "$source" -lgcc
