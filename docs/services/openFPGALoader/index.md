# openFPGALoader

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openFPGALoader/docs/index.md. Do not edit here. -->
!!! info "This page belongs to openFPGALoader"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/index.md`](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/index.md). To change it, change it there.


openFPGALoader is a cross-platform command-line utility that programs FPGAs
(and some CPLDs) over JTAG, direct SPI, USB DFU, or a virtual JTAG link. It
supports Xilinx/AMD, Intel/Altera, Lattice, Gowin, Efinix, Anlogic, and
Cologne Chip hardware on Linux, Windows, macOS, and OpenBSD.

```bash
openFPGALoader -b arty design.bit          # load volatile SRAM
openFPGALoader -b arty -f design.bit       # write persistent flash
openFPGALoader -c digilent_hs3 design.bit  # pick the cable directly
```

A desktop **Control Center** GUI is also shipped in the
[releases](https://github.com/xsession/openFPGALoader/releases) for Windows
and Linux — see the [GUI app](guide-gui.md) tutorial page.

## Two ways through these docs

| You want to… | Start here |
|---|---|
| **Program a board** — install, pick a cable, flash a bitstream, fix mistakes | [Tutorial](guide-install.md): Install → Quick start → Usage |
| **Understand the machine** — JTAG chains, flash lifecycle, SPI-over-JTAG bridges | [Theory of operation](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/how-it-works/overview.md) |

## The system in one picture

```mermaid
flowchart TB
    subgraph host["Your machine"]
        cli["openFPGALoader CLI<br/>or Control Center GUI"]
        data["share/openFPGALoader<br/>bridges · firmware · drivers"]
    end

    subgraph paths["Execution paths"]
        jtag["JTAG chain<br/>(default)"]
        spi["Direct SPI"]
        dfu["USB DFU"]
        xvc["XVC / remote bitbang"]
    end

    subgraph board["Target board"]
        fpga["FPGA / CPLD"]
        flash["Configuration flash<br/>SPI NOR · internal NVCM · XCF PROM"]
    end

    cli --> paths
    data -.->|bridge bitstreams| jtag
    jtag -->|IDCODE scan → vendor driver| fpga
    jtag -.->|SPI-over-JTAG bridge| flash
    spi --> flash
    dfu --> fpga
    xvc --> jtag
```

One command, four paths: **JTAG** identifies the chain by IDCODE and
dispatches to a vendor driver; **direct SPI** wires the cable straight to the
flash; **DFU** talks to a USB bootloader; **XVC** tunnels JTAG scans over
TCP/IP. Flash writes — on any path — run the same lifecycle: identify the
chip by JEDEC ID, unprotect, erase, program, verify.

## Find your hardware

- [Boards](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/compatibility/boards.md) · [FPGAs](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/compatibility/fpgas.md) ·
  [Cables](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/compatibility/cables.md) — generated support matrices
- [Hardware notes](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/hardware/xilinx.md) — per-vendor file formats, gotchas,
  and recipes
- [`--list-boards` / `--list-cables` / `--list-fpga`](guide-cli-reference.md)
  print exactly what your binary supports

## Community

[github.com/xsession/openFPGALoader](https://github.com/xsession/openFPGALoader) ·
[#openFPGALoader on libera.chat](https://web.libera.chat/#openFPGALoader)

## Licence

openFPGALoader is released under the Apache License 2.0.
