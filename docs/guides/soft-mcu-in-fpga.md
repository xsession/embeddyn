# A processor inside the FPGA

An FPGA can hold a whole microcontroller. This example puts a RISC-V processor into an Artix-7 and runs C firmware on
it: in plain simulation, as a board in the Lab, and from the bitstream itself, read back into the logic it configures.

| Part of the design | |
|---|---|
| processor | [PicoRV32](https://github.com/YosysHQ/picorv32) (ISC licence): RV32IM, about four clock cycles per instruction |
| memory | 8 KB of block RAM for the program, its data and the stack |
| serial port | 115200 baud, one byte of buffer |
| others | four LEDs, a cycle counter |

The files are in `examples/mechatronics/fpga/soft_mcu`: `hdl/` has the design, `firmware/` the C sources.

## Run it in the Lab

Drag **Artix-7 with a RISC-V processor in it** from *Dev boards* onto the schematic and press **Run**. The first run
compiles the model, which needs Verilator and a C++ compiler (`OSS_CAD_SUITE_ROOT`). Then type on the board's serial
monitor:

```text
RISC-V in the FPGA
> led 5
> primes 1000
168
> peek 0x1000000c
0x3a1f2
```

`led N` sets the four lamps beside the board. The emulated FPGA runs slower than a real one: on the PC this was written
on, one second of its 12 MHz clock took about 12 seconds.

## Debug the firmware

Right-click the board, **Debug the FPGA**, **Start**. The processor stops before its first instruction. Click a line
number of `monitor.c` to set a breakpoint, press **Continue**, then **Line**, **Over** or **Out**. Registers, call stack,
memory and the signals of the design are on the same page: [FPGA debug](../lab/fpga-debug.md). GDB and VS Code work too.

`firmware/build.sh` compiles `monitor.c` into `firmware/monitor.elf`. To try a changed program, press **Load** in the
debugger: it goes into the memory of the running model, and the FPGA design is not built again. That is for trying. The
next run has the program of `hdl/riscv_memory.v` again, so put the final one there as the next section says.

## Your own firmware

The program is part of the design, as it is on the real part: block RAM gets its contents from the bitstream. Write a C
file that includes `riscv_soc.h` and compile it into the memory:

```bash
export RISCV_GCC=/path/to/riscv-none-elf-gcc
cd externals/renode/tools/fpga_emulator/FPGA-Emulation-Pilot
python3 tools/soft_mcu.py my_program.c -o out
cp out/riscv_memory.v ../../../../../examples/mechatronics/fpga/soft_mcu/hdl/
```

| Address | Register | |
|---|---|---|
| `0x10000000` | `UART_DATA` | write sends a byte; read takes the received one, bit 8 says there was one |
| `0x10000004` | `UART_STATUS` | bit 0: received, bit 1: sending |
| `0x10000008` | `LEDS` | bits 3 to 0 |
| `0x1000000C` | `CYCLES` | clock cycles since the start |

When the processor meets an instruction it does not know, it stops and all four LEDs blink together.

## Three models of the same design

`"model"` in `artix7.json` chooses what runs:

| Model | What it is | Speed here |
|---|---|---|
| `rtl` | the Verilog as written | 12 times slower than real time |
| `netlist` | the LUTs, flip-flops and block RAMs Yosys makes of it for the 7-series | about 200 times slower |
| `image` | a bitstream for the XC7A100T, made with open tools and decoded back into logic | not measured |

Use `rtl` to work on firmware, the other two to check that what the FPGA would be loaded with still behaves the same.

## From the bitstream, as a test

The FPGA emulator has two cases with the same processor and a self-test program that sorts, multiplies, divides,
calculates checksums and calls itself: `artix7-100t-riscv` (XC7A100T-2FGG484) and `spartan7-50-riscv` (XC7S50-2CSGA324).
Each starts from a bitstream. See [FPGA emulator](../tools/fpga-emulator.md) for how to run cases.

To make a bitstream with your own program for a real board, give the part, its pins and the clock divided by 115200:

```bash
python3 tools/soft_mcu.py my_program.c -o out --part xc7a100tfgg484-2 --xdc my_pins.xdc --div 868
```

No real Artix-7 or Spartan-7 has been loaded with this design yet.
