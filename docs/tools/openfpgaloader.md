# openFPGALoader (xsession fork)

!!! tip "Where to read what"
    This page says how **embeddyn uses** the tool. The tool's **own manual** (install, first steps, every screen,
    troubleshooting) comes from its repository: [start here](../services/openFPGALoader/index.md). For the Lab tab that shows it, see
    [the tab's page](../lab/loader.md).

**Submodule** `externals/openFPGALoader` · **Lab workspace** FPGA loader (Control Center) · **Used by** the HDL workspace (OpenHDL Designer's hardware target), the
pin configurator's FPGA bring-up · **Language** C++, TypeScript (GUI) · **Licence** Apache-2.0

openFPGALoader programs FPGAs from Xilinx, Altera/Intel, Lattice, Gowin, Efinix, Anlogic and Cologne Chip over
JTAG, SPI or DFU, with many cables (FTDI, CMSIS-DAP, Digilent, Xilinx Platform Cable, USB-Blaster and more). It
loads a bitstream into SRAM, writes configuration flash (directly or through a *spiOverJtag* bridge loaded into
the FPGA first), reads flash back, and detects what is on a JTAG chain.

## What the fork adds

| Addition | Where |
|---|---|
| **Control Center GUI**: a browser/Electron workstation that builds operations without typing command lines, with probe inventory, per-probe chain detection, hardware catalogues from `--list-boards/cables/fpga/flash`, file pickers, live output, a job history and the exact command log | `gui/` (see `gui/README.md`) |
| Devices: Xilinx Virtex-4 XC4VFX100 (detection and volatile programming), explicit Intel Arria 10 SoC routing; Virtex-4 spiOverJtag HDL | `docs/project/device-support-log.md` |
| A full documentation site: guide, hardware notes per vendor, compatibility lists, *how it works* (JTAG transport, flash programming, spiOverJtag) and a C4 model | `docs/` (`mkdocs serve`) |
| Windows driver helpers as submodules: `externals/libwdi` (WinUSB driver installation) and `externals/xilinx-usb-driver` | `externals/` |
| udev rules for Linux | `70-openfpgaloader.rules`, `99-openfpgaloader.rules` |
| Xilinx Platform Cable USB, model DLC9LP: the cable is given the firmware pair that configures its internal CPLD (`xusb_emb.hex`, then `xusb_xlp.hex`), with a pause before bulk transfers; a helper script for Windows that finds the cable by its USB PID; notes on recovering a cable whose CPLD stays unconfigured | `src/cables/xilinxPlatformCableUSB.cpp`, `xpcu-dlc9lp.bat`, `docs/debug/xpcu/` |

## Building

```bash
git submodule update --init externals/openFPGALoader
cd externals/openFPGALoader
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
sudo cp 99-openfpgaloader.rules /etc/udev/rules.d/ && sudo udevadm control --reload   # once, for USB access
```

Dependencies: libftdi1, libusb-1.0, zlib, libudev (Linux) and a C++17 compiler. The OSS CAD Suite also ships an
openFPGALoader binary; any one on the path works for embeddyn.

```bash
openFPGALoader --scan-usb                    # which probes are plugged in
openFPGALoader -b arty --detect              # what is on the chain
openFPGALoader -b arty design.bit            # load into SRAM
openFPGALoader -b arty -f design.bit         # write to flash
openFPGALoader -c digilent_hs2 --fpga-part xc6slx9tqg144 design.bit
```

## How embeddyn uses it

```mermaid
flowchart LR
  HDL[HDL workspace<br>OpenHDL Designer] -- "Debug → Hardware: build, then" --> OFL[openFPGALoader]
  PINS[Pins workspace<br>FPGA bring-up] -- "probe detection, SRAM/flash plans" --> OFL
  OFL -- JTAG --> FPGA[(the FPGA board)]
  HDL -- "Debug → Emulator" --> EMU[bitstream decoded to a model<br>or the synthesised netlist]
```

- **OpenHDL Designer, Debug view, hardware target.** **Launch** builds the design, then loads the device (or
  writes flash) with openFPGALoader, after `--scan-usb` has listed what is plugged in. With the generated debug
  probe in the design, the pins are then read and forced from the PC over a serial port. The same design runs on
  the emulator with one switch; see [OpenHDL Designer](openhdl-designer.md).
- **Pin configurator, FPGA bring-up.** Live probe detection, SRAM configuration, flash programming and
  diagnostics, and generated programmer command plans and smoke-test bundles.

The open flow builds bitstreams for iCE40 and ECP5, and through OpenHDL Designer with nextpnr-xilinx for Artix-7
and Spartan-7. For a Spartan-6 (the FPGA of the
[FPGA + MCU on SPI](../guides/fpga-mcu-spi.md) guide) the image still comes from ISE; openFPGALoader loads it
all the same (`-c` with the cable and `--fpga-part`).

## Without hardware: emulated chips

Renode's `Parts.Jtag` models are the other end of the cable: a JTAG chain of the chips openFPGALoader knows, with the
serial flash next to them. The tool runs unchanged and speaks its network cable (Xilinx Virtual Cable) to them.

```bash
python -m embeddyn.mechatronics.jtag xc7a100tfgg484+MT25QL256ABA      # an Artix-7 with its flash; stays running
```

In another terminal:

```bash
openFPGALoader -c xvc-client --ip 127.0.0.1 --port 3721 --detect
```

```bash
openFPGALoader -c xvc-client --ip 127.0.0.1 --port 3721 --fpga-part xc7a100tfgg484 -f --verify design.bit
```

`--list` shows the names of the chips and of the 65 flash types; several names on the command line make a longer chain,
the first one nearest to TDI. The port is open on this computer only.

A chip takes a file the way the real one does: it checks the part number and the checksums, sets DONE, starts from the
flash after a reset, and says why it refused (`sysbus.jtag.jtag_0 Problem` in Renode's console). **The design inside the
file does not run here.** Running a design needs its bitstream decoded, which the
[FPGA emulator](fpga-emulator.md) does for the families it lists. For a
Spartan-6, [one command](../guides/fpga-mcu-spi.md#a-finished-spartan-6-image-on-a-board) programs a `.bit` or `.mcs` this way and runs what the chip then holds.

| Maker | Detected | Programmed in the tests |
|---|---|---|
| AMD (Xilinx) | all parts of the tool | SRAM and, through the tool's own bridge files, the flash: Spartan-3/6/7, Artix-7, Kintex-7, Virtex-7, UltraScale(+), Zynq. Not the flash of the Virtex-6: the tool sends eight of its ten instruction bits |
| Lattice | all parts of the tool | ECP5, ECP3, CrossLink-NX, Certus-NX/Pro-NX, MachXO2, XO3, XO3D; the XP2 is only detected, as in the tool |
| Gowin | all parts of the tool | GW1N/NZ/NS/NSR, GW2A, GW5A/AT/AST; the external flash of the GW5A needs `-c remote-bitbang` |
| Altera | all parts of the tool | Cyclone IV E, 10 LP and V, Stratix V, with their flash through the bridge files; MAX 10 with its inner flash; MAX II by SVF; Agilex takes a file |
| Efinix | all parts of the tool | Trion and Titanium, SRAM and, through the bridge files, the flash |
| Anlogic | all parts of the tool | EG4S20, EG4D20, EF2M45: SRAM and flash |
| Cologne Chip | GateMate A1 | SRAM and flash |
| AMD CPLDs and PROMs | XC9500XL, CoolRunner-II, XCF, XCFxxP | erase, program, verify; the CoolRunner-II needs a tool built with `ISE_PATH`, and its `--verify` fails on every chip |

Serial flash (65 types) and the parallel flash of the boards with a BPI bridge are models of their own
(`Parts.SerialNorFlash`, `Parts.Jtag.BpiFlash`), with sectors, protection bits, OTP and busy times.

**How far it goes.** Three kinds of chip are checked less strictly, because their makers do not publish the file format
or the tests had no real file: Cyclone II and IV GX, Arria 10, Agilex and the SRAM of the MAX 10 take any data; GateMate,
XC9500XL and CoolRunner-II do not notice a file for another part. Erase and program times are estimates.

**What the tool itself cannot do.** The tests run against the openFPGALoader in `externals/` and v1.2.0. With the network
cable both stop with a memory fault in most work on Altera, Efinix, XC9500XL and XCF chips, and while programming one of
several chips in a chain; the tests skip those cases and say so. Flash behind the VU7P, VU9P and VU37P is missing from
the tool's tables.

## The Program page

![The Program page of the Control Center in the Lab](../images/lab-loader.png)

Programming is three steps on one page: programmer, bitstream, operation.

- **Programmer.** **Find connected** lists the USB probes, picks the likely cable profile of each and
  asks each one which FPGA it sees with `--detect` (a read-only JTAG IDCODE scan). When one programmer answers, the
  form gets its cable or board, its serial (else bus:device), the chain index, and `--fpga-part` when the boards
  with that FPGA agree on one. The probe's card then offers only the boards that carry the detected FPGA.
- **Bitstream.** The page shows the file's size and date, flags a missing file and offers recent files.
- **Run.** The button names what it will do. While something is missing it stays off and shows the reason.
  Writes to flash or other non-volatile memory ask for confirmation. Ctrl+Enter runs it, and a line says how the
  last run ended.

The USB scan also works with older openFPGALoader builds, which do not print the `open_error` column.

## The Control Center in the Lab

The Lab's **FPGA loader** workspace runs the Control Center in a frame
([how](../reference/lab.md#debug-probe-and-fpga-loader-workspaces)). The Lab starts its backend
(`dist/electron-backend/server.mjs` of `OPENFPGALOADER_GUI_HOME`, else `externals/openFPGALoader/gui`) when the
Lab starts; **Start** does it for a backend that was stopped or not autostarted. The tool itself is
`OPENFPGALOADER_EXECUTABLE`, else the GUI's `runtime` folder (`npm run sync:runtime`), a build in the submodule, the
OSS CAD Suite (`OSS_CAD_SUITE_ROOT`) or the path. What the Control Center gained for the Lab:

- `OFL_EMBED_ORIGINS` (space separated loopback origins) names who may frame the page; without it the page
  refuses frames as before.
- A link can carry the form: `?part=xc7a35tcsg324`, `?board=arty`, `?cable=digilent_hs2`,
  `?mode=write-sram|write-flash|dump-flash|auto`, `?tab=hardware`.
- `?file=/abs/design.bit` chooses the bitstream. The board and part of the previous job are cleared and the mode is set
  to *Load into SRAM*, so a link never inherits *Read flash to file*, which would overwrite the file. Nothing is
  programmed until you press the button. The [HDL workspace](openhdl-designer.md) uses it after a build.
- **Browse** beside a path field opens the operating system's file dialog on the computer the backend runs on
  (`POST /api/browse`: PowerShell on Windows, `osascript` on macOS, `zenity` or else `kdialog` on Linux), starting
  at the path in the field. In **Read flash to file** mode the bitstream field is the output, and Browse opens a
  **Save** dialog where a new name can be typed.
- The form survives a reload (it is kept in the browser; **Clear form** clears it). Board and cable fields suggest
  the names from `--list-boards` and `--list-cables` and say when a name is not one of them. The Catalogs tab has a
  line filter.

The other pages hold what is needed less often: how the cable is reached, the options of the flash, a look at the hardware without loading anything, and the lists of what the program knows.

![Diagnostics: look at the hardware without loading a design](../images/lab/loader-diagnostics.png)

![Catalogs: the boards, cables, FPGAs and flash chips this build knows](../images/lab/loader-catalogs.png)

## Its own documentation

`externals/openFPGALoader/docs/`: quick start, install, usage, CLI reference, the GUI and troubleshooting under
`guide/`; per-vendor notes under `hardware/`; FPGA, board and cable compatibility lists under `compatibility/`; the
internals under `how-it-works/`; and investigations of specific cables and boards under `debug/`, with the Xilinx
Platform Cable USB (driver set-up on Windows, DLC9LP CPLD recovery) under `debug/xpcu/`.
