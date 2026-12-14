# Integrated tools

embeddyn emulates firmware, electronics and mechanics together; the tools on these pages cover the rest of a
product's engineering around that core: the pinout, the FPGA, the harness, the enclosure and its thermal design,
the operator's screens, and the probes that reach real hardware. Each is a separate project carried as a Git
submodule under `externals/`, runs as a program of its own, and is shown or driven by a workspace of the
[Lab](../reference/lab.md).

```mermaid
flowchart TB
  subgraph Lab[embeddyn Lab]
    PINS[Pins]
    HDL[HDL]
    HAR[Harness]
    MECH[Mechanical]
    UI[UI]
    ST[States]
    EMU[Emulation]
  end
  PINS --- PC[pin_configurator]
  HDL --- OH[openhdl-designer]
  OH -- hardware target --> OFL[openFPGALoader]
  OH -- emulator target --> FE[fpga_emulator]
  FE --- RN
  PC -- FPGA bring-up --> OFL
  HAR --- RC[route_core]
  MECH --- SC[solidcraft]
  SC -- runs --> CFD[cfd-solve companion]
  UI --- AUI[astro_ui_designer]
  EMU --- OCD[openocd]
  OCD --- CD[cortex-debug and debug views]
  EMU --- RN[renode]
  ST --- CH[chsm]
```

| Tool | Submodule | Lab workspace | What it is for | Runs on |
|---|---|---|---|---|
| [Pin configurator](pin-configurator.md) | `externals/pin_configurator` | Pins | pin assignment, Zephyr overlays, SysConfig, clock trees, CANopen, FPGA bring-up | Python (Flask) |
| [OpenHDL Designer](openhdl-designer.md) | `externals/openhdl-designer` | HDL | FPGA design: components, registers, HDL generation, simulation, build, debug on emulator or hardware | Node 20+ |
| [openFPGALoader](openfpgaloader.md) | `externals/openFPGALoader` | (used by HDL and Pins) | programming FPGAs over JTAG/SPI/DFU, flash, chain detection | C++ |
| [FPGA emulator](fpga-emulator.md) | `externals/renode/tools/fpga_emulator` (inside Renode) | HDL (Debug → Emulator) | FPGA configuration images decoded back to logic and run in Renode: iCE40, ECP5, 7-series, Zynq PL, Spartan-6, Virtex-II/4, Gowin; Arria 10 SoC (designs synthesised to atoms, beside the emulated HPS) | Python, Verilator |
| [RouteCore](routecore.md) | `externals/route_core` | Harness | wiring harnesses: connectors, cables, routing, design rules, manufacturing exports | Node 22.5+ |
| [SolidCraft](solidcraft.md) | `externals/solidcraft` | Mechanical | parametric 3-D CAD; exports to MuJoCo, Webots, FEM | Rust |
| [SolidCraft Multiphysics](solidcraft-multiphysics.md) | (same) | Mechanical | airflow, heat, natural convection, dust in the design | Rust + `cfd-solve` |
| [Universal UI Designer](ui-designer.md) | `externals/astro_ui_designer` | UI | operator panels and display screens (web, Qt, Python, LVGL) | Node 22+ |
| [CHSM](chsm.md) | `externals/chsm` | States | hierarchical state machines: drawing and linear view, checks, simulation, code in ten languages, live view, cortex-debug | Python |
| [OpenOCD](openocd.md) | `externals/openocd` (with its own submodules) | Emulation, debug launches | hardware debug and programming, TI C2000/MSPM0, Microchip PICkit/ICD, dsPIC30F | C |

Renode, the emulator itself, is the `externals/renode` submodule; see [Build Renode with custom
cores](../guides/build-renode.md) and the [Renode adapter](../reference/renode.md).

## Fetching them

The submodules are optional: each Lab workspace says what it is missing and works without the others.

```bash
git submodule update --init externals/pin_configurator externals/chsm            # only the ones you need
git submodule update --init --recursive externals/openocd                        # OpenOCD with its submodules
```

or through the bootstrap, which also records the exact revision in `embeddyn.lock.json`:

```bash
python bootstrap.py sync openocd openFPGALoader
```

All of them are in the `tools` group of `embeddyn.yml`. `externals/solidcraft` is declared shallow, as it is large.
See [Bootstrap and dependency versioning](../BOOTSTRAP_AND_DEPENDENCY_VERSIONING.md) for `sync`, `update` and how a
new submodule revision is qualified and committed.

## Common pattern

Every tool is a separate program; the Lab never links it in.

- **Web tools** (pin configurator, OpenHDL Designer, RouteCore, UI designer) are started by the Lab as child
  processes on a free localhost port and shown in the workspace's frame; they stop with the Lab. Each has a
  `…_HOME` variable naming its checkout and, for Node tools, a `…_NODE` variable naming the Node to use.
- **SolidCraft** has its own native window; the Lab reads designs through `solidcraft-cli` and talks to an open
  window over its control channel.
- **OpenOCD and openFPGALoader** are command-line programs, found through `OPENOCD_BIN` or the path, and run for a
  session or an operation.
- Their data stays out of the checkout, under `~/.local/share/embeddyn/<tool>/`.

## Updating a tool

A submodule points at one commit. To take a newer one:

```bash
cd externals/route_core && git fetch && git checkout <commit> && cd -
git add externals/route_core          # and embeddyn.lock.json, when the bootstrap tracks it
```

Each tool keeps its own documentation in its submodule (the pages here name where); the pages in this section
describe what embeddyn uses and how, and are kept in step with those.
