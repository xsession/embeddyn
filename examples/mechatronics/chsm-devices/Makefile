# Builds ../chsm-devices-l476.elf with arm-none-eabi-gcc: the device modules of CHSM that are finished, as they are,
# with the I2C and SPI masters below them. tests/mechatronics/test_chsm_device_modules.py runs it against the chips' models.
CC = arm-none-eabi-gcc
CHSM_HOME ?= ../../../externals/chsm
C = $(CHSM_HOME)/languages/c
MODULES = $(C)/modules
DEVICES = $(MODULES)/devices/adc/ltc2471 $(MODULES)/devices/temperature/lm73 $(MODULES)/devices/humidity/sht30 \
	$(MODULES)/devices/temperature/tmp468 $(MODULES)/devices/memory/fram \
	$(MODULES)/devices/dac/dac8565
# the modules' debug hooks print nothing here
QUIET = i2c_master spi_master ltc2471 lm73 sht30 tmp468 fram dac8565
CFLAGS = -mcpu=cortex-m4 -mthumb -mfloat-abi=hard -mfpu=fpv4-sp-d16 -Os -g -Wall -Wno-unused-parameter -Wno-unused-variable -std=gnu11 \
	-ffunction-sections -fdata-sections -DCHSM_CFG_NO_DEBUG -DNDEBUG $(foreach m,$(QUIET),-D'$(m)_debug_log_func(...)=((void)0)') \
	-I. -Ilibc -I$(C)/c_rf/inc -I$(MODULES)/interfaces/inc -I$(MODULES)/signal_classes_modules/inc \
	-I$(MODULES)/protocols/i2c_master/inc -I$(MODULES)/protocols/spi_master/inc $(DEVICES:%=-I%/inc)
LDFLAGS = -nostdlib -T link.ld -Wl,--gc-sections
SOURCES = main.c startup.c $(filter-out %/cbits.c %/cvalue.c,$(wildcard $(C)/c_rf/src/*.c)) \
	$(wildcard $(MODULES)/protocols/i2c_master/src/*.c) $(wildcard $(MODULES)/protocols/spi_master/src/*.c) $(foreach d,$(DEVICES),$(wildcard $(d)/src/*.c))
OUT = ../chsm-devices-l476.elf

# Some distro packages (e.g. Ubuntu 24.04 binutils-arm-none-eabi) lack the
# <prefix>/arm-none-eabi/bin/{as,ld} links gcc searches; provide them via -B.
TOOLBIN = build/toolbin

$(OUT): $(SOURCES) link.ld $(TOOLBIN)/as
	$(CC) -B$(TOOLBIN)/ $(CFLAGS) $(LDFLAGS) -o $@ $(SOURCES) -lgcc

$(TOOLBIN)/as:
	mkdir -p $(TOOLBIN)
	ln -sf "$$(command -v arm-none-eabi-as)" $(TOOLBIN)/as
	ln -sf "$$(command -v arm-none-eabi-ld)" $(TOOLBIN)/ld
