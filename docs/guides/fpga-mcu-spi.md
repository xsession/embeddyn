# An FPGA beside an MCU on SPI

Many boards pair a microcontroller with a small FPGA: the FPGA does the fast, parallel work and the firmware
talks to it over SPI. This guide makes such a pair and tests it without hardware: a Spartan-6 (XC6SLX9) design
is written and debugged in the HDL workspace, then runs as a compiled model inside the emulated
LAUNCHXL-F28069M, where real TMS320F28069 firmware reads and writes its registers over SPI-A.

<figure class="video" markdown="span">
<video controls preload="metadata" poster="../../embeddyn-tutorial/images/embeddyn-fpga-spi-tutorial-poster.jpg">
<source src="../../embeddyn-tutorial/video/embeddyn-fpga-spi-tutorial.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="../../embeddyn-tutorial/video/embeddyn-fpga-spi-tutorial.vtt">
</video>
<figcaption>The video version: from the design to the firmware's console, with captions and no sound.</figcaption>
</figure>

What "emulated" means here, so the results are read correctly:

* The **MCU** is Renode's C2000 core running the unchanged firmware ELF.
* The **FPGA** is the design's logic, compiled by Verilator. With the `netlist` model it is first synthesised by
  Yosys to Spartan-6 primitives (LUTs, flip-flops, carry chains) and those cells are simulated; with the `rtl`
  model the HDL is compiled as written. Both are cycle accurate on the design's clock.
* There is **no bitstream** for this design. The open tools cannot place and route a Spartan-6, so routing delays, timing
  closure and the configuration image are not covered; ISE still makes the image for the real part, from the
  same HDL and the exported UCF.
* For an **Artix-7 or Spartan-7** there can be one: see [With an Artix-7 or Spartan-7](#with-an-artix-7-or-spartan-7).
* A Spartan-6 image that **ISE already made** can be run too: see
  [A finished Spartan-6 image on a board](#a-finished-spartan-6-image-on-a-board).

## What you need

| Tool | Used for | Found through |
|---|---|---|
| Renode with the C2000 core | the MCU | `RENODE_BIN` (see [Build Renode](build-renode.md)) |
| Verilator and a C++ compiler | compiling the model | the path, or `OSS_CAD_SUITE_ROOT` |
| Yosys | the `netlist` model, the designer's Compile | the path, or `OSS_CAD_SUITE_ROOT` |
| Icarus Verilog | the designer's Simulate and Debug | the path, or `OSS_CAD_SUITE_ROOT` |
| Node 20 or newer (22 is what its container uses) | the HDL workspace (OpenHDL Designer) | `OPENHDL_NODE`, else the path |
| TI C2000 compiler | only to rebuild the firmware | `C2000_CGT` |

[OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) has Verilator, Yosys and Icarus Verilog in one
folder. The firmware comes built, so the TI compiler is optional.

## The design

`examples/mechatronics/fpga/spi_bridge/hdl/spi_bridge.v` is an SPI register bank: SPI mode 0, one 16-bit frame
per transfer, most significant bit first.

```text
MOSI   write | address[6:0] | data[7:0]
MISO   0xA6  | the register's value (before the write)
```

| Address | Register | Access | Meaning |
|---|---|---|---|
| 0x00 | ID | read | 0xA6 |
| 0x01 | VERSION | read | 0x10 |
| 0x02 | LED | read, write | the eight LED pins |
| 0x03 | BTN | read | the four button pins; reading it clears `irq` |
| 0x04 | SCRATCH | read, write | a byte to test the link |
| 0x05 | FRAMES | read | frames received (wraps at 256) |
| 0x06 | TICKS | read | a free-running counter |

`irq` goes high when a button changes and stays high until the firmware reads BTN. The SPI pins are sampled on
the design's 12 MHz clock, so the SPI clock may be at most an eighth of it; the builder refuses a faster one.

The folder also has a self-checking bench (`hdl/spi_bridge_tb.v`) for Icarus Verilog.

## Part 1: the FPGA, in the HDL workspace

Open the Lab (`python -m embeddyn.mechatronics.gui`), choose the **HDL** workspace and press **Start**. The
designer comes with this design as a project: copy
`externals/openhdl-designer/examples/spartan6-spi-bridge/project.ohdl.json` to
`spartan6-spi-bridge/project.ohdl.json` in the designer's projects folder (the **Setup** button shows where it
is), then choose it in the **Project** list of the toolbar.

![The top unit and its ports](../images/fpga-spi-component.png)

**Component** lists the ports; **HDL** shows the Verilog (this unit is imported text, so what you see is what is
built).

![The Verilog of the unit](../images/fpga-spi-hdl.png)

**Pins** holds the device (Spartan-6, xc6slx9, TQG144), a pin for every port and the 12 MHz clock constraint.
**Export** writes the UCF for ISE. The device and package table comes from the Project Combine database, so
banks and pin functions are shown.

![Device, package and pin assignments](../images/fpga-spi-pins.png)

**Compile** → **Start compilation** runs Yosys for the Spartan-6. The flow stops after synthesis (place and
route needs ISE); **Resource usage** shows the design as device cells.

![Resource usage after synthesis](../images/fpga-spi-build.png)

### Debug it before the firmware exists

**Debug** → **Launch** runs the design on the emulator. For a Spartan-6 the model is *Synthesised netlist
(device cells)*: the netlist from Compile, simulated on Yosys's Xilinx cell models. The **Pins** tab shows every
top-level pin live; inputs are driven by clicking them.

![Live pins of the running design](../images/fpga-spi-debug-pins.png)

The **SPI** tab is an SPI master on four pins of the design: it plays the microcontroller. Choose the pins
(the names are guessed), type a frame in hex and press **Send**.

| Frame | Answer | What it does |
|---|---|---|
| `0000` | `A6A6` | read ID |
| `8255` | `A600` | write 0x55 to LED (the answer carries the old value) |
| `0200` | `A655` | read LED back |

![Three SPI frames and their answers](../images/fpga-spi-debug-spi.png)

Back on **Pins**, the LED pins show 0x55. Click `btn[0]`: `irq` goes high, and a read of BTN (`0300`) clears it.

![A button press raises irq](../images/fpga-spi-debug-irq.png)

**Waves** → **Read waves** loads what the emulator recorded.

![The recorded waveforms](../images/fpga-spi-debug-waves.png)

## Part 2: with the MCU, in the Lab

In the HDL workspace toolbar press **⇢ Use in the Lab**. The Lab asks the designer for the project and its
HDL, writes them with a model description (`design.json`) into `emulation/` next to the project, and uses that
design for the FPGA boards dropped from then on. What it takes from the project:

| In the model description | From |
|---|---|
| top unit and HDL files | the project's top unit and the generated Verilog |
| clock port and frequency | the clock constraint in Pins (else the simulation setup) |
| reset port and polarity | the simulation setup |
| SPI pins and mode | the Debug workspace's SPI tab (else the port names) |
| the other pins | every other port: a switch per input bit, a lamp per output bit |
| model | `netlist` for a device family Yosys knows, else `rtl` |

Without this step the board uses the copy of the design in `examples/mechatronics/fpga/spi_bridge`.

In **Design**, drag **F28069M + Spartan-6 (SPI)** from *Dev boards* onto the schematic.

![The board with the FPGA's pins as parts](../images/fpga-spi-board.png)

The board is a LAUNCHXL-F28069M with the FPGA wired like this:

| FPGA pin | MCU | |
|---|---|---|
| `spi_sclk` | GPIO18 (SPICLKA) | SPI-A, mode 0, 16-bit words |
| `spi_mosi` | GPIO16 (SPISIMOA) | |
| `spi_miso` | GPIO17 (SPISOMIA) | |
| `spi_cs_n` | GPIO19 (SPISTEA) | |
| `irq` | GPIO25 | an output named `irq`, if the design has one |
| every other pin | — | a lamp or a switch on the schematic |

Press **Run**. The Lab compiles the model (a few seconds the first time, then cached), starts Renode with the
firmware, and both advance in step. The firmware
(`examples/mechatronics/firmware/devboards/boards/f28069_fpga.c`) checks the ID, tests the scratch register and
then walks a light over the FPGA's LEDs, one SPI write per step.

![After a run: the instruments show the FPGA's LEDs and the firmware's answers](../images/fpga-spi-run.png)

The board's **serial monitor** card in the Instruments dock shows what the firmware found:

![The firmware's console](../images/fpga-spi-console.png)

```text
fpga id 0xA6 version 1.0
scratch register ok
blink 1 leds 0x01 buttons 0x00 frames 9
```

Run again and switch **FPGA btn0** on while it runs (the switches in the Instruments dock are live): the design
raises `irq`, GPIO25 goes high, and the firmware reads BTN over SPI and reports it (`irq: buttons 0x01`). The
read clears `irq`, so LD3 is lit only for a moment. A button that is already on when the run starts is seen by
the firmware's first ordinary read of BTN, without the `irq` line.

![The interrupt reaches the firmware](../images/fpga-spi-irq.png)

## With an Artix-7 or Spartan-7

Two more boards carry the same design on a 7-series FPGA: **F28069M + Artix-7 (SPI)** (XC7A100T-2FGG484) and
**F28069M + Spartan-7 (SPI)** (XC7S50-2CSGA324). They run the same firmware. There is no real board with these
pairs, so the pads in `artix7.xdc` and `spartan7.xdc` are a free choice.

By default the model is the netlist. With `"model": "image"` it is the **bitstream**: the file that would configure the
device, decoded back into the logic it holds. The image comes from one of two places:

* from the HDL: Yosys, nextpnr-xilinx and the Project X-Ray tools make it (about half a minute for this design);
* from you: `"image": "top.bit"` names a file made by Vivado or any other tool. `hdl` may then be left out.

```bash
export XRAY_DB=/path/to/prjxray-db      # github.com/f4pga/prjxray-db
export OPENXC7=/path/to/openxc7         # only to make an image: the unpacked openXC7 package
python -m embeddyn.mechatronics.fpga build examples/mechatronics/fpga/spi_bridge/artix7.json --model image
```

`constraints` names the `.xdc` file with the pad of every port; it has to be the one the image was made with. `part` may
be the order code (`XC7A100T-2FGG484C`) or the print on the package (`xc7s50csga324abx2617`). The report lists what
the image holds and `unnamed_bits`, the set bits the database does not know; it should be 0. Cells without a model stop
the build with their name; the [FPGA emulator page](../tools/fpga-emulator.md) lists them.

In the HDL workspace the same works from **Pins** on: choose the family Artix-7 or Spartan-7, give every port a pad, and
**Compile** makes the `.bit` when the designer is started with `OPENXC7` and `XRAY_DB` set. With `FPGA_EMULATOR_HOME`
set as well, **Debug** runs that image. `examples/artix7-spi-bridge` of the designer is this design. Routing delays are
not part of any of these models.

## A finished Spartan-6 image on a board

For a board whose FPGA image exists but whose HDL is not at hand, `embeddyn.mechatronics.fpga.spartan6` programs the
image into an emulated chip, decodes what the chip then holds back into the logic it configures and compiles that to a
library. A `.ucf` file with a `NET name LOC="P100";` line for each used pad gives the pins their names:

```bash
export OSS_CAD_SUITE_ROOT=...  PRJCOMBINE_SPARTAN6=.../spartan6.txt
python -m embeddyn.mechatronics.fpga.spartan6 top.bit board.ucf out/ --part xc6slx9-tqg144 --clock CLK=20000000
python -m embeddyn.mechatronics.fpga.spartan6 top.mcs board.ucf out/ --part xc6slx9-tqg144 --clock CLK=20000000 --flash M25P40
```

The real openFPGALoader does the programming, over an emulated JTAG cable, and the file type decides the route:

| File | Route |
|---|---|
| `.bit` | straight into the FPGA's configuration memory; on a real board it is gone with the power |
| `.mcs` | a bridge design is loaded into the FPGA first; through it the external flash (`--flash`) is erased, written and verified; after the reset the FPGA configures itself from the flash |
| `.bin` | the plain bytes of a flash, read as they are |

`--direct` reads a `.bit` or `.mcs` without programming anything. A `.mcs` as the `image` of an Artix-7 or Spartan-7
design takes the same route; name its flash with `"flash"` in the design file.

`out/fpga.so` runs in the `FpgaPins` peripheral, which has as many pins as the image and is wired by name. With a TI
Concerto (F28M35x) as the microcontroller, in a Renode script:

```text
include @embeddyn/mechatronics/fpga/runtime/FpgaPins.cs
include @embeddyn/mechatronics/fpga/runtime/FpgaPinsConcerto.cs
machine LoadPlatformDescriptionFromString "fpga: Miscellaneous.FpgaPins @ sysbus 0xF0900000 { pollHz: 500000 }"
fpga Load @out/fpga.so
fpga SpiPins "SCLK" "MOSI" "CSn" "MISO" 1       # SPI mode 1
fpga FromSsi ssi0 75000000                       # frame size and clock come from the SSI's registers
fpga FromGpio pins 0 "PWM1A"                     # FPGA input follows GPIO0
fpga ToGpio pins 6 "TICK"                        # GPIO6 follows the FPGA's output
fpga LogTransfers "transfers.txt"
```

A large image runs hundreds of times slower than its clock (about 120,000 clock cycles a second for 4,600 LUTs and
5,600 flip-flops). `fpga Speed 0.02` runs the FPGA's clock at a fiftieth and `fpga Speed 0` stops it, for example while
the processors boot; SPI transfers are always clocked in completely at the real ratio of the two clocks. What the
FPGA times itself, such as a control tick, slows down by the same factor. With several processors on the machine, set
`emulation SetGlobalQuantum` well below the period of the signals between them.

### On the Lab's schematic

The peripheral shows every pin on the emulated bus, so a schematic can read and drive it. Pin `k` is the k-th name of
`fpga Outputs` or `fpga Inputs`:

| Address | What |
|---|---|
| `0xF0900000` | SPI transfers so far |
| `0xF0900014` | clock speed (float, writable) |
| `0xF0900100 + 4 k` | level of output pin `k` |
| `0xF0900300 + 4 k` | level of input pin `k` (writable) |
| `0xF0900500 + 4 k` | how much of the time since the last read output pin `k` was high (float), for PWM |

To draw the microcontroller and the FPGA as two parts although one Renode runs both, give the FPGA the backend
[`renode-part`](../reference/instances-and-fmi.md#several-chips-in-one-renode).

Not covered: 18 Kbit block RAMs, DCMs, IODELAY and SERDES (the build stops and names the block), encrypted images,
pad and routing delays, and the time a PLL takes to lock.

## A whole drive: two cores and an FPGA

`examples/mechatronics/fpga/servo_drive` is a complete two-axis servo drive in source: a CANopen node on the Cortex-M3 and
the control loops on the C28x of an F28M35H52C1, and an Artix-7 with encoders, PWM, dead time, watchdogs and a
checksummed SPI port, run from its bitstream. `embeddyn.mechatronics.fpga.pins` builds the model, from an image or from HDL:

```bash
cd examples/mechatronics/fpga/servo_drive
make model model-rtl       # python -m embeddyn.mechatronics.fpga.pins image/servo_io.bit image/arty_a7.xdc build/image --part ... --clock CLK=100000000
make check                 # image against HDL pin by pin, then the drive with both firmwares
```

`servo-drive.yaml` is the same system for the Lab. The example's `README.md` lists the CANopen objects and what each make target needs.

## Your own design

Any design with one clock and an SPI slave on four pins works the same way: make it in the designer, give it a
clock constraint, save it, press **Use in the Lab** and drop the board. The firmware then has to be yours too:
set the board part's firmware to your ELF (SPI-A master on GPIO16–19).

Limits of the model interface: one clock, at most 32 input and 32 output bits besides the SPI pins, no
bidirectional pins, Verilog or SystemVerilog only.

## Without the GUI

The same parts work from a shell.

```bash
# the bench of the design (Icarus Verilog)
iverilog -g2012 -o /tmp/spi_bridge_tb examples/mechatronics/fpga/spi_bridge/hdl/spi_bridge*.v && vvp /tmp/spi_bridge_tb

# build the model; prints the library and the cell counts
python -m embeddyn.mechatronics.fpga build examples/mechatronics/fpga/spi_bridge/design.json
python -m embeddyn.mechatronics.fpga build examples/mechatronics/fpga/spi_bridge/design.json --model rtl

# run the firmware on the board in Renode and check its console
python -m embeddyn.mechatronics.devboards check launchxl_f28069m_fpga
```

The description of a design is a small JSON file:

```json
{
  "name": "spi_bridge",
  "part": "XC6SLX9-2TQG144C",
  "top": "spi_bridge",
  "hdl": ["hdl/spi_bridge.v"],
  "clock": {"port": "clk", "hz": 12000000},
  "reset": {"port": "rst_n", "active": "low"},
  "spi": {"sclk": "spi_sclk", "mosi": "spi_mosi", "cs": "spi_cs_n", "miso": "spi_miso", "mode": 0, "hz": 1000000},
  "inputs": [{"port": "btn", "width": 4}],
  "outputs": [{"port": "led", "width": 8}, {"port": "irq"}],
  "model": "netlist"
}
```

In Renode the FPGA is one peripheral, registered on the SPI controller and on the system bus:

```text
fpga: SPI.FpgaSpiBridge @ { spia; sysbus 0xF0900000 }
    mode: 0
    spiHz: 1000000
    9 -> gpio@25
```

```text
include @embeddyn/mechatronics/fpga/runtime/FpgaSpiBridge.cs
sysbus.spia.fpga NamePins "sclk,mosi,cs_n,btn0,btn1,btn2,btn3" "miso,led0,led1,led2,led3,led4,led5,led6,led7,irq"
sysbus.spia.fpga Load @model.so 12000000
sysbus.spia.fpga Trace @fpga.vcd        # every pin change as a VCD file
```

`embeddyn.mechatronics.fpga.platform_text` and `script_lines` write these lines for a design and any SPI
controller, so the bridge is not tied to the F28069: any Renode machine with an SPI master can carry it.

The bus window is how the Lab (and a test) reaches the pins that are not wired to the MCU:

| Offset | Access | Meaning |
|---|---|---|
| `4 × k` | read | output lane `k` (lane 0 is MISO) |
| `0x100 + 4 × k` | read, write | input lane `k` (lanes 0–2 are SCLK, MOSI, CS) |
| `0x200` | read | all output lanes as one word |
| `0x204` | read, write | all input lanes as one word |
| `0x208` | read | SPI frames seen |

## How time works

The model runs on its own clock, the MCU on Renode's virtual time. The bridge advances the model to the
machine's time on every poll (1 kHz by default) and before every SPI word; an SPI word is clocked bit by bit at
`spiHz`, so during a transfer the model may run slightly ahead of the machine and waits for it afterwards. The
effects to know:

* A pin wired to the MCU (`irq`) is seen by the firmware within a poll period (1 ms), not within a clock cycle.
* The SPI timing the FPGA sees is ideal: exact `spiHz`, no skew. Set `spiHz` to what the firmware programs.
* Speed: the model costs about 1.3 s (RTL) to 2.7 s (netlist) of wall time per simulated second at 12 MHz on a
  desktop PC, on top of the MCU. A slower design clock is faster in proportion.

## Troubleshooting

| Symptom | Cause |
|---|---|
| "the model builder needs verilator" (or yosys) | the tool is not on the path and `OSS_CAD_SUITE_ROOT` is not set |
| "the SPI clock is too fast for the design clock" | `spi.hz` above an eighth of `clock.hz`: the design samples SPI on its clock |
| "no SPI MOSI pin" on *Use in the Lab* | the port names give no hint: choose the pins in Debug → SPI and save |
| "the design needs a clock" | add a clock constraint in Pins and save the project |
| the firmware prints a wrong ID | the SPI mode or the pins of your design differ from the firmware's |
| *Use in the Lab* shows an old design | the designer sends the *saved* project: save first |
