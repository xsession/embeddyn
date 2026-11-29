/* RP2040 boot stage 2: the boot ROM copies these 256 bytes to SRAM, checks their CRC and runs them. Flash is
 * memory-mapped already in the emulator, so this only sets VTOR to the vector table at 0x10000100 and jumps to
 * its reset handler. mkboot2.py pads it to 252 bytes and appends the CRC. */
    .syntax unified
    .cpu cortex-m0plus
    .thumb
    .section .text
    .global _boot2
_boot2:
    ldr r0, =0x10000100
    ldr r1, =0xE000ED08
    str r0, [r1]
    ldr r1, [r0]
    msr msp, r1
    ldr r1, [r0, #4]
    bx r1
    .ltorg
