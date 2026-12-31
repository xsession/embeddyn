# FPGA emulator

!!! tip "Where to read what"
    This page says how **embeddyn uses** the tool. The tool's **own manual** (install, first steps, every screen,
    troubleshooting) comes from its repository: [start here](../services/renode/index.md). For the Lab tab that shows it, see
    [the tab's page](../lab/hdl.md).

**Submodule** `externals/renode/tools/fpga_emulator` (inside the Renode submodule) · **Lab workspace** HDL (Debug →
Emulator), the [FPGA + MCU on SPI](../guides/fpga-mcu-spi.md) guide · **Language** Python, Verilog, C++ (runtime) ·
**Runs on** Renode 1.17.1 with Verilator, Yosys and Icarus Verilog (the OSS CAD Suite)

The FPGA emulator runs an FPGA design as a Renode peripheral. It can start from three kinds of input, in this order
of preference:

1. **The configuration image** (`.bit`, `.fs`, `.bin`). The image is decoded back into the logic it configures.
2. **A post-fit netlist** of the vendor's primitives.
3. **The RTL.**

The model is compiled with Verilator and clocked in Renode time, next to the emulated MCUs. Board pins, external
SRAM, several clocks with their phases, and clock and timing checks are part of the same runner.

The pilot lives in `FPGA-Emulation-Pilot/`. Its `README.md` is the full reference; `ARCHITECTURE.md` covers the
design and the device coverage. The submodule's own `docs/` explains step by step how a bitstream becomes a running model
(`mkdocs serve` in its folder). This page says what is there and how embeddyn uses it.

## Families

| Family | From an image | Reader and database | What runs |
|---|---|---|---|
| Lattice iCE40 | yes | `iceunpack` + `icebox_vlog` (Project IceStorm) | logic, carry, block RAM; PLLs stop the import |
| Lattice ECP5 | yes | `lattice/trellis.py` on the Trellis database | logic, carry, registers, global clocks, plain pads; block RAM, DSP, PLL and tristate pads are open |
| AMD Artix-7, Spartan-7 | yes | `xilinx/xray.py` on the Project X-Ray database (`XRAY_DB`) | logic, carry, wide muxes, block RAM, LUT RAM/SRL, DSP48E1, IDDR/ODDR, ISERDES/OSERDES, latches, clock switches and dividers, tristate and differential pads, PLL/MMCM; FIFO/ECC BRAM, XADC and transceivers stop the import. Compressed images are read. Whole designs were checked on images for the XC7A100T-2FGG484 and XC7S50-2CSGA324 |
| AMD Zynq-7000 | programmable logic only | the same reader, `zynq7` part of the database | the PL of a XC7Z010 image (`zynq7-selftest`); the ARM side is Renode's own Zynq platform |
| Xilinx Spartan-6 | yes | `xilinx/spartan6.py` on Project Combine (`PRJCOMBINE_SPARTAN6`) | the general fabric; block RAM, DSP48A1, DCM/PLL and pad registers stop the import |
| Xilinx Virtex-II / II Pro, Virtex-4 LX/SX | yes | `xilinx/virtex2.py`, `xilinx/virtex4.py` on Project Combine (`PRJCOMBINE`) | fabric checked on public images (XC2VP30, XC4VLX25); block RAM, LUT RAM, DCM and DDR are open |
| Gowin GW1N/GW2A | yes | `gowin/apicula.py` on Project Apicula | logic, long wires, LUT RAM, BSRAM, MULT9X9/18X18, rPLL; registered DSP, other PLL outputs, OSC and IOLOGIC are open |
| Intel Arria 10 SoC | no | Verilog synthesised by Yosys to open atom models (`intel/twentynm_cells.v`, `tools/intel_netlist.py`) | ALM logic, registers, M20K and MLAB memories, the DSP block; the netlist is checked against its RTL. The HPS side (dual Cortex-A9) is a Renode platform; see below. PLLs and Quartus netlists are open |

The pilot has 51 cases (`cases/`). Each one names its input, its clocks and the expected pin values.

## Arria 10 SoC: FPGA beside the hard processor system

The Arria 10 SoC dev kit runs as one Renode machine: `platforms/boards/intel-arria10-socdk.repl` for the HPS (two
Cortex-A9 cores, GIC, timers, UART, I2C, SPI, GPIO, USB, DMA, Ethernet MAC, and the board's EEPROM, Ethernet PHY
and A10SR system chip) and an FPGA design behind the lightweight HPS-to-FPGA bridge at `0xFF200000`.

`tools/bus_case.py` builds the fabric side. It synthesises `hdl/a10_hps_demo.v` (or your design with the same Avalon-MM
port list) to Arria 10 atoms, compares that netlist with the RTL in Icarus Verilog, and Verilates it into
`fpga_bus.so` with `FpgaBus.cs`. The design's interrupts reach the GIC from SPI 19 (interrupt ID 51) onward. The
fabric clock runs in virtual time: each bridge access advances it by the cycles that access takes.

```bash
python3 tools/bus_case.py -o /tmp/a10bus
cd /path/to/renode
renode -e "set fabric @/tmp/a10bus/fpga_bus.so; include @/tmp/a10bus/FpgaBus.cs; include @tools/arria10/tests/a10-fabric.resc"
```

Bare-metal code is built with the `arria10_hps` profile of the MCU emulation kit. The register test
`tools/arria10/tests/main.c` checks the HPS peripherals and, when a design is loaded, the fabric's registers, M20K
memory, DSP product and timer interrupt. Linux 6.6 (`socfpga_defconfig`) boots on both cores to a shell from an
initramfs; the SD/MMC host is not modelled. Details: `tools/arria10/README.md` in the Renode tree.

## Checked on real boards

Two boards were compared with their decoded images and the source design. SRAM loads only: flash was never written.

- **Digilent Basys 3** (XC7A35T): `artix7-basys3-selftest`, plus the clock cases.
- **Sipeed Tang Nano 20K** (GW2AR-18): `tang-selftest`, `tang-selftest-fabric`, `tang-blocks` and the clock cases.

In the self-test cases, each byte sent over the UART is folded through memories, multipliers and adders. A wrong
cell therefore changes every later reply.

## Clocks, timing and phase

- **`clocking.py`** finds the clock root of every register, and setup and hold violations on the delay tables. It
  also finds unsynchronised crossings, combinational loops and PLLs outside their range. Delay graphs exist for
  Gowin (`gowin/timing.py`) and 7-series (`xilinx/timing.py`). A case opts in with a `timing` entry in its
  `case.json`.
- **`act_out`** rewrites the design so that inputs that miss setup see values one edge old. The `-late` cases use it
  to count wrong results the way an overclocked board shows them.
- **Several clocks with phase and duty cycle** (runtime ABI 2). A case lists them in `clocks`; PLL outputs take the
  phase and duty decoded from the image.
- **`tools/phase_probe.py`** measures PLL phase and duty on a board by equivalent-time sampling. On the Basys 3 it
  matched the decoded 90° and 25 % duty within 3°.

## Running it

```bash
. /path/to/renode/env.sh                       # RENODE_BIN
export PATH=/path/to/oss-cad-suite/bin:$PATH   # verilator, yosys, iverilog, icestorm, trellis, apicula
cd externals/renode/tools/fpga_emulator/FPGA-Emulation-Pilot
python3 run.py --renode "$RENODE_BIN" --out /tmp/fpga-out        # every case
python3 run.py --case ecp5-probe --image my_design.bit           # one case, your image
python3 -m unittest tests.test_families tests.test_images        # unit tests
```

| Variable | Needed for |
|---|---|
| `XRAY_DB` | 7-series and Zynq images: one or more Project X-Ray database roots, separated like `PATH` |
| `PRJCOMBINE_SPARTAN6` | Spartan-6 images (`spartan6.txt` of Project Combine) |
| `PRJCOMBINE` | Virtex-II and Virtex-4 images (`virtex2.txt`) |
| `FPGA_EMULATOR_HOME` | the Lab's HDL workspace, to find the readers |

In the Lab the same thing needs no command: build a design in the **HDL** workspace, then **Debug** with the switch on **Emulator**. The decoder starts from the programming file that the build made:

![The built image that the emulator decodes](../images/lab/hdl-build.png)

## How embeddyn uses it

- **HDL workspace, Debug → Emulator.** [OpenHDL Designer](openhdl-designer.md) runs the built bitstream decoded
  to a model (iCE40 through IceStorm, ECP5 through the Trellis reader, Artix-7 and Spartan-7 through
  `xilinx/xray.py`). Without a reader for the family, it runs the synthesised netlist on the family's cell models
  (Spartan-6, 7-series, Gowin), else the HDL.
- **FPGA beside an MCU.** The [FPGA + MCU on SPI](../guides/fpga-mcu-spi.md) guide puts a Spartan-6 and an F28069 in
  one Renode machine.
- **A dual-core MCU and an FPGA from its bitstream.** `examples/mechatronics/fpga/servo_drive`: see
  [the guide](../guides/fpga-mcu-spi.md#a-whole-drive-two-cores-and-an-fpga).
- **A processor in the FPGA.** [A processor inside the FPGA](../guides/soft-mcu-in-fpga.md) runs C firmware on a RISC-V core;
  the cases `artix7-100t-riscv` and `spartan7-50-riscv` do it from a bitstream.
- **Programming the real board.** [openFPGALoader](openfpgaloader.md) loads the same image into the board's SRAM.

To look inside a design while it runs, use the [FPGA debug](../lab/fpga-debug.md) tab of the Lab. It holds the HDL, the
netlist or the decoded bitstream at any clock.

## What is not established

- **Vendor tools.** No Vivado-routed logic has been run. Quartus netlists and Arria 10 programming files are not
  read, and the Arria 10 atoms are open models, not compared with Quartus simulation.
- **Hard blocks.** The import stops with `Unresolved active resources` on the hard blocks listed above.
- **Timing.** Delays come from the open databases' tables. Each was compared against one board at room
  temperature.

The full list is in the pilot's README under *What is not established*.
