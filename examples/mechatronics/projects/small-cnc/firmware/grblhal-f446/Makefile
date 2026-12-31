# Builds ../grblhal-f446.elf: the grblHAL of firmware/grblhal-f446 for a machine that mills. The one difference: with VARIABLE_SPINDLE the
# switch of z is on PA6, as on the CNC shield; without it uno_map.h puts it on PA7, which is also the output of the spindle.
#
#   make GRBLHAL=<checkout of github.com/grblHAL/STM32F4xx with its submodule grbl> [CROSS=arm-none-eabi-]
include $(firstword $(wildcard grblhal.mk) ../../firmware/grblhal-f446/Makefile)
BOARD += -DVARIABLE_SPINDLE
