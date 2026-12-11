# openFPGALoader (xsession fork)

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

The open flow builds bitstreams for iCE40 and ECP5. For a Spartan-6 (the FPGA of the
[FPGA + MCU on SPI](../guides/fpga-mcu-spi.md) guide) the image still comes from ISE; openFPGALoader loads it
all the same (`-c` with the cable and `--fpga-part`).

## The Program page

Programming is three steps on one page: programmer, bitstream, operation.

- **Programmer.** The probes that are plugged in are listed on the page. Their maker's boards are one click
  away, and the likely cable profile is chosen for you.
- **Bitstream.** The page shows the file's size and date, flags a missing file and offers recent files.
- **Run.** The button names what it will do. While something is missing it stays off and shows the reason.
  Writes to flash or other non-volatile memory ask for confirmation. Ctrl+Enter runs it, and a line says how the
  last run ended.

The USB scan also works with older openFPGALoader builds, which do not print the `open_error` column.

## The Control Center in the Lab

The Lab's **FPGA loader** workspace runs the Control Center in a frame
([how](../reference/lab.md#debug-probe-and-fpga-loader-workspaces)). What it gained for that:

- `OFL_EMBED_ORIGINS` (space separated loopback origins) names who may frame the page; without it the page
  refuses frames as before.
- A link can carry the form: `?part=xc7a35tcsg324`, `?board=arty`, `?cable=digilent_hs2`,
  `?mode=write-sram|write-flash|dump-flash|auto`, `?tab=hardware`.
- The form survives a reload (it is kept in the browser; **Reset form** clears it). Board and cable fields suggest
  the names from `--list-boards` and `--list-cables` and say when a name is not one of them. The Catalogs tab has a
  line filter.

## Its own documentation

`externals/openFPGALoader/docs/`: quick start, install, CLI reference, troubleshooting; per-vendor notes under
`hardware/`; FPGA, board and cable compatibility lists under `compatibility/`; and the internals under
`how-it-works/`.
