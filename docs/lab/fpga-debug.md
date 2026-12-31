# FPGA debug

Stop the emulated FPGA at any clock, see every signal of its design, and step through the C program of a processor
inside it. Everything else in the run waits meanwhile, so nothing is missed.

| | |
|---|---|
| **Open it** | right-click an FPGA board in the schematic, **Debug the FPGA**; or the **FPGA debug** button of the activity bar |
| **Needs** | Renode, and Verilator with a C++ compiler (`OSS_CAD_SUITE_ROOT`), as any run with an FPGA. For GDB: `gdb-multiarch` or another GDB for RISC-V |
| **Works on** | the FPGA boards of *Dev boards*: the Artix-7 with a RISC-V processor, the F28069M LaunchPad with a Spartan-6, Artix-7 or Spartan-7, boards from an imported machine, and designs that are wired pin by pin, as in the servo drive example |

![A stop at the clock where the program writes the letter V to the serial port](../images/lab/fpga-debug.png)

## Your first five minutes

1. In [Design](design.md), drag **Artix-7 with a RISC-V processor in it** from *Dev boards* onto the schematic.
2. Right-click it and choose **Debug the FPGA**, then press **Start with the debugger**. The first time, the design is
   built with all its signals in reach, which takes about a minute. The design then waits before its first clock.
3. Type `main` in the breakpoint box under **PicoRV32** and press Enter. Press **Continue** (F8). The program stops at
   the first line of `main`.
4. Press **Over** (F10) for the next line, **Line** (F11) to go into a function, **Out** (Shift+F11) to leave it.
5. Type `soc.wdata == 'V' && soc.wstrb` in the box under **Stops**, press Enter, then **Continue**. The design stops at
   the exact clock where the processor writes a `V`. The call stack says which line of C did it, and
   **Last clocks** shows how the bus got there.

## Stop the design

| You type | It stops |
|---|---|
| `led == 5` | when this becomes true. Also `!=`, `<`, `<=`, `>`, `>=` |
| `soc.received` | when the signal becomes something other than 0; `!soc.resetn` when it becomes 0 |
| `changes(irq)` | at every change |
| `soc.rbyte == 'x' && soc.received` | when all parts are true together |

Numbers are written as `12`, `0x1f`, `0b101`, `'A'` or as in Verilog, `8'h1F`. The names are the ones of the HDL, with
the instance before the dot. **Clock** goes on by as many clocks as the box says (F9), **Hold** stops it now.

A breakpoint in the program is a function, a line (`monitor.c:80`) or an address. Or click a line number: the lines with
bright numbers have code. Watched signals and stops are kept for each design, also for the next run.

An example beside a microcontroller: with `changes(led)` the F28069M board stops when its firmware has set the LEDs. The
record then holds the whole SPI frame that did it.

![The SPI frame of the microcontroller that changed the LED register](../images/lab/fpga-debug-spi.png)

## Look and change

- **Signals.** Click a name at the left to watch it, up to 24. The box above finds a name by its parts.
- **Last clocks.** The record has the last 2000 clocks. Click it for the values at that clock, drag to move, turn the
  mouse wheel to zoom. Each value is the one after the rising edge. Adding a signal starts the record anew. **Save as VCD** writes a file for GTKWave or Surfer.
- **A value.** Click a value while the design is held to set another one. A register keeps it. A wire is calculated
  again at the next clock.
- **The program.** **Load** writes the ELF file into the memory of the FPGA and starts the design anew, without building
  it again. **Open…** takes another ELF file.

## GDB and VS Code

**GDB…** starts a GDB server and shows the command and an entry for `.vscode/launch.json`. In GDB you also have local
variables, expressions, and `watch`. `load` writes a new program into the FPGA. `monitor help` lists the commands for the
signals, such as `monitor stop led == 5`. `watch` works for memory. For a register of the design, which GDB cannot read,
use `monitor stop` with its signals.

Without the Lab and without Renode, the design alone:

```bash
python -m embeddyn.mechatronics.fpga debug examples/mechatronics/fpga/soft_mcu/artix7.json
```

It prints the GDB command. The serial port of the design is in the same terminal. `--program my.elf` loads another
program.

## The HDL, the netlist or the bitstream

The list beside the FPGA chooses what is debugged. It shows what the design can be built as.

| | What it is | Good for |
|---|---|---|
| **HDL** | the design as written, with every signal | almost everything |
| **Netlist** | what synthesis (Yosys) made of it. Registers, ports, memories and the processor keep their names. Wires that synthesis needed no more are gone | a fault that only synthesis makes |
| **Bitstream** | the logic read back from the configuration image. The pins have names, the rest are logic cells | what is really in the FPGA |

The netlist runs far slower than the HDL, so look for a fault in the HDL first. To keep a wire in the netlist, name it in the design's JSON file: `"keep": ["parser.match"]`.
A bitstream needs the Project X-Ray database (`XRAY_DB`), see [FPGA emulator](../tools/fpga-emulator.md).

## A design with several clocks

A list of the clocks then stands beside **Clock**. The design is held at the edges of the chosen one, and its edges are
counted. The servo drive has two in its bitstream: the 100 MHz of the pin, and the 80 MHz that its PLL makes of it.

To debug the servo drive, open `examples/mechatronics/fpga/servo_drive/servo-drive.yaml`, right-click the FPGA and choose
**Debug the FPGA**. While the design is held, both processors, the motors and the CAN bus wait too.

## A processor of your own

The debugger needs an ELF file with debug information (`-g`) for the source. Name it in the design's JSON file:

```json
"processor": {"program": "firmware/monitor.elf"}
```

A **PicoRV32** and its memory are found without more. For another RISC-V processor (32 bits) there are two ways.

**It has the RVFI signals** (the RISC-V formal interface, which many open cores have behind a define):

```json
"processor": {"core": "rvfi", "defines": ["RISCV_FORMAL"], "program": "firmware/monitor.elf"}
```

**Or say which signals it has.** `at` is the instance of the processor, and the other names are inside it:

```json
"processor": {
  "title": "My core", "at": "soc.cpu", "program": "firmware/monitor.elf",
  "launch": "launch_next_insn", "pc": "reg_pc", "registers": "cpuregs", "memory": "soc.store.words",
  "bus": {"valid": "mem_valid", "ready": "mem_ready", "instruction": "mem_instr",
          "address": "mem_addr", "strobes": "mem_wstrb"}
}
```

| Name | What it is |
|---|---|
| `launch` | the signal that is 1 at the clock where an instruction begins |
| `pc` | the address of that instruction, one clock after `launch`. With `"when": "now"` at the same clock |
| `registers` | the array of the registers |
| `memory` | the array of the program memory, with its full name. Several arrays side by side work too |
| `bus` | the data bus, for `watch` |

If a name is wrong, the debugger says which one it does not find.

## What to know

- The design is a little slower with the debugger: about 3 million clocks a second on the computer this was written on,
  against about 4 million.
- Processors other than RISC-V with 32 bits are not known. Their signals can be debugged as those of any design.
- A net that the HDL uses without declaring it has no name here. Declare it, or write `` `default_nettype none `` at the
  top of the file, and the build tells you.
- A run started with the usual **Run** has no debugger. Press **Start** here.
- This is the emulated FPGA. For a real board, use a [debug probe](probe.md) or the logic analyser of the FPGA's maker.

## Go deeper

- [A processor inside the FPGA](../guides/soft-mcu-in-fpga.md): the example, its registers and your own program.
- [An FPGA beside an MCU on SPI](../guides/fpga-mcu-spi.md).
- [HDL](hdl.md): design the FPGA. [FPGA loader](loader.md): put it on a real board.
