# SPECT and CT with one table

One patient, one table, two scanners. A CT scanner takes the body's shape, the table carries it 1.3 m on to two gamma cameras, and the CT's
image tells how much the body weakened the photons on their way. Six emulated STM32L476 and the Verilog of one FPGA do it. Both images are calculated from
what the controllers *report*, and laid over each other.

> **Simulated, not for diagnosis.** Many sizes are chosen or taken from similar machines (see [Limits](#sources-and-limits)). It is a model for
> learning and testing, not a safety case for a medical device.

| Project | Does |
|---|---|
| `spect-ct-alignment.yaml` | three capsules that both scanners see: finds how far the scanners are mounted off each other |
| `spect-ct-patient.yaml` | a chest with a heart that lacks blood in one place: CT, SPECT, both together |

## Run it

In the Lab: **Open** > **Complete projects**, then **Run**. Or in a terminal:

```bash
embeddyn mechatronics run examples/mechatronics/projects/spect-ct/spect-ct-alignment.yaml
```

The scan starts by itself: CT, heads out, table on, heads in, SPECT, heads back, images. Expect 10 to 15 minutes on a laptop with 12 threads.
In the coordinator's console `s` scans a patient, `c` the capsules, `x` stops, `?` tells where it is.

**bench.py** is the quick way: the same `hybrid.c`, compiled for your computer (it needs `cc`), with table, heads and scanners as formulas.

```bash
python examples/mechatronics/projects/spect-ct/bench.py         # two scans step by step, and all guards: under a minute
```

## Three errors between two images

A place in the CT's image is found in the SPECT's by adding three things. Only controllers may tell them:

| | Comes from | Here |
|---|---|---|
| how far the table went | the table controller's scale | 1300 mm |
| how much deeper the tabletop hangs there | the coordinator reckons it from the load on the table | 3.5 mm with 75 kg |
| how the SPECT gantry is mounted | the alignment scan | 1.8, -1.2, 0.9 mm |

No sensor measures the last one. The alignment scan finds it: a computer looks for the three capsules in both images, and the coordinator takes what is left after the first
two. If the three capsules do not agree within 1 mm, or the result has jumped by more than 2 mm, it keeps the old numbers and says so.

The new numbers last until the project is stopped. To use them in the patient's project, write them into its signals `set.align_x`, `set.align_y`, `set.align_z`; it already holds
those of the scan below.

**Two errors can cancel each other.** If the table's scale is 4 mm wrong while the alignment is measured, the alignment takes the 4 mm in, and the
images fit. They stop fitting when the scale is repaired. The image cannot show it; the machine log can, because it also holds where the body really was:

```bash
python -c "from embeddyn.mechatronics.imaging.fusion import truth; print(truth('CT-FOLDER/scan-1', 'SPECT-FOLDER/scan-1', (1.894, -1.267, 0.828)))"
```

`off` is the whole error, `table` and `align` are its two parts.

## Who does what

| | Does |
|---|---|
| `hybrid_mcu` | the coordinator: order of the scans, way of the table, way of both heads round the body, sag, alignment |
| `scan_mcu`, `generator_mcu`, `fpga/` | the CT, the same as in [ct-scan](../ct-scan) |
| `table_mcu`, `safety_mcu` | the table and its safety node, the same as in [patient-table](../patient-table) |
| `spect_mcu` | turns the gamma cameras and opens their gate, the same as in [spect-scanner](../spect-scanner); it waits for an order (`sequence` 14) |

The table may move only while both heads are fully out. A contact on their rails tells table and safety node so, not the coordinator's program.

## Break it

| Signal | What it does | What happens |
|---|---|---|
| `broken.hangs` | the tabletop hangs lower at the SPECT than reckoned, mm | the SPECT image is lower by as much; no controller sees it |
| `broken.moved` | the patient has moved after the CT, mm | with 15 mm to the right the heart's wall shows a defect that is not there |
| `broken.slip` | a capsule slides between the scans, mm | "misfit": the old alignment stays |
| `broken.head_a`, `broken.head_b` | 0: no power, -1: the drive runs the wrong way | "late", or "heads" before one touches the body |
| `broken.kv_error` | % by which the voltage is higher than its meter says | +10 % makes the activity 10 cm deep 2.7 % too low |
| `panel.door` | 0: door open or emergency stop | everything stops; **Reset**, then start again |
| `broken.drag`, `broken.coupling`, ... | faults of the table | see [patient-table](../patient-table) |

## Is the image right?

| | Allowed | Measured |
|---|---|---|
| three capsules, all six chips emulated | 1 mm | 0.14 mm off the truth; they agree within 0.24 mm |
| tabletop hangs 5 mm lower at the SPECT | the image moves by 5 mm | within 0.4 mm |
| even cylinder of 21 cm, corrected with the CT | +-10 % | -5 to +1 % in all rings, 0.986 of its activity |
| the same without the CT | | less than 40 % in the middle |
| attenuation of water from the CT | 0.0153 per mm | 0.0153 |

The CT's map is as good as a perfect one: the heart's wall gets 61.4 kBq/ml with it and 61.7 with the true map. Without a map it gets 10.0.

The gantry of this project turns at 0.4 rad/s. The heads keep up to 0.7 rad/s; at 1.0 they come too near to the body, and the coordinator stops the scan.

## The guards

`python bench.py guards` tries each one alone, with no guard at all, and with all of them. Without it the harm must appear, or the trial would prove nothing.

| Guard | What goes wrong | Alone | With none | With all | Measured |
|---|---|---|---|---|---|
| place | somebody pushes the tabletop | 0.5 | 19.4 | 0.5 | mm of motion while it counts |
| load | 40 kg less on the table after the CT | 0 | 40 | 0 | kg missing while it counts |
| alignment | nobody has measured the alignment | 0 | 1.8 | 0 | mm between the images |
| misfit | a capsule slides between the scans | 0 | 2.0 | 0 | mm that the new alignment is wrong |
| jump | the table's scale loses 4 mm | 0 | 4.0 | 0 | mm that the new alignment is wrong |
| heads | a head runs towards the body | -7.4 | 162 | -7.4 | mm that the head is in the body |
| time | a head's drive has no power | 10 | 44 | 10 | s of waiting |
| time | the SPECT gantry does not hear the order | 1 | 42 | 1 | s of waiting |

44 and 42 s are where the trial ends.

## Files of a scan

In `~/.local/share/embeddyn/scans` each run has a folder for the CT and one for the SPECT. They hold what [ct-scan](../ct-scan) and
[spect-scanner](../spect-scanner) describe; the SPECT's also has:

| File | Holds |
|---|---|
| `fused.png` | both images over each other, in three cuts |
| `fusion.json` | shift, places of the capsules, which CT it was |
| `ct.bin`, `attenuation.bin` | the CT and the map of attenuation (1/mm at 140.5 keV) on the SPECT's pixels |

The images can be made again with other numbers:

```bash
python -m embeddyn.mechatronics.imaging.fusion --help
```

## Files of the project

| File | Holds |
|---|---|
| `firmware/hybrid-l476/hybrid.c` | the coordinator's logic, without registers |
| `firmware/build.sh` | builds all six (`arm-none-eabi-gcc`, `make`) |
| `parts/spect_gantry.py` | ring and heads of the gamma cameras |
| `parts/panel.py` | start button and safety chain |
| `embeddyn/mechatronics/imaging/hybrid.py` | bodies for both scanners, gamma cameras that see the table's true place |
| `embeddyn/mechatronics/imaging/fusion.py` | attenuation from the CT, capsules, both images together |

## Sources and limits

- Chosen, not measured: how the SPECT gantry is mounted off, the sag (3 mm with 165 kg fully out, as in patient-table), the heads' drives, all activities. Sizes of both scanners: see
  their own projects.
- The SPECT scan runs 190 times faster than time: a view counts for 40 ms and gets the photons of 7.6 s. The CT and all motion run at true speed.
- HU become attenuation with a table measured in a simulated scan of a phantom with five known materials, for 80, 100, 120 and 140 kV.
- **Not modelled:** scattered photons in either scanner, breathing and heartbeat, contrast agent, metal in the patient, decay between the scans.
- The coordinator's controller hears the others through memory of the chips, not through a real CAN bus. The images' computer is Python, not firmware.
- The heads follow a body outline of fixed half widths (`protocol.half_width`, `protocol.half_height`), not one measured in the CT.
