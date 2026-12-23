# Quick start

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openFPGALoader/docs/guide/quickstart.md. Do not edit here. -->
!!! info "This page belongs to openFPGALoader"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/guide/quickstart.md`](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/guide/quickstart.md). To change it, change it there.


Two commands between you and a programmed FPGA. Assumes openFPGALoader is
[installed](guide-install.md).

## 1. Program a board

Pick a board from the [board list](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/compatibility/boards.md) or
`openFPGALoader --list-boards`:

```bash
openFPGALoader -b my_board design.bit    # SRAM (volatile)
openFPGALoader -b my_board -f design.bit # flash (persistent)
```

`-m` (SRAM) is the default when the file fits both; `-f` writes flash.

## 2. Or pick the cable directly

No board entry? Select a cable from the
[cable list](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/compatibility/cables.md) or `--list-cables`:

```bash
openFPGALoader -c my_cable design.bit
openFPGALoader -c my_cable -f design.bit
```

Several FTDI adapters connected? `-d /dev/ttyUSB0` selects one; without it
the first is used.

## 3. Check what the tool sees

```bash
openFPGALoader -b my_board --detect -f -v
```

`--detect` prints the JTAG chain (IDCODE, family, model) and, with `-f`,
the flash chip — without changing anything.

```mermaid
flowchart LR
    A["install"] --> B["--list-boards<br/>--scan-usb"]
    B --> C["-b board design.bit"]
    C --> D{"works?"}
    D -->|yes| E["done — or -f for flash"]
    D -->|no| F["Troubleshooting"]
```

Next: the [usage tutorial](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/guide/usage.md) for flash writes, dumps, and erases;
[Troubleshooting](guide-troubleshooting.md) when something fails; or jump to
[Theory of operation](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/how-it-works/overview.md) to see what just happened
on the wire.
