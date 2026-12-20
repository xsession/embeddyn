# OpenHDL Designer

**Submodule** `externals/openhdl-designer` · **Lab workspace** HDL · **Language** TypeScript (Node server, web UI,
VS Code extension) · **Licence** MIT

OpenHDL Designer is an offline FPGA design workbench in the class of HDL Designer and EASE (a clean-room work: no
code, asset or file format of those tools is used). One `.ohdl.json` project holds components with bus interfaces
and register maps, a hierarchical design, pin constraints, a simulation setup and a build and debug target.

## Workspaces

| Workspace | What it does |
|---|---|
| **Project** | overview, device, top unit, checks at a glance |
| **Library** | components and bus definitions by vendor, library, name and version (VLNV); IP-XACT import and export |
| **Component** | ports, parameters, bus interfaces with port maps, memory maps with registers and bit fields, file sets, implementation as text, state machine or truth table |
| **Design** | hierarchical block diagram; a bus interface connects with one line, single wires as ad hoc nets |
| **Memory** | the address spaces of the masters and the register maps they reach |
| **Pins** | package view and assignment table (location, I/O standard, pull, drive, slew), clocks; reads and writes QSF, SDC, XDC, PCF, LPF, UCF and CST |
| **HDL** | the generated SystemVerilog, Verilog or VHDL, register banks (APB4, AXI4-Lite, Wishbone, Avalon-MM), C headers, register pages, constraints, IP-XACT |
| **Simulation** | generated testbench, Icarus Verilog or Verilator, wave window with cursors, markers, radix and edge stepping |
| **Build** | Yosys synthesis, place and route with nextpnr for iCE40 and ECP5 and with nextpnr-xilinx for Artix-7 and Spartan-7, bitstream; resource use, Fmax, netlist viewer |
| **Debug** | one design on two targets, switched in the toolbar: the **emulator** or the **physical FPGA** |

Integrity checks run while you edit: bus compatibility, port maps, address and field overlaps, pin clashes.

## Debug: emulator or hardware

| | Emulator | Hardware |
|---|---|---|
| What runs | the built bitstream decoded back to a model (iCE40 with Project IceStorm; ECP5 through the Trellis reader of `fpga_emulator`, Artix-7 and Spartan-7 through its Project X-Ray reader), else the synthesised netlist on the family's cell models (Spartan-6, 7-series, Gowin), else the HDL | the device, loaded or flashed with [openFPGALoader](openfpgaloader.md) |
| Pins | read and driven directly | through the generated debug probe |
| Waves | recorded from launch | none |
| Time | simulated, in steps | real |

The **debug probe** is a serial bridge wrapped around the top unit (`debug/<top>_dbg.sv`). It needs a clock
constraint and two pins, `dbg_rx` and `dbg_tx`; the host reads a snapshot of the pins and forces inputs at 115200
baud. The **SPI** tab is an SPI master on four pins of the design, so an SPI slave can be tried before the
microcontroller's firmware exists.

Spartan-6 parts (xc6slx4 to xc6slx45) have their packages, pins and banks built in; for them the open flow stops
at the netlist and the constraints are exported for ISE.

Artix-7 and Spartan-7 parts (xc7a35t to xc7a200t, xc7s50) have theirs built in too, from the Project X-Ray
database. **Compile** makes a `.bit` for them when the server finds nextpnr-xilinx and the X-Ray tools: `OPENXC7`
names the unpacked openXC7 package and `XRAY_DB` the database. Every port needs a pad. `examples/artix7-spi-bridge`
is such a design for an XC7A100T.

## Running it

It needs Node 20 or newer and pnpm (through corepack), and the tools of the
[OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) (Yosys, nextpnr, Icarus Verilog, Verilator,
Project IceStorm) on the path or under `OSS_CAD_SUITE_ROOT`.

```bash
cd externals/openhdl-designer
corepack enable
pnpm install && pnpm build
OPENHDL_HOST=127.0.0.1 OPENHDL_PORT=4310 pnpm start      # API and UI on one port
```

`pnpm dev` runs the UI on port 4300 and the API on 4310 for development; `docker compose up --build` runs it with
a pinned OSS CAD Suite inside. Only commands listed in `OPENHDL_ALLOWED_TOOLS` may be run by the local service.

!!! tip "On a drive that is short of file records"
    `pnpm install` creates many thousands of files. If the checkout lives on a drive that runs out of file records
    (an NTFS volume, for one), build a copy on a local or memory file system and point `OPENHDL_DESIGNER_HOME`
    at it, or link it as `~/.local/share/embeddyn/openhdl-designer`: every Lab then finds it, however it was started.

## How embeddyn uses it

- The Lab's **HDL** workspace shows the built server in a frame (`embeddyn/mechatronics/gui/hdl.py`). The Lab
  starts it as a child process on a free port when the Lab starts; **Start** does it for a server that was stopped
  or not autostarted. **Open in** picks the first view, **Project** a saved project.
- **⇢ Use in the Lab** makes the chosen project the FPGA of the FPGA dev boards (LAUNCHXL-F28069M + Spartan-6):
  the Lab fetches the project and its generated HDL and writes them, with a model description, into `emulation/`
  of the project. Verilator compiles the model at the first run, and the emulated C2000 firmware talks to it over
  SPI. The guide [An FPGA beside an MCU on SPI](../guides/fpga-mcu-spi.md) walks through it with the
  `examples/spartan6-spi-bridge` project.
- **Write generated files** writes into the project's own folder under `OPENHDL_DATA`:
  `<project>/<Output directory>` (a setting of the Project workspace, `generated` when empty; it cannot point
  outside the project).
- The ECP5, Artix-7 and Spartan-7 image readers come from `externals/renode/tools/fpga_emulator` when it is
  checked out (`FPGA_EMULATOR_HOME`, and `OPENHDL_PYTHON` for Python 3.12 or newer).

| Variable | Default |
|---|---|
| `OPENHDL_DESIGNER_HOME` | a built copy at `~/.local/share/embeddyn/openhdl-designer` (a folder or a link to one), else `externals/openhdl-designer` of this checkout |
| `OPENHDL_NODE` | `node` from the path |
| `OPENHDL_DATA` | `~/.local/share/embeddyn/openhdl` when run by the Lab (`./data` standalone) |
| `OSS_CAD_SUITE_ROOT` | none: the tools on the path |
| `OPENXC7`, `XRAY_DB` | none: no Artix-7 or Spartan-7 bitstream |

The Lab API is in the [Lab reference](../reference/lab.md#hdl-workspace).

## Limits

From its feature matrix, the ones that matter most for embeddyn work:

- The hardware target has been checked in simulation only; no board was programmed during development.
- The probe reaches the top unit's pins only: no internal signals, no trigger or capture memory. Its serial link
  uses `stty`, so it works on Linux and macOS, not on Windows.
- The emulator is an event simulator, about a hundredth of real time for small designs, with no timing model.
- VHDL is generated, but simulation and synthesis run the SystemVerilog output.
- No place and route for Intel parts or for Xilinx parts other than Artix-7 and Spartan-7; no timing analysis
  beyond nextpnr's Fmax.

The complete list is `docs/FEATURE_MATRIX.md` in the submodule; the architecture is in `docs/ARCHITECTURE.md`
and the tool suite in `docs/OSS_CAD_SUITE.md`. A VS Code extension (`pnpm --filter @openhdl/vscode package`)
gives a custom editor for `.ohdl.json`, generation commands and CodeLens on HDL files.
