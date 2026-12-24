# Builds ../buses-f405.elf (arm-none-eabi-gcc, no vendor SDK): two CAN controllers and a chip on SPI, see main.c.
COMMON = ../devboards/common

../buses-f405.elf: main.c link.ld $(COMMON)/startup.c $(COMMON)/sections.ld build/as
	arm-none-eabi-gcc -Bbuild/ -mcpu=cortex-m4 -mthumb -Os -g -Wall -Wextra -ffreestanding -nostdlib -nostartfiles \
	    -L$(COMMON) -T link.ld -o $@ $(COMMON)/startup.c main.c -lgcc

build/as:
	mkdir -p build
	ln -sf "$$(command -v arm-none-eabi-as)" build/as
	ln -sf "$$(command -v arm-none-eabi-ld)" build/ld
