# Builds ../cryo-controller.elf with arm-none-eabi-gcc (no SDK needed).
CC = arm-none-eabi-gcc
CFLAGS = -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard -O2 -g -Wall -Wextra -ffreestanding -ffunction-sections
OUT = ../cryo-controller.elf
TOOLBIN = build/toolbin

$(OUT): main.c startup.c link.ld $(TOOLBIN)/as
	$(CC) -B$(TOOLBIN)/ $(CFLAGS) -nostdlib -T link.ld -Wl,--gc-sections -o $@ main.c startup.c -lgcc

# Some distributions lack the links that gcc searches for.
$(TOOLBIN)/as:
	mkdir -p $(TOOLBIN)
	ln -sf "$$(command -v arm-none-eabi-as)" $(TOOLBIN)/as
	ln -sf "$$(command -v arm-none-eabi-ld)" $(TOOLBIN)/ld

clean:
	rm -f $(OUT) $(TOOLBIN)/as $(TOOLBIN)/ld
.PHONY: clean
