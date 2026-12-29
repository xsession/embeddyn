# Builds ../flight-f405.elf (arm-none-eabi-gcc, no vendor SDK): the flight controller of drone.yaml, see main.c.
COMMON = ../../../firmware/devboards/common

../flight-f405.elf: main.c startup.c link.ld $(COMMON)/sections.ld build/as
	arm-none-eabi-gcc -Bbuild/ -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard -O2 -g -Wall -Wextra -ffreestanding -fno-math-errno \
	    -fsingle-precision-constant -nostdlib -nostartfiles -L$(COMMON) -T link.ld -o $@ startup.c main.c -lgcc

build/as:
	mkdir -p build
	ln -sf "$$(command -v arm-none-eabi-as)" build/as
	ln -sf "$$(command -v arm-none-eabi-ld)" build/ld
