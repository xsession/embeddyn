# Builds ../grblhal-f446.elf: grblHAL (GPL-3.0) for a Nucleo-F446RE, with the settings of the OLSK Small Laser as its defaults.
#
#   make GRBLHAL=<checkout of github.com/grblHAL/STM32F4xx with its submodule grbl> [CROSS=arm-none-eabi-]
#
# The compiler needs newlib (nano.specs). The sources it is built from are in
# examples/mechatronics/projects/laser-cutter/firmware/grblhal-f446/grblhal.
# The toolchain is looked for in a folder "vendor" beside embeddyn or this project; without it, on the path.
VENDOR ?= $(abspath $(firstword $(wildcard $(EMBEDDYN_VENDOR) $(foreach up,../../../.. ../../../../.. ../../../../../.. ../../../../../../../..,$(up)/vendor))))/open_machines
# The sources: the folder grblhal beside this file when it is there (the complete projects have it), else a checkout.
GRBLHAL ?= $(firstword $(wildcard grblhal) $(VENDOR)/grblhal-stm32f4)
CROSS ?= $(if $(wildcard $(VENDOR)/armbin/arm-none-eabi-gcc),$(VENDOR)/armbin/,)arm-none-eabi-

CPU = -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
BOARD = -DOVERRIDE_MY_MACHINE -DUSE_HAL_DRIVER -DBOARD_GENERIC_UNO= -DNUCLEO_F446= -DSTM32F446xx -DHSE_VALUE=8000000 -DN_AXIS=3
# The laser: DM556T drivers at 3200 steps a turn, 140 mm a turn along x, 80 mm along y; it finds its zero at the rear left, where its end
# switches are, and y grows to the front. The inputs are
# pulled up, and a switch pulls them down.
LASER = -DDEFAULT_LASER_MODE=On -DDEFAULT_SPINDLE_RPM_MAX=1000.0f \
  -DDEFAULT_X_STEPS_PER_MM=22.857143f -DDEFAULT_Y_STEPS_PER_MM=40.0f -DDEFAULT_X_MAX_RATE=30000.0f -DDEFAULT_Y_MAX_RATE=30000.0f \
  -DDEFAULT_X_ACCELERATION=2500.0f -DDEFAULT_Y_ACCELERATION=2500.0f -DDEFAULT_X_MAX_TRAVEL=600.0f -DDEFAULT_Y_MAX_TRAVEL=400.0f \
  -DDEFAULT_CONTROL_SIGNALS_INVERT_MASK=-1 -DDEFAULT_LIMIT_SIGNALS_INVERT_MASK=-1 -DDEFAULT_STEPPER_IDLE_LOCK_TIME=255 \
  -DDEFAULT_HOMING_ENABLE=On -DDEFAULT_HOMING_DIR_MASK=3 -DDEFAULT_HOMING_FORCE_SET_ORIGIN=On \
  '-DDEFAULT_HOMING_CYCLE_0=(X_AXIS_BIT|Y_AXIS_BIT)' -DDEFAULT_HOMING_CYCLE_1=0 -DDEFAULT_HOMING_CYCLE_2=0 \
  -DDEFAULT_HOMING_SEEK_RATE=6000.0f -DDEFAULT_HOMING_FEED_RATE=600.0f -DDEFAULT_HOMING_PULLOFF=5.0f -DDEFAULT_HOMING_DEBOUNCE_DELAY=25
INCLUDES = $(addprefix -I$(GRBLHAL)/,. Inc boards grbl FatFs FatFs/STM Drivers/FATFS/Target Drivers/STM32F4xx_HAL_Driver/Inc Drivers/STM32F4xx_HAL_Driver/Inc/Legacy \
  Drivers/CMSIS/Device/ST/STM32F4xx/Include Drivers/CMSIS/Include Middlewares/ST/STM32_USB_Device_Library/Class/CDC/Inc Middlewares/ST/STM32_USB_Device_Library/Core/Inc USB_DEVICE/App USB_DEVICE/Target)
FLAGS = $(CPU) -Os -g -ffunction-sections -fdata-sections $(BOARD) $(LASER) $(INCLUDES)

SOURCES = $(filter-out %template.c,$(wildcard $(addprefix $(GRBLHAL)/,Src/*.c grbl/*.c grbl/kinematics/*.c Drivers/STM32F4xx_HAL_Driver/Src/*.c))) $(wildcard $(GRBLHAL)/StartupF446/*.s $(GRBLHAL)/StartupF446/*.S)
OBJECTS = $(patsubst $(GRBLHAL)/%,build/%.o,$(SOURCES))

../grblhal-f446.elf: $(OBJECTS)
	$(CROSS)gcc $(CPU) -T $(GRBLHAL)/STM32F446RETX_FLASH.ld -Wl,--gc-sections --specs=nano.specs --specs=nosys.specs $^ -lm -o $@
	$(CROSS)size $@

$(OBJECTS): build/%.o: $(GRBLHAL)/% Makefile
	@mkdir -p $(@D)
	$(CROSS)gcc $(FLAGS) -c $< -o $@

ifeq ($(wildcard $(GRBLHAL)/grbl/config.h),)
$(error there is no grblHAL at $(GRBLHAL): git clone --recursive https://github.com/grblHAL/STM32F4xx, then make GRBLHAL=<that folder>)
endif
