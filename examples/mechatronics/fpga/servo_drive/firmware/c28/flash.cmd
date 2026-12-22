/* F28M35H52C1, C28x side: program in flash, stack in M1, variables in L0-L3 (addresses in 16-bit words) */
-stack 0x380
MEMORY
{
PAGE 0:
   FLASH   : origin = 0x120000, length = 0x018000
   BEGIN   : origin = 0x13FFF0, length = 0x000002
PAGE 1:
   M1      : origin = 0x000400, length = 0x000400
   RAM     : origin = 0x008000, length = 0x004000
}
SECTIONS
{
   codestart   : > BEGIN, PAGE = 0
   .text       : > FLASH, PAGE = 0
   .cinit      : > FLASH, PAGE = 0
   .init_array : > FLASH, PAGE = 0
   .switch     : > FLASH, PAGE = 0
   .const      : > FLASH, PAGE = 0
   .stack      : > M1, PAGE = 1
   .bss        : > RAM, PAGE = 1
   .data       : > RAM, PAGE = 1
   .sysmem     : > RAM, PAGE = 1
}
