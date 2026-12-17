# Builds ../canopen-master-l476.elf and ../canopen-pump-l476.elf with arm-none-eabi-gcc: the CANopen module of CHSM
# on two STM32L476 that share a CAN bus (renode/canopen-chsm-l476.resc). The pump's dictionary comes from pump.eds.
CC = arm-none-eabi-gcc
PYTHON ?= python3
CHSM_HOME ?= ../../../../externals/chsm
C = $(CHSM_HOME)/languages/c
MODULES = $(C)/modules
CANOPEN = $(MODULES)/protocols/canopen
CFLAGS = -mcpu=cortex-m4 -mthumb -mfloat-abi=hard -mfpu=fpv4-sp-d16 -Os -g -Wall -Wextra -std=gnu11 -ffunction-sections -fdata-sections \
	-DCHSM_CFG_NO_DEBUG -DNDEBUG -I. -Ilibc -Ibuild -I$(C)/c_rf/inc -I$(MODULES)/interfaces/inc -I$(MODULES)/signal_classes_modules/inc -I$(CANOPEN)/inc
LDFLAGS = -nostdlib -T link.ld -Wl,--gc-sections
STACK = $(filter-out %/cbits.c %/cvalue.c,$(wildcard $(C)/c_rf/src/*.c)) $(wildcard $(CANOPEN)/src/*.c) $(MODULES)/interfaces/src/sys_if.c
COMMON = board.c startup.c $(STACK)
HEADERS = board.h $(wildcard $(CANOPEN)/inc/*.h)

# Some distro packages (e.g. Ubuntu 24.04 binutils-arm-none-eabi) lack the
# <prefix>/arm-none-eabi/bin/{as,ld} links gcc searches; provide them via -B.
TOOLBIN = build/toolbin

all: ../canopen-master-l476.elf ../canopen-pump-l476.elf

build/pump_od.c: pump.eds $(CANOPEN)/tools/co_od.py
	mkdir -p build
	$(PYTHON) $(CANOPEN)/tools/co_od.py pump.eds --out build

../canopen-pump-l476.elf: pump.c build/pump_od.c $(COMMON) $(HEADERS) link.ld $(TOOLBIN)/as
	$(CC) -B$(TOOLBIN)/ $(CFLAGS) $(LDFLAGS) -o $@ pump.c build/pump_od.c $(COMMON) -lgcc

../canopen-master-l476.elf: master.c $(COMMON) $(HEADERS) link.ld $(TOOLBIN)/as
	$(CC) -B$(TOOLBIN)/ $(CFLAGS) $(LDFLAGS) -o $@ master.c $(COMMON) -lgcc

$(TOOLBIN)/as:
	mkdir -p $(TOOLBIN)
	ln -sf "$$(command -v arm-none-eabi-as)" $(TOOLBIN)/as
	ln -sf "$$(command -v arm-none-eabi-ld)" $(TOOLBIN)/ld

.PHONY: all
