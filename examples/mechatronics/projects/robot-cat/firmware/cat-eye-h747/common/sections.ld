/* Sections shared by every board; the board's .ld gives MEMORY (FLASH, RAM) and includes this file. */
ENTRY(Reset_Handler)

SECTIONS
{
    .boot2 : { KEEP(*(.boot2)) } > FLASH          /* RP2040 only: second-stage boot loader, 256 bytes */
    .vectors : { KEEP(*(.vectors)) } > FLASH
    .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > FLASH
    _sidata = LOADADDR(.data);
    .data : { _sdata = .; *(.data*) . = ALIGN(4); _edata = .; } > RAM AT > FLASH
    .bss (NOLOAD) : { _sbss = .; *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .; } > RAM
    _estack = ORIGIN(RAM) + LENGTH(RAM);
    /DISCARD/ : { *(.ARM.exidx*) *(.comment) }
}
