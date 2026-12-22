/* F28M35H52C1, Cortex-M3 side: the M-Boot ROM starts the program at 0x00200030 */
MEMORY
{
    FLASH (rx) : ORIGIN = 0x00200030, LENGTH = 0x7FFD0
    RAM (rwx)  : ORIGIN = 0x20000000, LENGTH = 0x8000
}
SECTIONS
{
    .entry : { KEEP(*(.entry)) } > FLASH
    .vectors : ALIGN(0x200) { KEEP(*(.vectors)) } > FLASH
    .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > FLASH
    .data : ALIGN(4) { data_start = .; *(.data*) . = ALIGN(4); data_end = .; } > RAM AT > FLASH
    data_load = LOADADDR(.data);
    .bss (NOLOAD) : ALIGN(4) { bss_start = .; *(.bss*) *(COMMON) . = ALIGN(4); bss_end = .; } > RAM
    stack_top = ORIGIN(RAM) + LENGTH(RAM);
}
