# OpenOCD Studio: pages and files

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openocd/docs/studio/pages.md. Do not edit here. -->
!!! info "This page belongs to OpenOCD and debug extensions"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/studio/pages.md`](https://github.com/xsession/openocd/blob/891a20184a8e47a1ad540613346fb3e5d000d94d/docs/studio/pages.md). To change it, change it there.


This page is the map of OpenOCD Studio: what each page is for, which files it reads and writes, and how to
start and link to it. For a first session read [From probe to debug](studio-getting-started.md) first. The
developer notes are in `gui/README.md`.

## How it is built

```text
Page in a browser or desktop window
        |  WebSocket (JSON messages)
        v
Studio server ("bridge", Node.js)  --- starts and stops ---> openocd
        |                                                       ^
        +---------------- TCP, Tcl service, port 6666 ----------+
```

The page never talks to OpenOCD directly. The bridge starts OpenOCD, reads its output and sends your
commands to OpenOCD's Tcl port. The bridge listens on `127.0.0.1` only, because it can start programs and
read files on your computer.

## The top bar

| Item | Meaning |
|---|---|
| **Bridge** dot | lit when the page reaches the Studio server |
| **Tcl host:port** dot | lit when the server is connected to a running OpenOCD |
| version | the OpenOCD version, read from its start-up text |
| **Connect** / **Disconnect** | connect to or leave OpenOCD's Tcl service |
| **Stop** | end the OpenOCD that the Studio started |

Most buttons on the other pages are grey until the Tcl dot is lit.

## The pages

![The Overview page before a probe is connected](assets/docs-studio-images-overview.png)

++alt+1++ to ++alt+9++ open the first nine pages.

| Page | What it is for |
|---|---|
| **Overview** | The three start-up steps (choose, launch, connect) with the next one marked; quick buttons *Reset and halt*, *Halt*, *Resume*, *Step*, *Reset and run*, *Poll*; the latest activity. A session without a CPU (an FPGA or CPLD) shows its JTAG chain instead. |
| **Session Setup** | Choose the OpenOCD program and working folder, then a board file, an interface + target pair, or your own scripts. Shows the exact command, launches and restarts OpenOCD, scans USB probes, identifies the chip behind each probe, and keeps the recent sessions. |
| **Projects** | Import an MPLAB X, Code Composer Studio or STM32 project and write a VS Code debug setup for it. See [Projects](#projects). |
| **Console** | Type any OpenOCD command, with history. The *Command library* on the right holds ready templates, grouped and searchable. |
| **Targets** | List the targets of the session, make one current, examine, halt, resume, assert reset; install a small Tcl callback for a target event; switch polling on and off; scan the JTAG chain. |
| **Memory** | Read memory as bytes, halfwords or words and write single values; load an image into RAM, verify it, dump a memory range to a file. |
| **Registers** | Load the CPU registers into a table, filter them, edit one. |
| **Crash** | For a Cortex-M that stopped in a fault handler: halts the core, reads the fault registers and the saved registers, and says in words what happened. It only reads. Cortex-M0, M0+ and M23 have no fault status registers; there it tells only where the core stopped. |
| **Flash** | List and probe flash banks; write an image with erase, unlock and verify options; erase sectors or an address range; check and set protection. |
| **Debug** | Run control (*Reset init*, *Reset halt*, *Reset run*, *Halt*, *Resume*, *Step*, *Poll*, *Disassemble PC*), breakpoints, watchpoints, adapter speed, reset configuration, and the GDB, Tcl and Telnet port queries. |
| **RTT & Trace** | Set up SEGGER RTT, list channels, stream a channel to a TCP port; switch semihosting on and off; run a trace (TPIU/ITM) command. |
| **Peripherals** | Load a CMSIS-SVD file and browse peripherals, registers and bit fields, with live reads from the chip. |
| **Advanced** | NAND flash, RTOS awareness for GDB, PLD bitstream loading, SVF and XSVF playback. |
| **Logs** | Everything that happened: OpenOCD output, every command sent (`PROCESS TX`, `TCL TX`) and its answer, bridge events, errors. Filter by kind or text, and **Export**. |
| **Settings** | The bridge address, the command timeout, the Tcl host and port (default `127.0.0.1:6666`), light or dark theme. |

!!! note "A button does nothing?"
    Not every chip and probe supports every command. The Studio sends the command and shows OpenOCD's own
    answer in the output panel of the page. The same text is in **Logs**.

![Session Setup: board, interface and target, and the command they make](assets/docs-studio-images-session-setup.png)

![The Flash page](assets/docs-studio-images-flash.png)

![The Debug page](assets/docs-studio-images-debug.png)

![The Peripherals page](assets/docs-studio-images-peripherals.png)

## Choosing files and folders

Every field that takes a path has a **Browse…** button. The panel lists the folders of the computer the
bridge runs on, so the path is one that OpenOCD can open.

- **↑** goes up, **⌂** goes to the home folder, **Drive** (Windows) changes the drive.
- A field that expects certain files lists only those; **all files** shows the rest.
- A relative path starts in the session's working folder. `.` is the repository root.

## Projects

The **Projects** page reads an existing firmware project and writes a debug setup into
`<workspace>/.vscode/`.

| You have | It reads | It writes |
|---|---|---|
| MPLAB X project (`.X`) | `nbproject` configurations, makefiles, the device, build outputs | launch and attach configurations for the dsPIC debug layer with `pic30-elf-gdb`, flash tasks, a build task |
| Code Composer Studio project | `.cproject`, `.ccsproject`, `.ccxml` (probe, device, transport, speed) | Cortex-M or C2000 configurations, a build task for C2000 |
| STM32 project | CubeMX `.ioc`, CubeIDE `.project` / `.cproject` | an ST-LINK target file, launch and attach configurations, a flash task, a build task |

Files written:

| File | Content |
|---|---|
| `.vscode/launch.json` | cortex-debug launch and attach configurations, one set per project |
| `.vscode/tasks.json` | flash tasks (OpenOCD `program` with verify) and build tasks |
| `.vscode/openocd/<name>-*.cfg` | the OpenOCD configuration for that project |
| `.vscode/renode/<name>.resc` | only with the **Renode** box: an emulated session that needs no probe |
| `pin_config.zpinproj` | only with **Make pin configurator project**: the pin setup of the project |

**Open in VS Code** checks the five debug extensions of this fork (cortex-debug, memory view, RTOS views,
peripheral viewer, debug tracker), builds and installs the missing ones, then opens the folder. Only
Node.js must be installed. More on VS Code: [VS Code and Cortex-Debug](usage-vscode-cortex-debug-openocd-mcus.md).

The MPLAB X and CCS importers also run without the page, from the `gui/` folder:

```bash
npm run mplabx -- import <folder>
npm run mplabx -- generate <folder> [--tool pk4|icd4] [--project <name>]... [--dry-run] [--renode]
npm run ccs -- import <folder>
npm run ccs -- generate <folder> [--project <name>]... [--ccxml <file>] [--build-config <name>] [--dry-run] [--renode]
npm run build-project -- <mplabx|ccs|stm32> <project folder> [--config <name>]
```

## SVD files for the Peripherals page

This repository ships register descriptions in the `svd/` folder:

| Folder | Chips |
|---|---|
| `svd/microchip/` | dsPIC30F5011, dsPIC33FJ128MC802, dsPIC33FJ128MC804, dsPIC33EP128GM604 |
| `svd/ti/` | TMS320F28069, TMS320F280049, TMS320F28M35x (C28x and M3 cores) |

For other chips take the SVD file from the vendor's device pack. `svd/README.md` explains how the shipped
files were made and how to check or import more with `tools/svd/openocd_svd.py`.

## Ways to start

All commands run in the `gui/` folder. Node.js 20 or newer is required.

| Command | Result | Address |
|---|---|---|
| `./starter.sh` or `starter.bat` | desktop window; installs and builds when needed | (own window) |
| `./starter.sh --browser` | server plus page in your browser | `http://127.0.0.1:4500/` |
| `npm install` then `npm run dev` | development mode with live reload | page `http://127.0.0.1:5173`, bridge `127.0.0.1:4500` |
| `npm run build` then `node dist-electron/server.mjs` | the built page and the bridge on one port | `http://127.0.0.1:4500/` |
| `npm run electron` | build, then the desktop window | (own window, a free port) |
| `npm run dist:win` | a portable Windows program in `release/` | |
| `npm test` | the Studio's own tests | |

## Environment variables

| Variable | Meaning | Default |
|---|---|---|
| `OPENOCD_GUI_PORT` | port of the bridge and the built page | `4500` |
| `OPENOCD_BIN` | the `openocd` program to start | a binary under `artifacts/`, then the path |
| `OPENOCD_GUI_TCL_ROOT` | folder with the `interface/`, `target/`, `board/` scripts | the repository's `tcl/` |
| `OPENOCD_GUI_REPO_ROOT` | the OpenOCD checkout, when the Studio runs from a copy | the folder above `gui/` |
| `OPENOCD_GUI_PUBLIC` | folder with the built page | `gui/dist` |
| `OPENOCD_GUI_EMBED_ORIGINS` | origins that may show the page in a frame, space separated | none |
| `OPENOCD_GUI_STATE` | file for small settings kept between runs | `openocd-studio/state.json` in the user's configuration folder |
| `STM32_SVD_DIR` | folder with ST's SVD files, for the STM32 launch files | not set |

The variables for VS Code and the pin configurator are listed in `gui/README.md`.

## Links and the HTTP interface

A link can open the Studio with the session already chosen:

| Parameter | Example | Effect |
|---|---|---|
| `board` | `?board=st_nucleo_l4.cfg` | board file; opens Session Setup |
| `interface` | `?interface=stlink.cfg` | probe file |
| `target` | `?target=stm32l4x.cfg` | chip file |
| `page` | `?page=flash` | opens that page (`overview`, `setup`, `project`, `console`, `targets`, `memory`, `registers`, `crash`, `flash`, `debug`, `rtt-trace`, `peripherals`, `advanced`, `logs`, `settings`) |
| `ws` | `?ws=ws://127.0.0.1:4500` | use another bridge address |
| `embed` | `?embed=1` | hide the name block, for use inside a frame |

The server answers plain `GET` requests only:

| Path | Answer |
|---|---|
| `/` | the built page |
| `/api/health` | JSON: `ok`, `name`, `tclRoot`, `process` (OpenOCD running), `connected` (Tcl connected) |

Everything else goes over the WebSocket on the same port. The message types are defined in
`gui/shared/protocol.ts`; that file is the source of truth.

!!! warning "Keep it local"
    The server accepts WebSocket connections only from pages on `127.0.0.1`, `localhost` or `[::1]`.
    Do not put it behind a proxy that opens it to a network.

## Ports at a glance

| Port | Who | Change it with |
|---:|---|---|
| 4500 | Studio server and built page | `OPENOCD_GUI_PORT` |
| 5173 | development page (`npm run dev`) | |
| 6666 | OpenOCD Tcl service (the Studio uses this one) | `tcl port` in OpenOCD, then **Settings** |
| 3333 | OpenOCD GDB server | `gdb port` |
| 4444 | OpenOCD Telnet console | `telnet port` |

## Inside embeddyn

The embeddyn Lab shows the Studio in its **Debug probe** workspace. It starts the same server
(`dist-electron/server.mjs`) and passes `OPENOCD_BIN`, `OPENOCD_GUI_TCL_ROOT` and
`OPENOCD_GUI_EMBED_ORIGINS`.
