# Troubleshooting

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openFPGALoader/docs/guide/troubleshooting.md. Do not edit here. -->
!!! info "This page belongs to openFPGALoader"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/guide/troubleshooting.md`](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/guide/troubleshooting.md). To change it, change it there.


Work top-down: identify the stage that fails, then the entry below.

```mermaid
flowchart TD
    A["command fails"] --> B{"cable found?"}
    B -->|no| C["permissions / udev / driver"]
    B -->|yes| D{"chain scan OK?"}
    D -->|no IDCODE| E["wiring · freq · read edge"]
    D -->|yes| F{"device recognized?"}
    F -->|no| G["part catalog / --index-chain / --misc-device"]
    F -->|yes| H{"flash stage?"}
    H -->|RDID/erase/write| I["bridge data dir · flash model · protection"]
```

## Command not found

The name is `openFPGALoader` — FPGA and the L of Loader capitalized. Check
`which openFPGALoader` / `where openFPGALoader`.

## `fails to open device` / permission denied (Linux)

Almost always udev. Check groups and node rights:

```bash
id "$USER"; ls -l /dev/ttyUSB* /dev/ttyACM*
```

Install `70-`/`99-openfpgaloader.rules` per [Install](guide-install.md#cable-permissions-linux-udev),
reload udev, replug the cable, log out/in. FTDI-specific variant:
`usb_open() failed -4` → fix `/etc/udev/rules.d/99-ftdi.rules` permissions.

## `JTAG init failed` / no IDCODE

- Connect the cable **directly** to a USB port — no hubs.
- Lower the clock: `--freq 100000`.
- Try `--invert-read-edge` for unstable TDO sampling.
- Check wiring, ground reference, and voltage levels.

## Wrong or missing device in the chain

Run `--detect -v` and read the numbered list. Select the target with
`--index-chain N`; absorb passive devices with
`--misc-device <idcode,irlen,name>`. Details:
[JTAG transport](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/how-it-works/jtag-transport.md).

## `Unsupported device`

The IDCODE is not in the compiled-in part catalog — or the matching vendor
support was disabled at build time (`ENABLE_*_SUPPORT=OFF`). Check
`--list-fpga` for what this binary actually supports.

## File rejected / wrong size

Parser-level: wrong extension (override with `--file-type`), compressed
input needing decompression, or a `.bin` that is CPU firmware rather than
a bitstream (see the
[Xilinx notes](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/hardware/xilinx.md) on `-m`/`-f` ambiguity).

## `Read ID failed`, erase/write hangs

The flash was never exposed or never identified:

- **Xilinx/Efinix/Altera**: the SPI-over-JTAG bridge failed — check
  `share/openFPGALoader` resolves (`OPENFPGALOADER_DATA_DIR`,
  `OPENFPGALOADER_SOJ_DIR`), see
  [SOJ bridges](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/how-it-works/spi-over-jtag.md) failure signatures.
- **Unknown JEDEC ID**: the chip is not in the flash database — the tool
  prints a paste-ready `spiFlashdb.hpp` skeleton; see
  [adding an SPI flash chip](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/development/adding-support/spi-flash-chips.md).
- **Stuck mid-write on a known chip**: see the
  [M25P40 field note](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/debug/spartan6-hs3-m25p40-write-stall.md).

## `bridge not found` / missing `spiOverJtag_*.bit.gz`

The data directory is not where the binary looks. Verify with
`--version -v` paths or set `OPENFPGALOADER_DATA_DIR` /
`OPENFPGALOADER_SOJ_DIR` explicitly.

## Vendor-specific

- **Gowin not detected after flashing** — `JTAGSEL_N` (GW1N-4K pin 08) used
  as GPIO kills JTAG; pull it low at power-up
  ([UG292](https://www.gowinsemi.com.cn/data/doc/EN/UG292%20GW1N-4%20Series%20FPGA%20SUG.pdf)).
- **Tang Primer 20K slow/stuck** — need ≥ v0.9.0
  ([#250](https://github.com/xsession/openFPGALoader/issues/250)).
- **Tang Nano 20K won't flash on Linux** — debugger firmware too old;
  update it per the
  [Sipeed guide](https://wiki.sipeed.com/hardware/en/tang/common-doc/update_debugger.html)
  ([#251](https://github.com/xsession/openFPGALoader/issues/511)).
- **Tang Nano 9K won't flash** — device issue: erase embedded flash + SRAM
  with the official Gowin programmer first
  ([#251](https://github.com/xsession/openFPGALoader/issues/251)).
- **MachXO3LF `UFM section out of bounds`** — trailing all-zero Diamond
  `TAG DATA` block; fixed in current releases — regenerate the `.jed` and
  confirm the density/package matches `--detect`.
- **SPI flash RDID `0x77b80a`** — Macronix MX77L25650F-class; mapped to the
  32 MiB definition, auto-sized dumps work. Verify package marking — the
  ID can indicate a transport quirk.
- **OpenBSD `uftdi` grabs the device** — kernel module conflict; see below.

## Unable to flash on OpenBSD: `DirtyJtag: fails to open device`

The `uftdi(4)` kernel module attaches to FTDI probes, but openFPGALoader
needs them as `ugen(4)`. OpenBSD security prevents runtime detach — either
patch `uftdi` out of the kernel or disable it at boot:

```bash
# at the boot> prompt, boot a kernel with uftdi disabled:
boot> boot /bsd.nouftdi

# create that kernel once via ukc> at the boot menu:
ukc> disable uftdi*
ukc> disable uftdi0
ukc> disable uftdi1
ukc> quit        # saves /bsd.nouftdi
```

Or comment out the device entries in `sys/dev/usb/uftdi.c` and rebuild per
the [OpenBSD custom kernel FAQ](https://www.openbsd.org/faq/faq5.html#Custom).

## MachXO3 bricked after `--bulk-erase`

`ALL` erased the feature row. Recovery procedure:
[MachXO3 recovery after bulk erase](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/debug/machxo3-recovery-after-bulk-erase.md).

## Xilinx Platform Cable USB on Windows

Driver/firmware problems have their own field notes:
[setup](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/debug/xpcu/windows-setup.md),
[driver deployment](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/debug/xpcu/cable-driver-deployment.md),
[driver troubleshooting](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/debug/xpcu/cable-driver-troubleshooting.md),
[technical reproduction](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/debug/xpcu/technical-reproduction.md).

## Still stuck?

- `-v -v` (debug level) and share the log.
- The [field notes](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/debug/soj-review.md) index collects every
  hardware-specific postmortem.
- [#openFPGALoader on libera.chat](https://web.libera.chat/#openFPGALoader).
