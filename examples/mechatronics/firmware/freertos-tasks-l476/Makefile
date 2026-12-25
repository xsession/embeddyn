# Builds ../freertos-tasks-l476.elf with arm-none-eabi-gcc:  make FREERTOS=/path/to/FreeRTOS-Kernel
# The committed ELF was built with FreeRTOS Kernel V10.4.3 (MIT licence, Copyright (C) 2020 Amazon.com, Inc.).
FREERTOS ?= FreeRTOS-Kernel
CC = arm-none-eabi-gcc
CFLAGS = -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard -O2 -g -Wall -ffreestanding -fno-tree-loop-distribute-patterns \
	-ffunction-sections -I. -I$(FREERTOS)/include -I$(FREERTOS)/portable/GCC/ARM_CM4F $(if $(CLOCK),-DCORE_CLOCK_HZ=$(CLOCK)u) -ffile-prefix-map=$(FREERTOS)=FreeRTOS-Kernel
KERNEL = $(addprefix $(FREERTOS)/,tasks.c list.c queue.c portable/MemMang/heap_1.c portable/GCC/ARM_CM4F/port.c)
OUT ?= ../freertos-tasks-l476.elf
TOOLBIN = build/toolbin

$(OUT): main.c startup.c FreeRTOSConfig.h link.ld $(TOOLBIN)/as
	$(CC) -B$(TOOLBIN)/ $(CFLAGS) -nostdlib -T link.ld -Wl,--gc-sections -o $@ main.c startup.c $(KERNEL) -lgcc

$(TOOLBIN)/as:
	mkdir -p $(TOOLBIN)
	ln -sf "$$(command -v arm-none-eabi-as)" $(TOOLBIN)/as
	ln -sf "$$(command -v arm-none-eabi-ld)" $(TOOLBIN)/ld
