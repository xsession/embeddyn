# Builds ../grblhal-f446-4axis.elf and ../grblhal-f446-5axis.elf: the grblHAL of milling/grblhal for a table that turns about A, and about A
# and C. The one of five axes has RTCP_AC, grblHAL's own control of the tool's tip: it keeps the tip on its way over the part while the table
# turns (M851 on, M850 off). Its author calls it experimental. boards/my_machine_map.h says where the two further drivers are.
#
#   make GRBLHAL=<checkout of github.com/grblHAL/STM32F4xx with its submodule grbl> [CROSS=arm-none-eabi-]
AXES ?= both
.DEFAULT_GOAL := axes
include $(firstword $(wildcard grblhal.mk) ../../firmware/grblhal-f446/Makefile)
BOARD := $(filter-out -DBOARD_GENERIC_UNO= -DN_AXIS=3,$(BOARD)) -DBOARD_MY_MACHINE= -DVARIABLE_SPINDLE -DN_AXIS=$(AXES) $(if $(filter 5,$(AXES)),-DRTCP_AC=1)
FLAGS = $(CPU) -Os -g -ffunction-sections -fdata-sections $(BOARD) $(LASER) -I. $(INCLUDES)

ifeq ($(AXES),both)
.PHONY: axes
axes:
	$(MAKE) AXES=4
	$(MAKE) AXES=5
else
.PHONY: axes
axes: ../grblhal-f446-$(AXES)axis.elf
MINE = $(patsubst build/%,build/$(AXES)/%,$(OBJECTS))

../grblhal-f446-$(AXES)axis.elf: $(MINE)
	$(CROSS)gcc $(CPU) -T $(GRBLHAL)/STM32F446RETX_FLASH.ld -Wl,--gc-sections --specs=nano.specs --specs=nosys.specs $^ -lm -o $@
	$(CROSS)size $@

$(MINE): build/$(AXES)/%.o: $(GRBLHAL)/% Makefile boards/my_machine_map.h
	@mkdir -p $(@D)
	$(CROSS)gcc $(FLAGS) -c $< -o $@

# grblHAL of December 2026: homing_cycle_validate of rtcp_ac.c still returns a bool, which the core no longer takes. Corrected in a copy.
build/$(AXES)/grbl/kinematics/rtcp_ac.c.o: $(GRBLHAL)/grbl/kinematics/rtcp_ac.c Makefile boards/my_machine_map.h
	@mkdir -p $(@D)
	sed 's/static bool homing_cycle_validate/static axes_signals_t homing_cycle_validate/' $< > build/$(AXES)/rtcp_ac.c
	$(CROSS)gcc $(FLAGS) -I$(GRBLHAL)/grbl/kinematics -c build/$(AXES)/rtcp_ac.c -o $@
endif
