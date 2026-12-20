---
lecture: 11
title: FPGA and HDL co-emulation
subtitle: A Spartan-6 beside a C2000 on SPI, from the Verilog to the firmware's console
intro: >
  Welcome to lecture eleven of the series on mechatronics co-simulation with embeddyn. In this lecture you put an
  FPGA next to a microcontroller: you write and debug its design, compile it into a model, and run it beside the
  real firmware, with the two talking over SPI.
---
# Why an FPGA beside the MCU?

- The FPGA does the **fast, parallel** work: encoder counting, PWM, a sensor's timing, glue logic
- The MCU runs the **control and the protocol**, and talks to the FPGA over SPI
- Bugs live on **both sides of the wire**: a register address, an SPI mode, a clock
- Without emulation you meet them only on the bench, with a scope on four pins

Note: Many boards pair a microcontroller with a small FPGA. The FPGA does the fast and parallel work, the
firmware does the control and talks to the FPGA over SPI. The bugs that hurt most sit on the wire between them: a
wrong register address, a wrong SPI mode, a clock that is too slow. On real hardware you find them with a scope.
In this lecture you find them on the computer, before the board exists.

---
# What runs, and what does not

| Part | Runs as |
|---|---|
| TMS320F28069 MCU | Renode's C2000 core, the **unchanged firmware ELF** |
| Spartan-6 design, `rtl` | the Verilog as written, compiled by **Verilator** |
| Spartan-6 design, `netlist` | **Yosys** synthesis to LUTs, flip-flops, carry chains; those cells simulated |
| Artix-7, Spartan-7, `image` | the **bitstream** decoded back into logic (needs the X-Ray database) |

- Cycle accurate on the design's clock; **no routing delays**, no timing closure
- No Spartan-6 bitstream: place and route needs the vendor's ISE

Note: Be clear about what is emulated. The microcontroller is Renode's C two thousand core running the unchanged firmware.
The FPGA is its design compiled by Verilator, either the Verilog as written, or the netlist that Yosys makes for
the Spartan six, with its lookup tables and flip-flops. For the seven series parts the model can even be the bitstream,
read back. None of these models has routing delays, so timing closure stays a job for the vendor's tools.

---
# The design: an SPI register bank

```text
MOSI   write | address[6:0] | data[7:0]        SPI mode 0, 16-bit frames, MSB first
MISO   0xA6  | the register's value (before the write)
```

| Address | Register | Access |
|---|---|---|
| 0x00 | ID = 0xA6 | read |
| 0x01 | VERSION = 0x10 | read |
| 0x02 | LED | read, write |
| 0x03 | BTN; reading clears `irq` | read |
| 0x04 | SCRATCH | read, write |
| 0x05 | FRAMES | read |

`examples/mechatronics/fpga/spi_bridge/hdl/spi_bridge.v` — 12 MHz clock, SPI pins sampled on it

Note: The design of this lecture is an SPI register bank. Every frame is sixteen bits: a write flag, a seven bit
address and a data byte. The answer starts with a fixed byte and then carries the register's value. There are
registers for the identity, the version, eight LEDs, four buttons and a scratch byte. A button that changes raises
an interrupt line, and reading the button register clears it.

---
# The HDL workspace

![The HDL workspace: OpenHDL Designer in the Lab](../../images/lab-hdl.png)

**Component** ports · **HDL** Verilog · **Pins** device, package, 12 MHz clock · **Compile** Yosys · **Debug** emulator

Note: In the Lab, the HDL workspace is OpenHDL Designer. Component lists the ports, HDL shows the Verilog, Pins holds
the device, the package, a pin for every port and the clock constraint. Compile runs Yosys for the Spartan six and
shows the resources. Debug runs the design on the emulator. One button, Use in the Lab, hands the design to the
dev board that carries it.

---
# Debug the FPGA before the firmware exists

![The Debug workspace's SPI tab](../../images/fpga-spi-debug-spi.png)

| Frame sent | Answer | Meaning |
|---|---|---|
| `0000` | `A6A6` | read ID |
| `8255` | `A600` | write 0x55 to LED |
| `0200` | `A655` | read LED back |
| `0100` | `A610` | read VERSION: 1.0 |

Note: The Debug workspace has an SPI tab, an SPI master on four pins of the design. It plays the microcontroller.
Type a frame in hex and press send. Reading address zero answers with the identity. Writing to the LED register
answers with its old value, and reading it again gives the new one. The pins tab shows the LEDs change. So the
FPGA side can be tested on its own, before a line of firmware is written.

---
# The same from a shell

```bash
iverilog -g2012 -o tb examples/mechatronics/fpga/spi_bridge/hdl/spi_bridge*.v && vvp tb      # PASS
python -m embeddyn.mechatronics.fpga build examples/mechatronics/fpga/spi_bridge/design.json
python -m embeddyn.mechatronics.fpga build examples/mechatronics/fpga/spi_bridge/design.json --model rtl
```

| Model | Build (first time) | Cells |
|---|---|---|
| `netlist` | 9.9 s | 94 FDRE, 4 FDSE, 52 LUTs, 10 CARRY4, 1 BUFG, 19 pad buffers |
| `rtl` | 6.9 s | — |

Cached by a fingerprint of the sources: the next build is instant

Note: Everything the workspace does also works from a shell. The design's own test bench runs in Icarus Verilog
and prints pass. The build command makes the model. The netlist model took about ten seconds the first time and
holds about a hundred flip-flops and fifty lookup tables. The RTL model took seven seconds. Both are cached by a
fingerprint of the sources, so the next run starts at once.

---
# The design description

```json
{ "name": "spi_bridge", "part": "XC6SLX9-2TQG144C", "top": "spi_bridge", "hdl": ["hdl/spi_bridge.v"],
  "clock": {"port": "clk", "hz": 12000000}, "reset": {"port": "rst_n", "active": "low"},
  "spi": {"sclk": "spi_sclk", "mosi": "spi_mosi", "cs": "spi_cs_n", "miso": "spi_miso", "mode": 0, "hz": 1000000},
  "inputs": [{"port": "btn", "width": 4}], "outputs": [{"port": "led", "width": 8}, {"port": "irq"}],
  "model": "netlist" }
```

- SPI clock at most **an eighth** of the design clock: the builder refuses a faster one
- One clock, at most 32 input and 32 output lanes (the SPI pins included), no bidirectional pins

Note: A small JSON file describes the design: the part, the top module, the Verilog files, the clock and reset,
which ports are the SPI pins and in which mode, and the other inputs and outputs. The design samples its SPI pins on
its own clock, so the SPI clock may be at most an eighth of it, and the builder refuses a faster one. The other pins
become switches and lamps in the Lab.

---
# Inside Renode: one peripheral

```text
fpga: SPI.FpgaSpiBridge @ { spia; sysbus 0xF0900000 }
    mode: 0
    spiHz: 1000000
    9 -> gpio@25
```

- On **SPI-A**: every bit the firmware sends is clocked into the model pin by pin
- `irq` (output lane 9) drives **GPIO25**
- A **bus window** for the Lab: output lane *k* at `+4k`, input lane *k* at `+0x100 + 4k`
- The model catches up with Renode's time on every poll (1 kHz) and before every SPI word

Note: In Renode the FPGA is one peripheral, hung on the MCU's SPI controller. Every SPI word is clocked into the
model bit by bit at the SPI rate. The interrupt output drives a GPIO of the MCU. A small bus window lets the Lab read
the other output pins and drive the inputs. The model and the machine meet on every poll and before every SPI word,
so a pin wired to the MCU is seen within a millisecond.

---
# The lecture's project

```yaml
instances:
  brd:
    domain: firmware
    options:
      backend: renode
      launch: true
      script: ../../mechatronics/renode/devboards/launchxl_f28069m_fpga.resc
      firmware: ../../mechatronics/firmware/devboards/bin/launchxl_f28069m_fpga.elf
      fpga: {design: ../../mechatronics/fpga/spi_bridge/design.json}    # model: rtl to switch
      inline_bindings:
        - {signal: brd.fpga_led0, object: sysbus, property: sysbus, address: 0xF0900004, width: 4, direction: output}
```

`examples/lectures/11-fpga/fpga-spi-leds.yaml` — the **F28069M + Spartan-6 (SPI)** dev board as one instance

Note: The lecture's project is the dev board with the C two thousand and the Spartan six, as a single firmware
instance. It names the
board's Renode script, the firmware built for it, and the FPGA design. Embeddyn compiles the model before Renode
starts and hands it to the script. The inline bindings read the FPGA's LED pins and the interrupt line through the
bus window, and drive the first button, so they become signals like any other.

---
# The Lab

![The F28069M and the Spartan-6 in the Lab: LEDs, logic analyser and console](lab.png)

`embeddyn lab examples/lectures/11-fpga/fpga-spi-leds.yaml`

Note: In the Lab the board is one part. The switch on the left is the FPGA's first button, the logic analyser
shows four LEDs, the interrupt line and the board's two LEDs, and the serial monitor shows what the firmware
prints. Press run: the model is compiled or taken from the cache, Renode starts with the firmware, and both advance
in step.

---
# What the run shows

```text
fpga id 0xA6 version 1.0
scratch register ok
blink 1 leds 0x01 buttons 0x00 frames 7
blink 2 leds 0x02 buttons 0x00 frames 11
```

| Metric | Value |
|---|---|
| LED 0 first lit (`led0.time`) | 0.331 s |
| LED 1, LED 2 | 0.561 s, 0.791 s: one step every 0.23 s |
| `irq`, btn0 held at power-on | high, cleared at 0.411 s by the firmware's read of BTN |
| 1.2 s of both, wall time | 12.0 s (`netlist`), 10.1 s (`rtl`) |

Note: The firmware finds the identity and the version, tests the scratch register, then walks the light, one SPI
write every quarter of a second or so. The first LED lights at a third of a second, after the boot, the checks and
the first write. If a button is already held when the FPGA leaves reset, the design raises its interrupt and the
firmware's read clears it. Twelve seconds of wall time cover one point two seconds of both chips.

---
# Beyond the Spartan-6

- **F28069M + Artix-7 / + Spartan-7 (SPI)**: the same design and firmware; with `"model": "image"` the model is the
  **bitstream** (open tools or Vivado) decoded back into logic; needs `XRAY_DB`, and `OPENXC7` to make one
- **Artix-7 with a RISC-V processor in it**: PicoRV32 (RV32IM), block RAM, a UART, four LEDs; the program is part
  of the design. Its monitor: `led 5`, `primes 100` → `25`
- `rtl` for firmware work; `netlist` or `image` to check what the FPGA would be loaded with

```bash
python -m embeddyn.mechatronics.fpga build examples/mechatronics/fpga/spi_bridge/artix7.json --model image
```

Note: Two more boards carry the same design on an Artix seven or a Spartan seven. For these parts the model can be
the bitstream itself, decoded back into the logic it configures, whether the open tools made it or Vivado did. That
needs the Project X-Ray database. Another board holds a whole RISC-V processor inside an Artix seven, with its
program in block RAM. In the check for this lecture its monitor counted twenty five primes below one hundred.

---
# To the real part: openFPGALoader

```bash
openFPGALoader --scan-usb                    # which probes are plugged in
openFPGALoader -b arty --detect              # what is on the JTAG chain
openFPGALoader -b arty design.bit            # load into SRAM
```

- The **FPGA loader** workspace (Control Center) builds these without typing them
- OpenHDL Designer's **Debug → Hardware**: build, load, then read the pins through a debug probe
- One design, two targets: the **emulator** or the **physical FPGA**

Note: When the board arrives, the same design goes to the real part. openFPGALoader finds the probes, detects the
JTAG chain, loads a bitstream into SRAM or writes the flash. The FPGA loader workspace builds these commands for
you, and the designer's debug view switches the same design from the emulator to the hardware. This lecture never
touches hardware: everything ran in emulation.

---
# Homework

**An FPGA update that broke the LEDs** — `examples/lectures/11-fpga/homework/`

- Version 1.1 of the design adds a **brightness** register, and moves registers around
- The firmware in flash is **unchanged**: its console looks fine, the LEDs stay dark
- Fix the design so every scenario passes: `verify … --check scenarios`

Note: Your homework is a design update that went wrong. Version one point one adds a brightness register for the
LEDs, and its author moved the registers. The firmware was not changed and cannot be rebuilt. It still reports a
good identity and matching read-backs, yet the LEDs stay dark. Find out why, fix the design, and explain why the
firmware's own self-check did not notice.

---
# Summary

- The FPGA design runs as a **compiled model**: `rtl`, `netlist`, or the 7-series **image**
- It sits on the MCU's **SPI controller** in Renode, beside the unchanged firmware
- Debug it alone first (Debug → SPI, the bench), then with the firmware in the Lab
- The other pins are **signals**: metrics and scenarios check them like any other
- Next: **Lecture 12 — Verification, tuning and deployment**

Note: To sum up: the FPGA design runs as a compiled model, from the Verilog, the netlist or the bitstream. It sits
on the microcontroller's SPI controller in Renode, beside the unchanged firmware. Debug it on its own first, then
with the firmware. Its pins are signals, so metrics and scenarios check them. The last lecture is about verifying,
tuning and shipping a model.
