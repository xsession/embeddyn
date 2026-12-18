# make: build/chaser.elf for an STM32L476 (arm-none-eabi-gcc from PATH or ARM_GCC_PATH)
CC = $(if $(ARM_GCC_PATH),$(ARM_GCC_PATH)/,)arm-none-eabi-gcc
SIZE = $(if $(ARM_GCC_PATH),$(ARM_GCC_PATH)/,)arm-none-eabi-size
CFLAGS = -mcpu=cortex-m4 -mthumb -Og -g3 -Wall -Wextra -ffreestanding -ffunction-sections -fdata-sections
LDFLAGS = -nostdlib -nostartfiles -Wl,--gc-sections -T stm32l476.ld

build/chaser.elf: main.c startup.c stm32l476.ld Makefile
	@mkdir -p build
	$(CC) $(CFLAGS) $(LDFLAGS) -Wl,-Map=build/chaser.map -o $@ main.c startup.c -lgcc
	$(SIZE) $@

clean:
	rm -rf build
