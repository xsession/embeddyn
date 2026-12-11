# OpenOCD (xsession fork)

**Submodule** `externals/openocd` · **Lab workspace** Debug probe (OpenOCD Studio), Emulation (sessions), debug launches · **Language** C, Tcl,
TypeScript (GUI) · **Licence** GPL-2.0-or-later

OpenOCD is the on-chip debugger and programmer behind every hardware debug session in embeddyn, and the bridge
that lets the same debugger front ends talk to Renode's emulated cores. The submodule is a unified fork
(`xsession/openocd`) with target, adapter and programmer support that upstream does not have.

## What the fork adds

| Area | Added |
|---|---|
| **TI C2000** | a C28x target backend (`src/target/c28x.c`) with a flash kernel for the F28069; device presets for TMS320F28069, F280049 and F28M35x; generic scan helpers |
| **TI probes** | XDS100v2 and XDS100v3 FTDI configurations (and an experimental XDS100v2 SWD wiring); XDS110 retained |
| **TI MSPM0** | MSPM0C1103 and MSPM0C1104 target configurations, XDS110/CMSIS-DAP boards, an experimental XDS100v2 path |
| **Microchip programmers** | one Tcl command surface for PICkit 2 (`pk2cmd`), PICkit 3, PICkit 4 and ICD 4 (MPLAB IPECMD), plus CMSIS-DAP interface presets for PICkit 4 and ICD 4 |
| **dsPIC30F debugging** | a native RI4 layer (`src/target/mchp_ri4_dspic30.c`) that loads Microchip's debug executive over a PICkit 4 or ICD 4 and serves GDB: ICSP programming with verify, halt, step, run, registers, data and program memory, software breakpoints |
| **Renode target** | `tcl/target/mchp-renode.cfg`: the Microchip custom cores (PIC16, PIC18, dsPIC) of embeddyn's Renode build behind an OpenOCD target, backed by Renode's GDB server through a separate bridge process (the file's header names it; it is not part of this tree) |
| **SVD files** | curated peripheral descriptions in `svd/` for dsPIC30F5011, dsPIC33EP128GM604, dsPIC33FJ128MC802, TMS320F28069, F280049, F28M35x and others |
| **OpenOCD Studio** | a TypeScript/React control surface in `gui/` (below) |
| **Packaging** | Linux and macOS build helpers, Docker packages, MinGW cross-packages for Windows, udev rules for the added probes |

The proprietary PIC/dsPIC ICSP algorithms and device databases are not copied into the fork: the programmer
presets drive an installed MPLAB IPE, and the dsPIC30F layer reads the device scripts from the PICkit 4 pack.

## Its submodules

The fork has submodules of its own, under `externals/openocd/externals/`. Fetch them with
`git submodule update --init --recursive externals/openocd`.

| Submodule | What it is | Used for |
|---|---|---|
| `jimtcl` | Jim Tcl, OpenOCD's embedded interpreter | the build (required) |
| `libjaylink` | SEGGER J-Link support library | J-Link adapters |
| `open_microchip_tools` | research notes and Python reference for Microchip's RI4 protocol (PICkit 4 / ICD 4) | the dsPIC30F layer and the programmer presets; may be private, the build works without it |
| `cortex-debug` | the VS Code debug extension (xsession fork) | launching GDB against OpenOCD or Renode; see [Debug emulated firmware with cortex-debug](../guides/debug-firmware-cortex-debug.md) |
| `debug-tracker-vscode` | a debug-session tracker API that the views below share | dependency of the views |
| `memview` | memory views for a debug session | inspecting RAM and flash |
| `peripheral-viewer` | the SVD peripheral viewer extracted from cortex-debug, usable with any debugger | register views from the `svd/` files |
| `rtos-views` | RTOS thread and queue views | FreeRTOS, Zephyr and other RTOS-aware debugging |

The VS Code extensions are separate projects with their own `package.json`; build or install them from their folders (the embeddyn extension built by `build-vscode-extension.sh` is a different one).

## Building

```bash
git submodule update --init --recursive externals/openocd
cd externals/openocd
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
ctest --test-dir build
```

Do not configure with a narrow `--enable-targets=`: the C28x and Microchip backends must be built in. Packages for
other platforms: `docker compose -f docker/compose.yaml up --build` (Linux and Windows archives under
`artifacts/`), or `./docker/scripts/build-macos-package.sh`.

The bootstrap can fetch and update it like the other tools:

```bash
python bootstrap.py sync openocd
```

See [Bootstrap and dependency versioning](../BOOTSTRAP_AND_DEPENDENCY_VERSIONING.md) for `update` and `--adopt`.

## How embeddyn uses it

- **Emulation workspace.** The Lab starts OpenOCD sessions next to Renode and native sessions
  (`embeddyn/local/emulation.py`). It looks for the program in `OPENOCD_BIN`, then on the path; a session needs a
  configuration script. The header's tool lamps show whether it was found.
- **Debugging hardware and emulation alike.** The same cortex-debug launch works against a real probe (OpenOCD
  as GDB server) or Renode (its own GDB server, `servertype: external`). The setup builder
  (`python -m embeddyn.mechatronics.devboards setup`) writes both kinds of launch for a firmware folder; see
  [tutorial 13](../tutorials/mspm0c1104-pinout-debug.md).
- **C2000 F28069M.** `interface/ftdi/xds100v2.cfg` with `target/ti/tms320f28069.cfg` debugs the LAUNCHXL-F28069M
  with a native c28x GDB.
- **dsPIC30F.** `examples/microchip/dspic30f5011-pickit4-debug.cfg` and its cortex-debug launch debug a
  dsPIC30F5011 over a PICkit 4 with `pic30-elf-gdb`; the same tools also work against the Renode dsPIC30F model.

```bash
# TI C2000 over an XDS100v2
openocd -f interface/ftdi/xds100v2.cfg -f target/ti/tms320f28069.cfg

# dsPIC30F5011 over a PICkit 4 (programs, loads the debug executive, serves GDB on :3333)
openocd -f examples/microchip/dspic30f5011-pickit4-debug.cfg
```

## OpenOCD Studio

`externals/openocd/gui` is a local debugging workstation for OpenOCD (Node 20 or newer; browser or Electron): a
React front end and a Node bridge to OpenOCD's Tcl server. It composes sessions from board, interface and target
files it discovers in `tcl/`, detects USB probes, streams OpenOCD's output, and has panels for run control,
breakpoints and watchpoints, memory, registers, flash banks, image load and verify, RTT and semihosting, SVD
peripheral views, RTOS awareness, PLD bitstreams and SVF/XSVF playback. Every command it sends is logged. See
`gui/README.md`.

### In the Lab, and by link

The Lab's **Debug probe** workspace runs the studio in a frame
([how](../reference/lab.md#debug-probe-and-fpga-loader-workspaces)). For that, and for use without the Lab:

- The bridge serves the built page itself: `node dist-electron/server.mjs` after `npm run build` gives the whole
  studio on `http://127.0.0.1:4500/` (`OPENOCD_GUI_PORT`), with `/api/health`. A page served that way talks to its
  own address; `?ws=` still overrides it.
- `OPENOCD_GUI_EMBED_ORIGINS` (space separated) names the origins that may frame the page; without it, none.
- A link can carry the session: `?target=stm32f4x.cfg`, `?interface=stlink.cfg`, `?board=st_nucleo_f4.cfg`,
  `?page=flash`.
- Session Setup filters the 1,200 scripts as you type (any words of the name or its description, arrow keys and
  Enter), says when a name is not in the catalog, and keeps the last eight launched sessions one click away.
  Alt+1 to Alt+9 switch pages.

## Its own documentation

| Topic | In the submodule |
|---|---|
| index and C4 model | `docs/index.md`, `docs/architecture/` |
| TI targets | `docs/targets/ti_c2000_support.md`, `ti_tms320_family_support.md`, `ti_mspm0c1103.md`, `ti_mspm0c1104.md` |
| Microchip programmers | `docs/programmers/microchip_pickit_icd.md`, `ti_xds100.md`, `avrdude.md` |
| dsPIC30F debugging | `docs/development/dspic30_debug.md`, `pickit4_ri4_lessons.md` |
| VS Code | `docs/usage/vscode_cortex_debug_openocd_mcus.md` |
| what is supported | `docs/reference/support_matrix.md` (483 board, 172 interface, 21 FPGA and 22 CPLD configurations) |
