# Builds ../cat-eye-h747.elf (arm-none-eabi-gcc, no vendor SDK): image processing of the servo cat's camera, see main.c.
COMMON = $(firstword $(wildcard common) ../devboards/common)

../cat-eye-h747.elf: main.c link.ld $(COMMON)/startup.c $(COMMON)/sections.ld build/as
	arm-none-eabi-gcc -Bbuild/ -mcpu=cortex-m7 -mthumb -O2 -g -Wall -Wextra -ffreestanding -nostdlib -nostartfiles \
	    -L$(COMMON) -T link.ld -o $@ $(COMMON)/startup.c main.c -lgcc

build/as:
	mkdir -p build
	ln -sf "$$(command -v arm-none-eabi-as)" build/as
	ln -sf "$$(command -v arm-none-eabi-ld)" build/ld
