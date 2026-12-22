# Pin configurator

**Submodule** `externals/pin_configurator` · **Lab workspace** Pins · **Language** Python (Flask), TypeScript (web
UI, VS Code backend) · **Licence** Apache-2.0

The Zephyr Pin Configurator assigns MCU pins with conflict detection and generates what a firmware project needs
from that assignment. It is maintained as its own project (`xsession/pin_configurator`) and has no dependency on
embeddyn; embeddyn runs it inside the Lab and uses its board packages.

## What it does

| Area | What you get |
|---|---|
| **Pins** | interactive pin assignment on the package, conflict detection, pin functions per peripheral |
| **Zephyr** | devicetree overlay and `prj.conf`; import of an existing overlay or Zephyr project; driver scaffolding |
| **Other targets** | Arduino, PlatformIO, bare-metal and TI SysConfig (MSPM0) exports; MPLAB-style bare-metal code (MCC-like `mcc_generated_files/`, an MPLAB X project and a make file) for dsPIC30F, dsPIC33F/E/C and PIC24 (XC16) and for PIC12F, PIC16F and PIC18F (XC8); bare-metal code with a CMake project and an avrdude target for Microchip AVR (avr-gcc) |
| **Clocks and peripherals** | clock tree, peripheral settings, Kconfig modules |
| **Board packages** | generated from MCU datasheets (PDF parsing) or vendor data; 28 packages ship in `boards/` (STM32F411/F427/F429/L476 in many packages, MSPM0C1104 and G3507, nRF52840, RP2040); the Microchip PIC parts and 162 AVR parts (ATmega, AT90CAN, ATtiny) come from the MPLAB X device packs, served by the Python backend |
| **CANopen** | object dictionary, PDO mapping with payload budgets, EDS/DCF import and export, CANopenNode/Zephyr starter bundles |
| **FPGA bring-up** | programmer detection, configuration image inspection, [openFPGALoader](openfpgaloader.md) command plans, a smoke-test HDL bundle with constraints for the major vendors; SRAM first, flash only by explicit action |
| **Test benches** | Renode and Robot Framework integration (`testbench/`) |

It runs as a web application, an Electron desktop app or a VS Code extension.

It opens on the pins. The bar on the left has all workspaces (**Collapse** leaves only the symbols), and each one has
an address of its own (`#clock`, `#board-editor`). In the Lab it uses the Lab's theme; elsewhere the button at the top
right switches between dark and light.

State machines and display screens are no longer edited here: they are designed in the Lab's
[States](../reference/lab.md#states-workspace) and [UI](ui-designer.md) workspaces. A project file with an old
`chsm_workspace` or `lvgl_layout` keeps it when saved.

## Running it

```bash
cd externals/pin_configurator
python -m venv .venv && . .venv/bin/activate
pip install -e .
python run.py --port 5100            # or: pin-configurator
```

It listens on `127.0.0.1` (`PIN_CONFIGURATOR_HOST`, `PIN_CONFIGURATOR_PORT`). Bound to another interface it
refuses to start without `PIN_CONFIGURATOR_API_TOKEN`. Prebuilt desktop packages, a headless server image and a
VSIX are attached to its releases.

Within embeddyn you normally do not install it on its own: the `pins` extra (`pip install -e '.[pins]'`: Flask,
Werkzeug, pdfplumber, requests, PyYAML) is part of the studio, full and dev bootstrap profiles, and
`./run.sh --check` fetches the submodule.

## How embeddyn uses it

```mermaid
flowchart LR
  P[Lab project<br>dev boards] -- "part numbers" --> M[Pins workspace<br>package match]
  M --> PC[pin configurator<br>child process, framed]
  PC -- "overlay, prj.conf, SysConfig, pin table" --> FW[firmware project]
  FW -- "setup builder" --> S[Renode scripts, VS Code tasks,<br>cortex-debug launch, lab.yaml]
  S --> EMU[emulation and debug]
```

- The Lab's **Pins** workspace shows it in a frame (`embeddyn/mechatronics/gui/pins.py`). The Lab starts it on a
  free port when the Lab starts and waits for `/api/boards`; **Start** does it for a configurator that was stopped
  or not autostarted. It stops with the Lab.
- **Board packages from OpenOCD Studio.** OpenOCD Studio makes board packages from data sheets (and re-exports
  the configurator's own). Once it has made one, the Lab passes that folder as `PIN_CONFIGURATOR_BOARDS_DIR`, so a
  pin project the Studio wrote (`pin_config.zpinproj`) opens here with its board. The folder is
  `OPENOCD_GUI_PIN_BOARDS`, else `pin-boards` beside the Studio's state file (`OPENOCD_GUI_STATE`, else
  `openocd-studio/state.json` in the user's configuration folder).
- The side panel lists the board packages that fit the dev boards of the open project, best first (the package
  letter of an STM32 part number picks the pin count: STM32L476**R**G → `stm32l476_lqfp64`).
- It compares the schematic's pins with a saved pin plan and carries changes both ways: [the schematic's pins and the
  pin plan](../reference/lab.md#the-schematics-pins-and-the-pin-plan).
- The page takes `?project=/abs/plan.zpinproj`, `?board=stm32l476_lqfp64` and `?pin=21` (the package pin number). Framed, it accepts
  `embeddyn:open-plan` from its parent window only, and reports `pinconfig:ready`, `pinconfig:opened` and
  `pinconfig:saved` (`web/host-link.js`).
- Its path fields have **Browse** buttons: the folder that **Save to folder** writes bare-metal output into, and the
  openFPGALoader executable of FPGA Bring-up. They open the operating system's dialog on the computer the
  configurator runs on (`POST /api/path-dialog`).
- **Firmware project: emulation setup** then turns the firmware folder into an emulated one: Renode scripts,
  VS Code tasks, the cortex-debug launch and `lab.yaml`.

[Tutorial 13: from pinout to debugger (MSPM0C1104)](../tutorials/mspm0c1104-pinout-debug.md) goes through the
whole path, including generating a new board package from TI's pin data. The Lab settings and API are in the
[Lab reference](../reference/lab.md#pins-workspace).

| Variable | Default |
|---|---|
| `PIN_CONFIGURATOR_HOME` | `externals/pin_configurator` of this checkout |
| `PIN_CONFIGURATOR_PYTHON` | the Lab's own Python (then it needs the `pins` extra) |
| `PIN_CONFIGURATOR_BOARDS_DIR` | the configurator's `boards/`; set by the Lab to OpenOCD Studio's boards once it has made some |
| `OPENOCD_GUI_PIN_BOARDS`, `OPENOCD_GUI_STATE` | where OpenOCD Studio keeps its boards and its state file |

## Adding a board package

A board package is a Python module in `boards/` (pins with their sides and functions, SoC, package, memory sizes,
clock, peripheral base addresses), registered in `boards/__init__.py`. For MSPM0 parts
`scripts/maintenance/generate_mspm0_board_pins.py` makes the pin table from the MSPM0 SDK and SysConfig; for others
the datasheet importer gives a starting point. Copy a package of a similar part and adjust.

## Its own documentation

`externals/pin_configurator/docs/INDEX.md` lists its documents: architecture, the CANopen editor, the frontend
design and packaging, and release procedure (`docs/RELEASING.md`).
