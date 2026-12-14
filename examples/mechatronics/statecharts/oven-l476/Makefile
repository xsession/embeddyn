# Builds ../oven-l476.elf with arm-none-eabi-gcc: first the C of the state machine, out of its drawing, then the program.
CC = arm-none-eabi-gcc
PYTHON ?= python3
CHSM_HOME ?= ../../../../externals/chsm
CFLAGS = -mcpu=cortex-m4 -mthumb -O1 -g -Wall -Wextra -ffreestanding -ffunction-sections -DOVEN_TRACE -DOVEN_TRACE_OWN -Ibuild
LDFLAGS = -nostdlib -T link.ld -Wl,--gc-sections
OUT = ../oven-l476.elf

# Some distro packages (e.g. Ubuntu 24.04 binutils-arm-none-eabi) lack the
# <prefix>/arm-none-eabi/bin/{as,ld} links gcc searches; provide them via -B.
TOOLBIN = build/toolbin

$(OUT): main.c startup.c link.ld build/oven.c $(TOOLBIN)/as
	$(CC) -B$(TOOLBIN)/ $(CFLAGS) $(LDFLAGS) -o $@ main.c startup.c build/oven*.c -lgcc

build/oven.c: ../oven.html
	mkdir -p build
	PYTHONPATH=$(CHSM_HOME) $(PYTHON) -m chsm generate $< -t c -n oven -o build

$(TOOLBIN)/as:
	mkdir -p $(TOOLBIN)
	ln -sf "$$(command -v arm-none-eabi-as)" $(TOOLBIN)/as
	ln -sf "$$(command -v arm-none-eabi-ld)" $(TOOLBIN)/ld
