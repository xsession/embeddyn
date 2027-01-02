# CT scan

A 16-row CT scanner from firmware to image: a rotor of 900 kg turns twice a second, a table carries a chest through it, and four emulated
STM32L476 and the Verilog of one FPGA work together so that there are X-rays only when everything is right. The image is calculated from what
the controllers *report*. If one of them is wrong, you see it in the image, or there is none.

> **Simulated, not for diagnosis.** Geometry, tube, generator and rotor are chosen or taken from similar machines (see [Limits](#sources-and-limits)). It is
> a model for learning and testing, not a safety case for a medical device.

`ct-scanner` beside it is something else: a load test of many controllers, without X-rays or images.

## Run it

In the Lab: **Open** > **Complete projects** > `ct-scan`, then **Run**. Or in a terminal:

```bash
embeddyn mechatronics run examples/mechatronics/projects/ct-scan/ct-scan.yaml
```

The first scan starts by itself: X-rays from second 4.0 to 5.6, then the image. That takes about 3 minutes on a laptop with 12 threads. After it, set
the protocol with the sliders and press **Start a scan**, or type in the scan controller's console: `k120 m200 r2 p1.375 f1180 l40` and Enter
(kV, mA, turns a second, pitch, begin and length in mm; `p0` lets the table stand). `x` stops, `?` tells where it is.

The Verilog is compiled when [Verilator](https://verilator.org) is there (also in an OSS CAD Suite: `OSS_CAD_SUITE_ROOT`) and a C++ compiler. Without them the same rules run in Python;
`scan.json` says which it was. The tests compare both.

**bench.py** is the quick way: the same `scan.c` and `generator.c`, compiled for your computer (it needs `cc`), joined to the same rotor, tube and FPGA rules.

```bash
python examples/mechatronics/projects/ct-scan/bench.py          # one scan step by step, and all guards: a few seconds
```

## Who does what

| | Does |
|---|---|
| `scan_mcu` | speed of the rotor, protocol, orders to the table, sequence; writes the registers of the FPGA |
| `generator_mcu` | filament, anode, voltage; watches them |
| `table_mcu`, `safety_mcu` | the table and its safety node, the same as in [patient-table](../patient-table) |
| `fpga/view_trigger.v` | counts the encoder, divides each turn into 984 views, says when it is sure of the place |
| `fpga/xray_enable.v` | the line that lets the inverter work. A condition that fails takes it away and holds it down until the reset; it also counts the views and has a timer of its own |

A program can hang, so the last word has the FPGA. X-rays need all of these: rotor at speed, encoder in step, table as planned, safety chain closed,
data link alive, generator ready.

## Break it

| Signal | What it does | What happens |
|---|---|---|
| `panel.door` | 0: door open or emergency stop | X-rays off within one step of the simulation (1 ms), brake on the rotor, table stops |
| `broken.arc` | an arc in the tube | the voltage is back after 1 ms. Three views are marked and filled from their neighbours; the scan goes on |
| `broken.lose` | the encoder loses 324 counts, 3 views | the FPGA switches off: "encoder" |
| `broken.channel` | one channel gives 95 % | a ring with a radius of 42 mm |
| `broken.kv_error` | % by which the voltage is higher than its meter says | at +5 % water reads about -7 instead of 0: no guard sees it, only the image |
| `broken.drag`, `broken.coupling`, ... | faults of the table | see [patient-table](../patient-table) |

Press **Reset** after a stop, then **Start a scan**.

## Is the image right?

| | Allowed | Measured |
|---|---|---|
| water, 80 to 140 kV, one turn | 0 +-7 HU | within 1 HU, middle and edge |
| water in a helix, 16 rows, pitch 1.375, ten slices | 0 +-7 HU | within 1.2 HU |
| noise times the root of the dose, 12.5 to 200 mAs | constant | 174.5 to 177.7 |
| a weak channel, reckoned at 42.0 mm | a ring there | 42.5 mm |
| 2 % of the contrast is left, filter `sharp` | 15.9 lp/cm +-10 % | 15.2 near the middle, 14.8 at 100 mm |
| X-rays longer than planned | at most 10 % | 1.577 s for 1.576 s |
| table off its plan during X-rays | 1 mm | 0.01 mm |

The filter `sharp` was fitted to that resolution; the others follow from the model. The comparison with a real scanner is in
[Is the CT realistic?](../../../../docs/lab/ct-phantom.md): its raw data went through the same image calculation. The maker's own images of it are not published,
so that comparison is **not done**.

`ct-phantom.yaml` is the same scanner with the accreditation phantom on its table and a detector of 30 X-Tile HS modules ([how to build one](../../../../docs/lab/detectors.md)). After the scan, the card **Phantom test** shows each value, its limit and the value of a real
scanner. Its tube gives 0.65 of the photons of `ct-scan.yaml` (`tube` of the gantry), which is what the real scanner's file says.

## The guards

`python bench.py guards` tries each one three times: alone, with no guard at all, and with all of them. Without it the harm must appear, or the trial
would prove nothing.

| Guard | What goes wrong | Alone | With none | With all | Measured |
|---|---|---|---|---|---|
| scan: table | the table runs 20 % too slow | 1.0 | 9.4 | 1.0 | mm off its plan |
| scan: speed | the rotor slows down | 203 | 1527 | 95 | ms of X-rays after it |
| scan: protocol | 600 mA asked for | 0 | 559 | 0 | mA in the tube |
| scan: time | the FPGA has a wrong number of views | 1512 | 3000 | 1512 | ms of X-rays after it |
| fpga: rotor speed | the rotor slows down | 95 | 1527 | 95 | ms of X-rays after it |
| fpga: encoder | the encoder loses 3 views | 0 | 1427 | 0 | ms of X-rays after it |
| fpga: table | the table's line falls | 0 | 1426 | 0 | ms of X-rays after it |
| fpga: safety chain | the door opens while the program hangs | 0 | 1471 | 0 | ms of X-rays after it |
| fpga: data link | the slip ring loses the data | 0 | 1426 | 0 | ms of X-rays after it |
| fpga: generator | the generator takes its line back | 0 | 1426 | 0 | ms of X-rays after it |
| fpga: backup timer | a wrong number of views | 1580 | 3000 | 1512 | ms of X-rays after it |
| fpga: miscounted turn | the encoder loses 3 views | 203 | 1427 | 0 | ms of X-rays after it |
| tube: voltage | the inverter gives 12 % too little | 6 | 1426 | 6 | ms of X-rays after it |
| tube: current | the filament is heated too much | 110 | 1426 | 110 | ms of X-rays after it |
| tube: arcs | the tube arcs again and again | 62 | 1354 | 62 | ms of X-rays after it |
| tube: anode | the anode stops | 7 | 1426 | 7 | ms of X-rays after it |
| tube: heat | the anode is nearly too hot | 0 | 898 | 0 | ms of X-rays |
| tube: range | 600 mA asked for | 0 | 559 | 0 | mA in the tube |
| tube: long | everything goes on too long | 2846 | 3000 | 1512 | ms of X-rays after it |
| tube: unasked | voltage while the line is down | 0 | 1 | 0 | 1: nobody notices |

The times start at the fault, 0.15 s after the X-rays; 0 means within the same millisecond. `tube: long` was set to 3 s for the trial (60 s in the chip).

## Files of a scan

`~/.local/share/embeddyn/scans/ct-scan-.../scan-N`:

| File | Holds |
|---|---|
| `raw.bin` | 16 bits for each cell, [view, row, channel], about 90 MB for this scan |
| `machine-log.bin` | for each view, what the machine really did and what it reported |
| `service.bin` | dark and air scan |
| `image.bin`, `image.png`, `slices.png` | HU as 16-bit integers, and pictures of it |
| `scan.json`, `image.json` | settings, sizes, checksums, what stopped the scan |

The same raw data give other images:

```bash
python -m embeddyn.mechatronics.imaging.ctfile FOLDER --kernel sharp --size 200 --pixels 512
```

`--as-is` leaves views with an arc as they are, `--bad 520` takes a known weak channel from its neighbours.

## Files of the project

| File | Holds |
|---|---|
| `firmware/scan-l476/scan.c` | the scan controller's logic |
| `firmware/generator-l476/generator.c` | the generator's logic |
| `firmware/*/main.c`, `firmware/common/chip.h` | pins, converter, console: bare metal, no SDK |
| `firmware/build.sh` | builds all four (`arm-none-eabi-gcc`, `make`) |
| `fpga/` | Verilog, and the harness that Verilator joins to it |
| `parts/panel.py` | start button and safety chain |
| `embeddyn/mechatronics/imaging/ct*.py`, `xray.py` | rotor, tube, detector, bodies, image |

Bodies: set `body` of the gantry to `chest`, `accreditation`, `water`, `rods` or `wire`. For all but the chest set `fine` to `2 3 1` if you want several rays in each cell.

## Sources and limits

- 16 rows, 896 channels, 70 cm bore, 0.5 s a turn, 80 to 140 kV, 10 to 440 mA, 60 kW, 15.9 lp/cm: brochure of the Mediso AnyScan. Its geometry is not published:
  570 and 1040 mm are those of similar scanners.
- Chosen, not measured: the rotor's drag and drive, the filament's curve, afterglow, crosstalk, noise of the electronics, bowtie.
- **Not modelled:** scattered X-rays, the anode's heel effect, a moving patient (heart and lungs stand still), a real slip ring.
- Attenuation of the materials: fits to EPICS2025 (CC BY 4.0).
- Exposure limits (end by itself, at most 110 % by the backup timer, reset before a restart, 1 mm of the table): after 21 CFR 1020.33.
- Image: weighted filtered back projection after Stierstorfer and others (Phys. Med. Biol. 49, 2004), written for this project.
- Between the controllers and the FPGA the registers go through memory of the chips, not through a real SPI or CAN bus. What the table reports comes 1 ms late.
- The voltage's measured value comes from the same divider that regulates it. That is why no guard sees `broken.kv_error`.
