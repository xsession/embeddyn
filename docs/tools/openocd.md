# OpenOCD (xsession fork)

!!! tip "Where to read what"
    This page says how **embeddyn uses** the tool. The tool's **own manual** (install, first steps, every screen,
    troubleshooting) comes from its repository: [start here](../services/openocd/studio-getting-started.md). For the Lab tab that shows it, see
    [the tab's page](../lab/probe.md).

**Submodule** `externals/openocd` · **Lab workspace** Debug probe (OpenOCD Studio), Emulation (sessions), debug launches · **Language** C, Tcl,
TypeScript (GUI) · **Licence** GPL-2.0-or-later

OpenOCD is the on-chip debugger and programmer behind every hardware debug session in embeddyn, and the bridge
that lets the same debugger front ends talk to Renode's emulated cores. The submodule is a unified fork
(`xsession/openocd`) with target, adapter and programmer support that upstream does not have.

## What the fork adds

| Area | Added |
|---|---|
| **TI C2000** | a C28x target backend (`src/target/c28x.c`) with a flash kernel for the F28069; device presets for TMS320F28069, F280049 and F28M35x; generic scan helpers |
| **F28M35x Concerto, both cores** | `tcl/target/ti/tms320f28m35x-dual-core.cfg` puts the Cortex-M3 (GDB port 3333) and the C28x (3334) behind the ICEPick-C router in one session, with a clean-boot sequence through the M3's SYSRESETREQ; a C28x flash driver `f28m35x_c28x` (`src/flash/nor/f28m35x_c28x.c`) driving TI's nowFlash F021 algorithms, which are not vendored (point it at a CCS install); the C28x-only `tms320f28m35x.cfg` stays the conservative choice |
| **TI-COFF images** | `load_image`/`flash write_image` read TI-COFF `.out` files (type `ticoff`, also detected), the output of TI's cl2000 |
| **TI probes** | XDS100v2 and XDS100v3 FTDI configurations (and an experimental XDS100v2 SWD wiring); XDS110 retained |
| **TI MSPM0** | MSPM0C1103 and MSPM0C1104 target configurations, XDS110/CMSIS-DAP boards, an experimental XDS100v2 path |
| **Microchip programmers** | one Tcl command surface for PICkit 2 (`pk2cmd`), PICkit 3, PICkit 4 and ICD 4 (MPLAB IPECMD), plus CMSIS-DAP interface presets for PICkit 4 and ICD 4 |
| **dsPIC30F debugging** | a native RI4 layer (`src/target/mchp_ri4_dspic30.c`) that loads Microchip's debug executive over a PICkit 4 or ICD 4 and serves GDB: ICSP programming with verify, halt, step, run, registers, data and program memory, software breakpoints |
| **AVR8** | an `avr8` target (`target/microchip/avr8.cfg`) for `avr-gdb` debug and programming of megaAVR and tinyAVR parts over EDBG probes (debugWIRE, megaAVR JTAG, UPDI) and over a serial UPDI link (programming only); interface files in `tcl/interface/microchip/avr8-*.cfg`; a virtual EDBG probe and Renode tests in `contrib/avr8/`. Tested in software only, not on a real probe |
| **STM32H5 flash** | the `stm32h5x` flash driver (in `src/flash/nor/stm32h7x.c`, with its loader `contrib/loaders/flash/stm32/stm32h5x.S`), `tcl/target/stm32h5x.cfg` and `tcl/board/st_nucleo_h5.cfg` for the H503, H52x/H53x and H56x/H57x; PRODUCT_STATE changes are refused |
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

The VS Code extensions are separate projects with their own `package.json`. OpenOCD Studio's **Open in VS Code**
builds and installs all five (below); they can also be built from their folders. The embeddyn extension built by
`build-vscode-extension.sh` is a different one.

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

- **STM32 on real hardware.** `embeddyn mechatronics stm32` picks the target file and flash driver for any STM32 part
  number, lists the ST-LINKs and identifies the chip behind each read-only, and writes the OpenOCD configuration and
  the cortex-debug launch. `devboards setup` adds a "(ST-LINK)" launch next to the Renode one for STM32 boards, so the
  same project debugs the emulated and the real board. The STM32H5 (H503, H52x/H53x, H56x/H57x) has a flash
  driver of the fork's own, `stm32h5x` (`target/stm32h5x.cfg`, `board/st_nucleo_h5.cfg`); it needs an `openocd` built
  from the fork. The STM32WB0 has no target file yet.
  See the [command reference](../reference/cli.md#stm32).

```bash
embeddyn mechatronics stm32 probes --identify          # serial numbers and chips
embeddyn mechatronics stm32 config STM32L476RG > stm32.cfg && openocd -f stm32.cfg
```

```bash
# TI C2000 over an XDS100v2
openocd -f interface/ftdi/xds100v2.cfg -f target/ti/tms320f28069.cfg

# dsPIC30F5011 over a PICkit 4 (programs, loads the debug executive, serves GDB on :3333)
openocd -f examples/microchip/dspic30f5011-pickit4-debug.cfg

# F28M35x: both cores over an XDS100v2 (M3 on :3333, C28x on :3334)
openocd -f board/ti/tms320f28m35x-dual-core-xds100v2.cfg      # or ...-xds100v3.cfg
```

## OpenOCD Studio

![OpenOCD Studio in the Debug probe workspace](../images/lab-probe.png)

`externals/openocd/gui` is a local debugging workstation for OpenOCD (Node 20 or newer; browser or Electron): a
React front end and a Node bridge to OpenOCD's Tcl server. It composes sessions from board, interface and target
files it discovers in `tcl/`, detects USB probes, streams OpenOCD's output, and has panels for run control,
breakpoints and watchpoints, memory, registers, flash banks, image load and verify, RTT and semihosting, SVD
peripheral views, RTOS awareness, PLD bitstreams and SVF/XSVF playback. Every command it sends is logged. See
`gui/README.md`.

### A guided first session

The Overview lists the three steps: pick a probe and target, start OpenOCD, connect. It marks the next one to do.

- **Session Setup.** **Launch** comes first. It says what is missing, and when OpenOCD stops it shows the last
  `Error` line. Configurations under `cpld/` and `fpga/` are offered as targets too.
- **Probes.** On Linux the probe scan reads product, maker and serial from sysfs. Probes that share a USB ID
  (for example two FT2232 boards) are told apart by adapter serial and the product name they report. The
  on-board FT2232 probes of Digilent and Sipeed boards are recognised.
- **Run control.** The buttons wait for a connection. A session without a CPU (an FPGA or CPLD) shows its JTAG
  chain instead.

![Session Setup: board, interface and target make the command below them](../images/lab/probe-session-setup.png)

### Projects page

The **Project** page imports firmware projects and writes a VS Code debug setup into `<workspace>/.vscode/`:
cortex-debug launch and attach configurations, flash tasks, OpenOCD configuration files and build tasks.

| Importer | Reads | Generates |
|---|---|---|
| MPLAB X (`.X`) | `nbproject` configurations and makefiles, device, build artefacts | configurations for the dsPIC RI4 debug layer with `pic30-elf-gdb`; an XC16 build of the debug image |
| Code Composer Studio | `.cproject`, `.ccsproject`, `.ccxml` (probe, device, transport, speed) | Cortex-M (MSPM0 and others) or C2000 configurations; a C2000 build with the TI compiler |
| STM32 | CubeMX `.ioc` (pins, IPs, clocks), CubeIDE `.project` / `.cproject` | ST-LINK target file, launch and attach configurations, flash task; build through CMake or CubeIDE's makefile |

- **embeddyn Renode sessions** (the *Renode* box, `--renode` on the command line): a `renode/<name>.resc`, a
  cortex-debug attach configuration and a `Renode: <name>` task per supported device, so the project debugs without
  a probe. The device-to-platform mapping comes from embeddyn's `embeddyn/agents/mcu_emu/profiles/`. Renode is
  `EMBEDDYN_RENODE`, else `externals/renode/output/embeddyn-renode/renode` (`renode.exe` on Windows).
- **Make pin configurator project** reads the pin setup of the imported projects (the `.ioc`, MCC pin manager code,
  SysConfig files) and writes `pin_config.zpinproj` for the [pin configurator](pin-configurator.md), each pin marked
  exact, approximate or unmatched. A part that the configurator lacks gets a board package made from its data sheet.
- **Project buttons** (debug server, flash) say why OpenOCD did not start: an OpenOCD already running (with an
  offer to replace it), its output and exit, or the image a CCS project has not built yet.

### Open in VS Code

**Open in VS Code** checks the five fork extensions (`debug-tracker-vscode`, `memview`, `rtos-views`,
`peripheral-viewer`, `cortex-debug`, publisher `xsession`). When one is missing or older than its source, it builds
and installs all five in dependency order, fetching their build dependencies when needed, then opens the folder.
Only Node.js has to be installed. `OPENOCD_STUDIO_VSCODE_AUTO_INSTALL=0` turns the install off.

### Which chip is on the probe

**Scan and identify chips** (Session Setup) asks each USB probe which chip is behind it, with one short read-only
OpenOCD run per probe: a `mem_ap` target, no reset, only ID registers (SWD DPIDR, CPUID, ROM table, and the vendor's
device-ID register for STM32, Nordic, TI MSPM0 and TM4C; IDCODEs on a JTAG chain). When one target fits, the
interface, target and serial are filled in; otherwise each probe gets **Use … + …** buttons. PIC and dsPIC probes
are not asked, as reading their ID resets the chip.

### Files and folders

Every field that takes a path (the OpenOCD executable and working folder, image and dump files, SVD files, MPLAB X /
CCS project folders, NAND, bitstream, SVF and XSVF files) has a **Browse…** button. The panel under the field lists
folders of the computer the bridge runs on (a `listDir` message over the bridge's WebSocket), so the chosen path is
one OpenOCD can open, also when the page is shown in the Lab or in another browser. A field that expects certain
files lists only those (**all files** shows the rest); relative paths start in the session's working folder.

![Browse beside the image field of the Flash page](../images/tools/openocd-studio-browse.png)

### In the Lab, and by link

The Lab's **Debug probe** workspace runs the studio in a frame
([how](../reference/lab.md#debug-probe-and-fpga-loader-workspaces)). The Lab starts the bridge
(`dist-electron/server.mjs` of `OPENOCD_GUI_HOME`, else `externals/openocd/gui`) when the Lab starts; **Start** does
it for a bridge that was stopped or not autostarted. It passes:

| Variable | Value |
|---|---|
| `EMBEDDYN_ROOT` | the embeddyn checkout, for its Renode profiles and build, also when the studio runs from a built copy |
| `PIN_CONFIGURATOR_HOME`, `PIN_CONFIGURATOR_PYTHON` | the pin configurator and the Python the Pins workspace uses, unless already set |
| `OPENOCD_BIN` | `openocd` from `OPENOCD_BIN`, the path, else the prebuilt binary in the submodule's `artifacts/<platform>/…/bin` |
| `OPENOCD_GUI_TCL_ROOT` | `OPENOCD_SCRIPTS`, else the submodule's `tcl` |
| `OPENOCD_GUI_EMBED_ORIGINS` | the Lab's own address |

For use without the Lab:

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
| F28M35x dual-core and the nowFlash flasher | `tools/debug-servers/ti/c2000/README.md` |
| porting native debug for a non-ARM core (the F28M35x as the worked example) | `docs/usage/native_debug_porting_guide.md` |
| Microchip programmers | `docs/programmers/microchip_pickit_icd.md`, `ti_xds100.md`, `avrdude.md` |
| AVR8 target | `docs/targets/microchip_avr_support.md` |
| OpenOCD Studio: importers, Renode sessions, VS Code, chip identification | `gui/README.md` |
| dsPIC30F debugging | `docs/development/dspic30_debug.md`, `pickit4_ri4_lessons.md` |
| VS Code | `docs/usage/vscode_cortex_debug_openocd_mcus.md` |
| what is supported | `docs/reference/support_matrix.md` (483 board, 172 interface, 21 FPGA and 22 CPLD configurations) |
