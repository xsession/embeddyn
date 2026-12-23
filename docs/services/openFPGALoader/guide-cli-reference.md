# CLI reference

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openFPGALoader/docs/guide/cli-reference.md. Do not edit here. -->
!!! info "This page belongs to openFPGALoader"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/guide/cli-reference.md`](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/guide/cli-reference.md). To change it, change it there.


`openFPGALoader [options] BIT_FILE` — options marked *(default)* change
built-in behavior. Workflow examples: [usage tutorial](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/guide/usage.md); internals:
[Theory of operation](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/how-it-works/overview.md).

## Core operations

| Option | Description |
|---|---|
| `BIT_FILE`, `--bitstream` | image to program, or dump output name |
| `--secondary-bitstream` | second image for two-flash boards (Xilinx UltraScale) |
| `-m, --write-sram` *(default)* | write volatile SRAM |
| `-f, --write-flash` | write non-volatile flash |
| `-r, --reset` | reset FPGA after the operation |
| `-o, --offset` *(0)* | start address in non-volatile memory |
| `--file-size` | dump length; omitted/0 = offset → end of flash (known chips) |
| `--file-type` | override extension detection (required for STDIN) |
| `--verify` | verify the write |
| `--user-flash` | Gowin user-flash image |
| `--mcufw` | Xilinx SoC MCU firmware |
| `--conmcu` | reach the MCU TAP instead of the FPGA fabric |

## Target selection

| Option | Description |
|---|---|
| `-b, --board` | board name — implies cable, FPGA part, pins, mode (`--list-boards`) |
| `-c, --cable` | cable keyword (`--list-cables`) |
| `--fpga-part` | device+package, e.g. `xc7a35tcsg324` |
| `--index-chain` | zero-based target index in the JTAG chain |
| `--misc-device` | extra chain device `<idcode,irlen,name>` |
| `--external-flash` | use the external flash on dual-storage devices |
| `--external-flash-type` | force flash model by JEDEC ID (`0x202013`) or name (`M25P40`) |
| `--target-flash` | `primary` *(default)* / `secondary` / `both` |
| `-B, --bridge` | force a specific bridge bitstream; disables auto-detection |

## Flash operations

| Option | Description |
|---|---|
| `--dump-flash` | dump flash to file |
| `--bulk-erase` | erase whole flash / internal NVCM (`ALL` mask on Lattice) |
| `--flash-sector` | Lattice `CFG,UFM,FEATURE,SRAM,ALL`; MAX10 `CFM0..2,UFM0..1`; Xilinx XCF |
| `--enable-quad` / `--disable-quad` | quad-I/O mode for capable flashes |
| `--protect-flash` / `--unprotect-flash` | block protection |
| `--detect-external-flash` | identify the external SPI flash |
| `--list-flash` | list supported SPI flash chips |

## Execution modes

| Option | Description |
|---|---|
| `--dfu` | USB DFU mode; `--altsetting` picks the interface |
| `--xvc` | run as an XVC server on `--port` (default 3721), driving the selected cable; the XVC client is the cable `-c xvc-client` with `--ip`/`--port` |
| `--spi` | direct SPI mode (FTDI serial) |
| `--pins` | JTAG `TDI:TDO:TCK:TMS` or SPI `MOSI:MISO:SCK:CS[:HOLDN:WPN]` |
| `--ip` | XVC / remote-bitbang host |
| `--port` | TCP port (default 3721) |

## Probe selection

| Option | Description |
|---|---|
| `--vid` / `--pid` | USB vendor/product ID |
| `--cable-index` | probe index (FTDI, CMSIS-DAP) |
| `--busdev-num` | `bus_num:device_addr` |
| `--usb-serial-num` | USB iSerial (FTDI serial or ESP32 substring) |
| `--ftdi-serial` | FTDI chip serial *(deprecated)* |
| `--ftdi-channel` | FTDI channel 0–3 (A–D) |
| `-d, --device` | device node, e.g. `/dev/ttyUSB0` |
| `--scan-usb` | list connected probes |

## JTAG tuning

| Option | Description |
|---|---|
| `--freq` | requested JTAG clock (Hz); log prints the real frequency |
| `--invert-read-edge` | sample TDO on the falling edge |
| `--status-pin` | FTDI GPIO status pin (active low) |

## Cable firmware (Xilinx Platform Cable USB)

| Option | Description |
|---|---|
| `--probe-firmware` | `usbBlasterII` / `xilinxPlatformCableUsb` |
| `--skip-probe-firmware-upload` | reuse an initialized `03fd:0008` FX2 |
| `--xpcu-direct-xp2-firmware` | cold `03fd:0013` → upload `xusb_xp2.hex` directly |

## Diagnostics

| Option | Description |
|---|---|
| `--detect` | detect FPGA; add `-f` for the flash too |
| `--list-boards` / `--list-cables` / `--list-fpga` | compiled-in catalogs |
| `-v` / `--verbose-level` | verbose / `-1` quiet … `2` debug |
| `--quiet` | no progress bar |
| `--force-terminal-mode` | progress output without a TTY |
| `-D, --read-dna` / `-X, --read-xadc` / `--read-register` | Xilinx readback |
| `-V` / `-h` | version / help |

## Environment variables

| Variable | Effect |
|---|---|
| `OPENFPGALOADER_DATA_DIR` | data root (`share/openFPGALoader`: bridges, firmware, drivers). Auto-search order: `<exe>/share/openFPGALoader` → `<exe>/../share/openFPGALoader` → cwd variants → compiled-in prefix |
| `OPENFPGALOADER_SOJ_DIR` | bridge-bitstream directory only |
| `OPENFPGALOADER_XUSB_FIRMWARE` | explicit XPCU boot HEX |
| `OPENFPGALOADER_XUSB_XLP_FIRMWARE` / `_XP2_FIRMWARE` | explicit XPCU second-stage HEX |
| `OPENFPGALOADER_XPCU_CONTROL_BITBANG=1` | force XPCU control-transfer JTAG |
| `OPENFPGALOADER_XPCU_ACCELERATED=1` | force XPCU accelerated bulk engine (default off on Windows) |
| `OPENFPGALOADER_XPCU_SKIP_FIRMWARE_UPGRADE=1` | skip FX2 second-stage reloads |
| `OPENFPGALOADER_XPCU_SKIP_XLP_RECOVERY=1` | skip automatic `xusb_xlp.hex` reload when cable CPLD reports version `0000` |

## Defaults worth knowing

- No `-f` → **SRAM** load.
- File type comes from the **extension**; `--file-type` overrides.
- `--dump-flash` without `--file-size` dumps to **end of chip** when the
  model is known.
