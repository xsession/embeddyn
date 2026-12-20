# Lecture 23's firmware for the NUCLEO-L476RG (Cortex-M4): ../re-demo.{elf,hex,bin} and ../homework/mystery.{elf,hex,bin}.
# -ffile-prefix-map keeps this computer's folders out of the debug information (the Strings tab would show them).
# Needs arm-none-eabi-gcc. `make` builds both; the built files are tracked so the lecture works without a compiler.
CC = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
CFLAGS = -mcpu=cortex-m4 -mthumb -Os -g -Wall -Wextra -ffreestanding -ffunction-sections -fdata-sections \
         -ffile-prefix-map=$(CURDIR)=. -fno-ident
LDFLAGS = -nostdlib -nostartfiles -Wl,--gc-sections -Wl,--build-id=none -T link.ld

all: ../re-demo.elf ../homework/mystery.elf

# Some distro packages lack <prefix>/arm-none-eabi/bin/{as,ld}; provide them via -B (as in the dev-board firmware).
TOOLBIN = build/toolbin
$(TOOLBIN)/as:
	mkdir -p $(TOOLBIN)
	ln -sf "$$(command -v arm-none-eabi-as)" $(TOOLBIN)/as
	ln -sf "$$(command -v arm-none-eabi-ld)" $(TOOLBIN)/ld

../re-demo.elf: re-demo.c startup.c uart.h link.ld Makefile $(TOOLBIN)/as
../homework/mystery.elf: mystery.c startup.c uart.h link.ld Makefile $(TOOLBIN)/as

../re-demo.elf ../homework/mystery.elf:
	$(CC) -B$(TOOLBIN)/ $(CFLAGS) $(LDFLAGS) -o $@ $(filter %.c,$^) -lgcc
	$(OBJCOPY) -O ihex $@ $(@:.elf=.hex)
	$(OBJCOPY) -O binary $@ $(@:.elf=.bin)

clean:
	rm -f ../re-demo.elf ../re-demo.hex ../re-demo.bin ../homework/mystery.elf ../homework/mystery.hex ../homework/mystery.bin
