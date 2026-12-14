# Builds ../sensors-l476.elf with arm-none-eabi-gcc: CHSM's sensor machine with all its chips and the bus masters below it.
CC = arm-none-eabi-gcc
CHSM_HOME ?= ../../../externals/chsm
C = $(CHSM_HOME)/languages/c
MODULES = $(C)/modules
SENSOR = $(MODULES)/devices/sensor
BUSES = $(MODULES)/protocols/i2c_master $(MODULES)/protocols/spi_master
CFLAGS = -mcpu=cortex-m4 -mthumb -mfloat-abi=hard -mfpu=fpv4-sp-d16 -Os -g -Wall -Wextra -Wno-unused-parameter -std=gnu11 \
	-ffunction-sections -fdata-sections -DCHSM_CFG_NO_DEBUG -DNDEBUG -D'i2c_master_debug_log_func(...)=((void)0)' \
	-I. -Ilibc -I$(C)/c_rf/inc -I$(MODULES)/interfaces/inc -I$(MODULES)/signal_classes_modules/inc -I$(SENSOR)/inc $(BUSES:%=-I%/inc)
LDFLAGS = -nostdlib -T link.ld -Wl,--gc-sections
# CHIPS: only the chips of these files, for trying new ones (embeddyn.mechatronics.sensor_bench --with)
ifdef CHIPS
CHIP_SOURCES = $(CHIPS)
CFLAGS += -D'SENSOR_CHIP_LIST(X)=$(shell sed -n 's/^const sensor_chip_tst sensor_\([a-z0-9_]*\)_st .*/X(\1)/p' $(CHIPS))'
else
CHIP_SOURCES = $(wildcard $(SENSOR)/src/chips/*.c)
endif
SOURCES = main.c startup.c $(filter-out %/cbits.c %/cvalue.c,$(wildcard $(C)/c_rf/src/*.c)) $(wildcard $(SENSOR)/src/*.c) \
	$(CHIP_SOURCES) $(foreach b,$(BUSES),$(wildcard $(b)/src/*.c))
OUT = ../sensors-l476.elf

# Some distro packages (e.g. Ubuntu 24.04 binutils-arm-none-eabi) lack the
# <prefix>/arm-none-eabi/bin/{as,ld} links gcc searches; provide them via -B.
TOOLBIN = build/toolbin

$(OUT): $(SOURCES) $(wildcard $(SENSOR)/inc/*.h) link.ld $(TOOLBIN)/as
	$(CC) -B$(TOOLBIN)/ $(CFLAGS) $(LDFLAGS) -o $@ $(SOURCES) -lgcc

$(TOOLBIN)/as:
	mkdir -p $(TOOLBIN)
	ln -sf "$$(command -v arm-none-eabi-as)" $(TOOLBIN)/as
	ln -sf "$$(command -v arm-none-eabi-ld)" $(TOOLBIN)/ld
