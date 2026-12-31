# Builds ../haptic-panel-f405.elf (arm-none-eabi-gcc, no vendor SDK): the shapes of a haptic panel, see main.c.
COMMON = $(firstword $(wildcard common) ../../firmware/devboards/common)

../haptic-panel-f405.elf: main.c link.ld $(COMMON)/startup.c $(COMMON)/sections.ld build/as
	arm-none-eabi-gcc -Bbuild/ -mcpu=cortex-m4 -mthumb -Os -g -Wall -Wextra -ffreestanding -nostdlib -nostartfiles \
	    -L$(COMMON) -T link.ld -o $@ $(COMMON)/startup.c main.c -lgcc

build/as:
	mkdir -p build
	ln -sf "$$(command -v arm-none-eabi-as)" build/as
	ln -sf "$$(command -v arm-none-eabi-ld)" build/ld
