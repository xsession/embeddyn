/* F2806x: code and constants in flash, entered through the boot ROM (reset -> InitBoot -> 0x3F7FF6 -> c_int00). */
-stack 0x300
-heap 0x100
MEMORY
{
PAGE 0:
   FLASH   : origin = 0x3D8000, length = 0x01FF80
   BEGIN   : origin = 0x3F7FF6, length = 0x000002
PAGE 1:
   STACK   : origin = 0x000400, length = 0x000400    /* M1 */
   RAMD    : origin = 0x00E000, length = 0x004000    /* L6-L7 */
}
SECTIONS
{
   codestart : > BEGIN, PAGE = 0
   .text     : > FLASH, PAGE = 0
   .cinit    : > FLASH, PAGE = 0
   .init_array : > FLASH, PAGE = 0
   .switch   : > FLASH, PAGE = 0
   .const    : > FLASH, PAGE = 0
   .bss      : > RAMD, PAGE = 1
   .data     : > RAMD, PAGE = 1
   .sysmem   : > RAMD, PAGE = 1
   .stack    : > STACK, PAGE = 1
}
