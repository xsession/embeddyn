# FPGA emulator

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
design and the device coverage. This page says what is there and how embeddyn uses it.

## Families

| Family | From an image | Reader and database | What runs |
|---|---|---|---|
| Lattice iCE40 | yes | `iceunpack` + `icebox_vlog` (Project IceStorm) | logic, carry, block RAM; PLLs stop the import |
| Lattice ECP5 | yes | `lattice/trellis.py` on the Trellis database | logic, carry, registers, global clocks, plain pads; block RAM, DSP, PLL and tristate pads are open |
| AMD Artix-7, Spartan-7 | yes | `xilinx/xray.py` on the Project X-Ray database (`XRAY_DB`) | logic, carry, wide muxes, block RAM, LUT RAM/SRL, DSP48E1, IDDR/ODDR, tristate pads, PLL/MMCM; FIFO/ECC BRAM and SERDES stop the import |
| AMD Zynq-7000 | programmable logic only | the same reader, `zynq7` part of the database | the PL of a XC7Z010 image (`zynq7-selftest`); the ARM side is Renode's own Zynq platform |
| Xilinx Spartan-6 | yes | `xilinx/spartan6.py` on Project Combine (`PRJCOMBINE_SPARTAN6`) | the general fabric; block RAM, DSP48A1, DCM/PLL and pad registers stop the import |
| Xilinx Virtex-II / II Pro, Virtex-4 LX/SX | yes | `xilinx/virtex2.py`, `xilinx/virtex4.py` on Project Combine (`PRJCOMBINE`) | fabric checked on public images (XC2VP30, XC4VLX25); block RAM, LUT RAM, DCM and DDR are open |
| Gowin GW1N/GW2A | yes | `gowin/apicula.py` on Project Apicula | logic, long wires, LUT RAM, BSRAM, MULT9X9/18X18, rPLL; registered DSP, other PLL outputs, OSC and IOLOGIC are open |
| Intel Arria 10 | no | netlist entry only, on open atom models (`intel/twentynm_cells.v`) | plain ALM logic and registers; not compared with Quartus; memories, DSP and PLLs are open |

The pilot has 39 cases (`cases/`). Each one names its input, its clocks and the expected pin values.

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

## How embeddyn uses it

- **HDL workspace, Debug → Emulator.** [OpenHDL Designer](openhdl-designer.md) runs the built bitstream decoded
  to a model (iCE40 through IceStorm, ECP5 through the Trellis reader). Without a reader for the family, it runs
  the synthesised netlist.
- **FPGA beside an MCU.** The [FPGA + MCU on SPI](../guides/fpga-mcu-spi.md) guide puts a Spartan-6 and an F28069 in
  one Renode machine.
- **Programming the real board.** [openFPGALoader](openfpgaloader.md) loads the same image into the board's SRAM.

## What is not established

- **Vendor tools.** No Vivado-routed logic has been run. Quartus netlists and Arria 10 programming files are not
  read.
- **Hard blocks.** The import stops with `Unresolved active resources` on the hard blocks listed above.
- **Timing.** Delays come from the open databases' tables. Each was compared against one board at room
  temperature.

The full list is in the pilot's README under *What is not established*.
