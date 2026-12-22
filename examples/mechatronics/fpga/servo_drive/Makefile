# make            both firmwares into firmware/bin (the repository has them)
# make model      the FPGA's image as a compiled model, build/image/fpga.so
# make model-mcs  the same through a .mcs: a bridge design writes the emulated flash, the FPGA loads itself from there
# make model-rtl  the same pins from the HDL: about three times faster
# make bitstream  image/servo_io.bit from the HDL with open tools (OPENXC7, XRAY_DB, Yosys)
# make check      image against HDL pin for pin, then the whole drive in Renode with each
# make sim        the HDL's testbench (Icarus Verilog)
GCC_ARM ?= arm-none-eabi-
C2000_CGT ?= /opt/ti/ti-cgt-c2000
PYTHON ?= python3
# this checkout's embeddyn, installed or not
export PYTHONPATH := $(abspath ../../../..):$(PYTHONPATH)
PILOT ?= ../../../../externals/renode/tools/fpga_emulator/FPGA-Emulation-Pilot
PART = xc7a35tcsg324-1
FLASH = MT25QL128ABA
CORE = $(addprefix hdl/,servo_core.v spi_frame.v quadrature.v bridge_pwm.v supervisor.v trace_ram.v)

all: firmware/bin/servo_m3.elf firmware/bin/servo_c28.out

firmware/bin/servo_m3.elf: $(wildcard firmware/m3/*.[ch]) firmware/m3/flash.ld firmware/shared.h
	$(GCC_ARM)gcc -mcpu=cortex-m3 -mthumb -O2 -std=c11 -Wall -Wextra -Wno-override-init -ffreestanding -nostdlib -fno-tree-loop-distribute-patterns \
	    -T firmware/m3/flash.ld -o $@ $(filter %.c,$^)

firmware/bin/servo_c28.out: firmware/c28/main.c firmware/c28/start.asm firmware/c28/flash.cmd firmware/shared.h
	mkdir -p build
	$(C2000_CGT)/bin/cl2000 -v28 --float_support=fpu32 --abi=eabi -O2 -q --symdebug:none -I$(C2000_CGT)/include --obj_directory=build \
	    firmware/c28/main.c firmware/c28/start.asm -z --retain="*(codestart)" -i$(C2000_CGT)/lib --output_file=$@ \
	    firmware/c28/flash.cmd -lrts2800_fpu32_eabi.lib
	$(C2000_CGT)/bin/strip2000 -p $@

model:
	$(PYTHON) -m embeddyn.mechatronics.fpga.pins image/servo_io.bit image/arty_a7.xdc build/image --part $(PART) --clock CLK=100000000

model-mcs:
	mkdir -p build
	$(PYTHON) image/bit2mcs.py image/servo_io.bit build/servo_io.mcs
	$(PYTHON) -m embeddyn.mechatronics.fpga.pins build/servo_io.mcs image/arty_a7.xdc build/mcs --part $(PART) --clock CLK=100000000 --flash $(FLASH)

model-rtl:
	$(PYTHON) -m embeddyn.mechatronics.fpga.pins $(CORE) build/rtl --top servo_core --clock clk=80000000

bitstream:
	$(PYTHON) $(PILOT)/tools/xc7_flow.py --part $(PART) --top servo_io --xdc image/arty_a7.xdc -o build/bitstream hdl/servo_io.v $(CORE)
	cp build/bitstream/servo_io.bit image/servo_io.bit

check: model model-rtl
	$(PYTHON) board/compare.py 5
	$(PYTHON) board/run.py
	$(PYTHON) board/run.py --rtl

sim:
	mkdir -p build
	iverilog -g2012 -o build/tb hdl/servo_core_tb.v $(CORE) && build/tb

.PHONY: all model model-mcs model-rtl bitstream check sim
