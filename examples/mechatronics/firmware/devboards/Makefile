# The dev-board demo firmware: bin/<board>.elf for every board in the Lab's "Dev boards" category.
# Needs arm-none-eabi-gcc, riscv-none-elf-gcc (xPack) for the CH32V003, TI cl2000 (C2000_CGT) for the F28069
# and rl78-elf-gcc (RL78_GCC_HOME, GNU 15) for the RL78/G13 (no vendor SDK). `make` builds all; `make bin/<board>.elf` one.
CC = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
CFLAGS = -mthumb -Os -g -Wall -Wextra -ffreestanding -ffunction-sections -fdata-sections -Icommon
LDFLAGS = -nostdlib -nostartfiles -Wl,--gc-sections
COMMON = common/startup.c common/demo.c

# board:  source(s, + between)  cpu  flash-origin flash-length  ram-origin ram-length  [defines; DELAY scales the blink to the
# emulated clock: about half a second of virtual time per LED change]
BOARDS = nucleo_l476rg nucleo_l476rg_iks01a2 stm32l496g_disco stm32l0538_disco arduino_uno_q nrf52840_supermini raspberry_pi_pico \
         samd10_xplained_mini lp_mspm0g3507 lp_mspm0c1104 ek_lm3s2965 lpcxpresso812 frdm_kl05z sk_s7g2 ch32v003_board launchxl_f28069m launchxl_f28069m_fpga yrpbrl78g13 lm3s2110_can_device
nucleo_l476rg        = stm32.c      cortex-m4     0x08000000 1024K 0x20000000 96K  -DBOARD_NUCLEO_L476RG
nucleo_l476rg_iks01a2 = stm32.c+iks01a2.c cortex-m4 0x08000000 1024K 0x20000000 96K -DBOARD_NUCLEO_L476RG
stm32l496g_disco     = stm32.c+lcd_l496.c cortex-m4     0x08000000 1024K 0x20000000 256K -DBOARD_STM32L496G_DISCO
stm32l0538_disco     = stm32.c+epd_l053.c cortex-m0plus 0x08000000 64K   0x20000000 8K   -DBOARD_STM32L0538_DISCO
arduino_uno_q        = stm32.c+unoq_matrix.c cortex-m33    0x08000000 2048K 0x20000000 192K -DBOARD_ARDUINO_UNO_Q
nrf52840_supermini   = nrf52840.c   cortex-m4     0x00000000 1024K 0x20000000 256K
raspberry_pi_pico    = rp2040.c     cortex-m0plus 0x10000000 2048K 0x20000000 256K -DDELAY=120000
samd10_xplained_mini = samd10.c     cortex-m0plus 0x00000000 16K   0x20000000 4K   -DDELAY=15000
lp_mspm0g3507        = mspm0g3507.c cortex-m0plus 0x00000000 128K  0x20200000 32K  -DDELAY=150000
lp_mspm0c1104        = mspm0c1104.c cortex-m0plus 0x00000000 16K   0x20000000 1K   -DDELAY=110000
ek_lm3s2965          = lm3s2965.c   cortex-m3     0x00000000 256K  0x20000000 64K  -DDELAY=200000
lpcxpresso812        = lpc812.c     cortex-m0plus 0x00000000 16K   0x10000000 4K
frdm_kl05z           = mkl05z.c     cortex-m0plus 0x00000000 32K   0x1FFFFC00 4K
sk_s7g2              = s7g2.c       cortex-m4     0x00000000 4096K 0x1FFE0000 640K -DDELAY=2000000

all: $(BOARDS:%=bin/%.elf)

# Some distro packages lack <prefix>/arm-none-eabi/bin/{as,ld}; provide them via -B (as in ../rc-servo-l476).
TOOLBIN = build/toolbin
$(TOOLBIN)/as:
	mkdir -p $(TOOLBIN) bin
	ln -sf "$$(command -v arm-none-eabi-as)" $(TOOLBIN)/as
	ln -sf "$$(command -v arm-none-eabi-ld)" $(TOOLBIN)/ld

build/boot2_crc.S: boards/rp2040_boot2.S boards/mkboot2.py $(TOOLBIN)/as
	$(CC) -B$(TOOLBIN)/ -mcpu=cortex-m0plus -mthumb -c -o build/boot2.o boards/rp2040_boot2.S
	$(OBJCOPY) -O binary -j .text build/boot2.o build/boot2.bin
	python3 boards/mkboot2.py build/boot2.bin $@

define board_rule
bin/$(1).elf: Makefile common/startup.c common/demo.c common/board.h common/font5x7.h common/sections.ld boards/kinetis.ld $(addprefix boards/,$(subst +, ,$(word 1,$($(1))))) $(TOOLBIN)/as $(if $(filter raspberry_pi_pico,$(1)),build/boot2_crc.S)
	printf 'MEMORY\n{\n    FLASH (rx) : ORIGIN = %s, LENGTH = %s\n    RAM (rwx) : ORIGIN = %s, LENGTH = %s\n}\nINCLUDE %s\n' \
	    $(word 3,$($(1))) $(word 4,$($(1))) $(word 5,$($(1))) $(word 6,$($(1))) \
	    $(if $(filter frdm_kl05z,$(1)),boards/kinetis.ld,common/sections.ld) > build/$(1).ld
	$(CC) -B$(TOOLBIN)/ -mcpu=$(word 2,$($(1))) $(CFLAGS) $(word 7,$($(1))) $(LDFLAGS) -T build/$(1).ld \
	    -Wl,-Map=build/$(1).map -o $$@ $(COMMON) $(addprefix boards/,$(subst +, ,$(word 1,$($(1))))) \
	    $(if $(filter raspberry_pi_pico,$(1)),build/boot2_crc.S) -lgcc
endef
$(foreach b,$(filter-out ch32v003_board launchxl_f28069m launchxl_f28069m_fpga yrpbrl78g13 lm3s2110_can_device,$(BOARDS)),$(eval $(call board_rule,$(b))))

# The CAN device board of the LM3S2965 / LM3S8962 kits: its own program (volume buttons and LED over CAN), not the demo
bin/lm3s2110_can_device.elf: Makefile boards/lm3s2110_can.c common/startup.c common/board.h common/sections.ld $(TOOLBIN)/as
	printf 'MEMORY\n{\n    FLASH (rx) : ORIGIN = 0x00000000, LENGTH = 64K\n    RAM (rwx) : ORIGIN = 0x20000000, LENGTH = 16K\n}\nINCLUDE common/sections.ld\n' > build/lm3s2110_can_device.ld
	$(CC) -B$(TOOLBIN)/ -mcpu=cortex-m3 $(CFLAGS) $(LDFLAGS) -T build/lm3s2110_can_device.ld \
	    -Wl,-Map=build/lm3s2110_can_device.map -o $@ common/startup.c boards/lm3s2110_can.c -lgcc

# RISC-V (QingKe V2A, RV32EC): its own start-up and vector table; flash at 0 (aliased from 0x08000000)
RISCV_CC = $(firstword $(wildcard $(RISCV_GCC_HOME)/bin/riscv-none-elf-gcc) riscv-none-elf-gcc)
bin/ch32v003_board.elf: Makefile boards/ch32v003_start.S boards/ch32v003.c common/demo.c common/board.h common/sections.ld
	mkdir -p build bin
	printf 'MEMORY\n{\n    FLASH (rx) : ORIGIN = 0x00000000, LENGTH = 16K\n    RAM (rwx) : ORIGIN = 0x20000000, LENGTH = 2K\n}\nINCLUDE common/sections.ld\n' > build/ch32v003_board.ld
	$(RISCV_CC) -march=rv32ec_zicsr -mabi=ilp32e -Os -g -Wall -Wextra -ffreestanding -ffunction-sections -fdata-sections \
	    -Icommon -DDELAY=1000000 $(LDFLAGS) -Wl,--entry=vectors -Wl,--defsym=__global_pointer$$=_sdata+0x800 -T build/ch32v003_board.ld \
	    -Wl,-Map=build/ch32v003_board.map -o $@ boards/ch32v003_start.S common/demo.c boards/ch32v003.c -lgcc

# TI C28x (EABI): the boot ROM enters at 0x3F7FF6 (codestart), the run-time library's c_int00 calls main
C2000_CGT ?= /opt/ti/ti-cgt-c2000
bin/launchxl_f28069m.elf: Makefile boards/f28069.c boards/f28069_codestart.asm boards/f28069_flash.cmd common/demo.c common/board.h
	mkdir -p build bin
	$(C2000_CGT)/bin/cl2000 -v28 --float_support=fpu32 --abi=eabi --c99 -O2 -q --gcc -DDELAY=30000 \
	    --obj_directory=build -I$(C2000_CGT)/include -Icommon common/demo.c boards/f28069.c \
	    boards/f28069_codestart.asm -z --retain="*(codestart)" -m build/launchxl_f28069m.map -o $@ \
	    -i$(C2000_CGT)/lib boards/f28069_flash.cmd -lrts2800_fpu32_eabi.lib

# The same board with a Spartan-6 on SPI-A (examples/mechatronics/fpga/spi_bridge): its own program, not the demo
bin/launchxl_f28069m_fpga.elf: Makefile boards/f28069.c boards/f28069_fpga.c boards/f28069_codestart.asm boards/f28069_flash.cmd common/board.h
	mkdir -p build bin
	$(C2000_CGT)/bin/cl2000 -v28 --float_support=fpu32 --abi=eabi --c99 -O2 -q --gcc -DDELAY=4000 \
	    --obj_directory=build -I$(C2000_CGT)/include -Icommon boards/f28069_fpga.c boards/f28069.c \
	    boards/f28069_codestart.asm -z --retain="*(codestart)" -m build/launchxl_f28069m_fpga.map -o $@ \
	    -i$(C2000_CGT)/lib boards/f28069_flash.cmd -lrts2800_fpu32_eabi.lib

# Renesas RL78 (RL78/G13): GNU rl78-elf-gcc, its own start-up, option bytes and memory layout; libgcc's 32-bit
# division uses the on-chip multiplier/divider (-mcpu=g13)
RL78_CC = $(firstword $(wildcard $(RL78_GCC_HOME)/bin/rl78-elf-gcc) rl78-elf-gcc)
bin/yrpbrl78g13.elf: Makefile boards/rl78g13.c boards/rl78g13_start.S boards/rl78g13.ld common/demo.c common/board.h
	mkdir -p build bin
	$(RL78_CC) -mcpu=g13 -Os -g -Wall -Wextra -Wno-array-bounds -ffreestanding -ffunction-sections -fdata-sections -Icommon \
	    -DDELAY=1500000 -nostdlib -Wl,--gc-sections -T boards/rl78g13.ld -Wl,-Map=build/yrpbrl78g13.map -o $@ \
	    boards/rl78g13_start.S common/demo.c boards/rl78g13.c -lgcc

clean:
	rm -f build/*.o build/*.bin build/*.ld build/*.map build/boot2_crc.S
.PHONY: all clean
