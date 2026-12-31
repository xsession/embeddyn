# Builds ../klipper-f407.elf: Klipper (GPL-3.0) for an STM32F407 at 168 MHz with its host on USART2. Pins and speeds are not in it:
# the host tells them when it connects (renode/klipper-f407.cfg).
#
#   make KLIPPER=<checkout of github.com/Klipper3d/klipper> [CROSS=arm-none-eabi-]
#
# The host program runs from a whole checkout (mechatronics/klipperhost.py), with a python that has cffi, greenlet, jinja2 and pyserial:
# klippy-env beside the checkout, or the system's.
# The toolchain is looked for in a folder "vendor" beside embeddyn or this project; without it, on the path.
VENDOR ?= $(abspath $(firstword $(wildcard $(EMBEDDYN_VENDOR) $(foreach up,../../../.. ../../../../.. ../../../../../.. ../../../../../../../..,$(up)/vendor))))/open_machines
# The sources: the folder klipper beside this file when it is there (the complete projects have the part for the chip), else a checkout.
KLIPPER ?= $(firstword $(wildcard $(CURDIR)/klipper) $(VENDOR)/klipper)
CROSS ?= $(if $(wildcard $(VENDOR)/armbin-nofp/arm-none-eabi-gcc),$(VENDOR)/armbin-nofp/,)arm-none-eabi-
PASS = -C $(KLIPPER) OUT=$(CURDIR)/build/ KCONFIG_CONFIG=$(CURDIR)/build/config CROSS_PREFIX=$(CROSS)

../klipper-f407.elf: settings Makefile
	@test -f $(KLIPPER)/src/Kconfig || { echo "there is no Klipper at $(KLIPPER): git clone https://github.com/Klipper3d/klipper, then make KLIPPER=<that folder>"; exit 1; }
	@mkdir -p build
	cp settings build/config
	$(MAKE) $(PASS) olddefconfig
	$(MAKE) $(PASS)
	cp build/klipper.elf $@
