/* R5F100LE: 64 KB flash, RAM 0xFEF00-0xFFEDF (the register banks above). Code from 0xD8; constants from 0x2000,
 * where the near (16-bit) addresses reach them through the mirror at 0xF2000. */
MEMORY {
    VEC (r)    : ORIGIN = 0x0, LENGTH = 0x2
    OPT (r)    : ORIGIN = 0xC0, LENGTH = 0xE
    CODE (rx)  : ORIGIN = 0xD8, LENGTH = 0x1F28
    ROM (r)    : ORIGIN = 0x2000, LENGTH = 0xE000
    RAM (rw)   : ORIGIN = 0xFEF00, LENGTH = 0xFE0
}
SECTIONS {
    .vec : { KEEP(*(.vec)) } > VEC
    .option_bytes : { KEEP(*(.option_bytes)) } > OPT
    .text : { *(.text*) *(.lowtext) } > CODE
    .rodata : { *(.rodata*) *(.frodata*) } > ROM
    .data : { __data_start = .; *(.data*) . = ALIGN(2); __data_end = .; } > RAM AT > ROM
    __data_load = LOADADDR(.data);
    .bss : { __bss_start = .; *(.bss*) *(COMMON) . = ALIGN(2); __bss_end = .; } > RAM
    __stack = 0xFFEDE;
    __rl78_abs__ = 0;
}
