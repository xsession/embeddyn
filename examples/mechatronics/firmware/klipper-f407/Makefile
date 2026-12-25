# Builds ../klipper-f407.elf: Klipper (GPL-3.0) for an STM32F407 at 168 MHz with its host on USART2. Pins and speeds are not in it:
# the host tells them when it connects (renode/klipper-f407.cfg).
#
#   make KLIPPER=<checkout of github.com/Klipper3d/klipper> [CROSS=arm-none-eabi-]
#
# The host program runs from the same checkout (mechatronics/klipperhost.py), with a python that has cffi, greenlet, jinja2 and pyserial:
# klippy-env beside the checkout, or the system's.
VENDOR ?= $(abspath $(firstword $(wildcard $(EMBEDDYN_VENDOR) ../../../../vendor ../../../../../../vendor)))/open_machines
KLIPPER ?= $(VENDOR)/klipper
CROSS ?= $(if $(wildcard $(VENDOR)/armbin-nofp/arm-none-eabi-gcc),$(VENDOR)/armbin-nofp/,)arm-none-eabi-
PASS = -C $(KLIPPER) OUT=$(CURDIR)/build/ KCONFIG_CONFIG=$(CURDIR)/build/config CROSS_PREFIX=$(CROSS)

../klipper-f407.elf: settings Makefile
	@test -f $(KLIPPER)/klippy/klippy.py || { echo "there is no Klipper at $(KLIPPER): git clone https://github.com/Klipper3d/klipper, then make KLIPPER=<that folder>"; exit 1; }
	@mkdir -p build
	cp settings build/config
	$(MAKE) $(PASS) olddefconfig
	$(MAKE) $(PASS)
	cp build/klipper.elf $@
