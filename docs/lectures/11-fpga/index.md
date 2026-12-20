# Lecture 11 — FPGA and HDL co-emulation

A Spartan-6 beside a C2000 on SPI: write and debug the FPGA's design, compile it into a model with Verilator, and
run it beside the real firmware in Renode, the two talking bit by bit over SPI.

<video controls preload="metadata" width="100%" src="video/lecture-11.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-11.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/11-fpga/slides.md)

## You will learn

- what an emulated FPGA is here: the **RTL**, the Yosys **netlist** or a 7-series **bitstream**, compiled by
  Verilator, with no routing delays;
- how to design and debug an SPI slave in the **HDL workspace** (OpenHDL Designer) before any firmware exists;
- how a small **design description** turns the HDL into a model, and how the model sits on the MCU's SPI controller
  in Renode;
- how to put the **F28069M + Spartan-6 (SPI)** dev board into a project and check the FPGA's pins with metrics and
  scenarios;
- where the 7-series image model, a **processor inside the FPGA** and **openFPGALoader** fit in.

**Needs:** Renode with the C2000 core (`RENODE_BIN`, see [Build Renode](../../guides/build-renode.md)), Verilator,
Yosys, make and a C++ compiler (the OSS CAD Suite, `OSS_CAD_SUITE_ROOT`). The firmware comes built, so the TI
compiler is not needed. These projects have **no `--mock`**: the mock firmware block knows nothing of the FPGA, so a
mock run would check nothing. The lecture tests therefore run them only when `EMBEDDYN_LECTURE_FPGA` is set
(`metadata.lecture.skip_unless`), and skip them otherwise.

## Example: a walking light over SPI

`examples/lectures/11-fpga/fpga-spi-leds.yaml` — the LAUNCHXL-F28069M with a Spartan-6 (XC6SLX9) on SPI-A as one
firmware instance. The unchanged firmware (`examples/mechatronics/firmware/devboards/boards/f28069_fpga.c`) checks the
FPGA's ID, tests its scratch register and walks one lit LED over the FPGA's eight LEDs. The design is the SPI
register bank of `examples/mechatronics/fpga/spi_bridge`, synthesised by Yosys (`"model": "netlist"`). The FPGA's
LEDs, its `irq` line and its first button are signals through the bridge's bus window.

```bash
iverilog -g2012 -o tb examples/mechatronics/fpga/spi_bridge/hdl/spi_bridge*.v && vvp tb
python -m embeddyn.mechatronics.fpga build examples/mechatronics/fpga/spi_bridge/design.json
embeddyn mechatronics run examples/lectures/11-fpga/fpga-spi-leds.yaml -o leds.csv
embeddyn mechatronics verify examples/lectures/11-fpga/fpga-spi-leds.yaml --check scenarios
embeddyn lab examples/lectures/11-fpga/fpga-spi-leds.yaml
```

| Metric | Value |
|---|---|
| `led0.time` (the first SPI write lights LED 0) | 0.331 s |
| `led1.time`, `led2.time` | 0.561 s, 0.791 s (one step every 0.23 s) |
| `irq.max` with no button | 0 |
| `irq_clear.time` with btn0 held at power-on | 0.411 s (the firmware's read of BTN) |
| netlist model: build the first time, cells | 9.9 s; 98 flip-flops, 52 LUTs, 10 CARRY4 |
| 1.2 s of MCU and FPGA, wall time | 12.0 s (`netlist`), 10.1 s (`rtl`) |

The firmware's console (the serial monitor in the Lab):

```text
fpga id 0xA6 version 1.0
scratch register ok
blink 1 leds 0x01 buttons 0x00 frames 7
blink 2 leds 0x02 buttons 0x00 frames 11
```

Add `model: rtl` under `fpga:` in the project to run the Verilog as written; the LED times are the same.

## Homework: an FPGA update that broke the LEDs

`examples/lectures/11-fpga/homework/` — version 1.1 of the design adds a brightness register for the LEDs and moves
registers around. The firmware is unchanged: its console still reports a good ID and matching read-backs, but the
LEDs stay dark. Fix the design (not the firmware) until `embeddyn mechatronics verify … --check scenarios` passes, and
explain why the firmware's self-check did not notice. The task is in the folder's `README.md`; a solution for
instructors is in `homework/solution/`.

To run the lecture's tests with the tools in place:

```bash
EMBEDDYN_LECTURE_FPGA=1 python -m pytest tests/lectures -k 11-
```

## Read more

- [An FPGA beside an MCU on SPI](../../guides/fpga-mcu-spi.md) — the whole path, from the designer to the Lab
- [A processor inside the FPGA](../../guides/soft-mcu-in-fpga.md) — PicoRV32 in an Artix-7
- [OpenHDL Designer](../../tools/openhdl-designer.md), [FPGA emulator](../../tools/fpga-emulator.md) and
  [openFPGALoader](../../tools/openfpgaloader.md)
- [Dev boards](../../guides/dev-boards.md) — every board part of the Lab
