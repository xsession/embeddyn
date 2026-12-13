# The motion panel's firmware: `make` builds ../motion_panel.elf. Needs arm-none-eabi-gcc.
CC = arm-none-eabi-gcc
COMMON = ../../../firmware/devboards/common
TOOLBIN = build/toolbin

../motion_panel.elf: main.c Makefile $(COMMON)/font5x7.h $(COMMON)/sections.ld
	mkdir -p $(TOOLBIN)
	ln -sf "$$(command -v arm-none-eabi-as)" $(TOOLBIN)/as
	ln -sf "$$(command -v arm-none-eabi-ld)" $(TOOLBIN)/ld
	printf 'MEMORY\n{\n    FLASH (rx) : ORIGIN = 0x08000000, LENGTH = 512K\n    RAM (rwx) : ORIGIN = 0x20000000, LENGTH = 128K\n}\nINCLUDE $(COMMON)/sections.ld\n' > build/motion_panel.ld
	$(CC) -B$(TOOLBIN)/ -mcpu=cortex-m4 -mthumb -Os -g -Wall -Wextra -ffreestanding -I$(COMMON) -nostdlib -nostartfiles -Wl,--entry=Reset_Handler \
	    -T build/motion_panel.ld -o $@ main.c -lgcc

clean:
	rm -rf build
