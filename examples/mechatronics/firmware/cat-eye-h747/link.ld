/* STM32H747, Cortex-M7: data in the AXI SRAM. The camera's DMA writes to SRAM1 in the D2 domain (0x30000000, main.c). */
MEMORY
{
    FLASH (rx) : ORIGIN = 0x08000000, LENGTH = 1024K
    RAM (rwx) : ORIGIN = 0x24000000, LENGTH = 512K
}
INCLUDE sections.ld
