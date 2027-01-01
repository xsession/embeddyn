# CT, PET and SPECT with one table

One patient lies on one table and goes through three scanners in a row. The CT takes the body's shape, the PET and the SPECT take two tracers, and all three images come out in one
frame: in the Lab's scan viewer, and as DICOM files for any other viewer. Seven emulated STM32L476 and the Verilog of two FPGAs do it. The images are calculated from what the
controllers *report*, all of it in **one machine log**.

> **Simulated, not for diagnosis.** Many sizes are chosen or taken from similar machines (see [Limits](#sources-and-limits)). It is a model for
> learning and testing, not a safety case for a medical device. Every image and every DICOM file says so.

| Project | Does |
|---|---|
| `whole-scanner-patient.yaml` | a chest with a heart that lacks blood in one place and a nodule of 8 mm in the lung: CT, PET, SPECT, three images together |
| `whole-scanner-alignment.yaml` | three capsules that all three scanners see: finds how far the PET and the SPECT are mounted off the CT |

## Run it

In the Lab: **Open** > **Complete projects**, then **Run**. Or in a terminal:

```bash
embeddyn mechatronics run examples/mechatronics/projects/whole-scanner/whole-scanner-patient.yaml
```

The scan starts by itself: CT, heads out, PET, table on, heads in, SPECT, heads back, images. On our computer the scan takes 15 to 30 minutes, the emulated chips most of it.
In the coordinator's console `s` scans a patient, `c` the capsules, `x` stops, `?` tells where it is.

**bench.py** is the quick way: the same `machine.c` and the same `pet.c`, compiled for your computer (it needs `cc`), with table, heads and scanners as formulas.

```bash
python examples/mechatronics/projects/whole-scanner/bench.py         # two scans step by step, and all guards: under a minute
```

## Who does what

| | Does |
|---|---|
| `machine_mcu` | the coordinator: order of the scans, who may move the table, way of both heads round the body, sag, both alignments, when the images are made |
| `scan_mcu`, `generator_mcu`, `fpga/ct` | the CT, the same as in [ct-scan](../ct-scan) |
| `pet_mcu`, `fpga/pet` | the PET, the same as in [pet-scan](../pet-scan) |
| `spect_mcu` | turns the gamma cameras and opens their gate, the same as in [spect-scanner](../spect-scanner) |
| `table_mcu`, `safety_mcu` | the table and its safety node, the same as in [patient-table](../patient-table) |
| `images` | the computer of the console: one log, three images, DICOM. Python, not firmware |

Only the coordinator is new. The controllers of the CT and of the PET each move the table themselves while it is their turn; the coordinator passes their orders on, and nobody else's.
`protocol.planes` leaves a scanner out: 1 only the PET after the CT, 2 only the SPECT, 3 both, 0 the CT alone.

## One log, one frame

| Plane | Middle at a travel of | Mounted off the CT's axis by (x, y, z) |
|---|---|---|
| CT | 1260 mm | |
| PET | 1910 mm | -1.4, 0.8, 1.1 mm |
| SPECT | 2560 mm | 1.8, -1.2, 0.9 mm |

Where a place of the body is in each image follows from three numbers: how far the table went (its scale), how much deeper the tabletop hangs there (reckoned from the load), and how
the plane is mounted (the alignment scan). The coordinator reports the first two with each view; they go into the log. The third is its alignment table.

When all scans are done, the logs of the three scanners become one, by time on one clock. From then on nothing else is read. A test takes the three other logs away and gets the same
images to the last bit.

The log also has columns with what was really so (`true_...`). Images are never made from them; the code that makes images cannot ask for them. They are for finding out why an image is wrong:

```bash
python -c "from embeddyn.mechatronics.imaging.study import truth; print(truth('STUDY-FOLDER/study-1'))"
```

That prints how far the PET and the SPECT lie off the CT, in mm.

## DICOM

`dicom/` in the folder of the study has a CT series, a PET series (a file for each slice) and a SPECT (one file with all slices). They have one study and one frame of reference, so a viewer
can lay them over each other. HU and Bq/ml are scaled as the standard says. The patient's name begins with `SIMULATED`, the word is also in the pixels, and the files are marked as images for
quality control.

Checked with ImageMagick, which shares no code with this writer: it opens all three kinds, and for CT and PET reads the same places and sizes. **Not checked:** the files have not been opened in a
radiology viewer. ImageMagick does not read the place of a SPECT; the standard leaves open what "behind the first slice" means for the sign of its slice spacing, and it is taken here as
"away from who looks at the slice", towards the head. If a viewer shows the SPECT with head and feet swapped, that is the line to change (`imaging/dicom.py`).

## Break it

| Signal | What it does | What happens |
|---|---|---|
| `broken.pet_hangs`, `broken.hangs` | the tabletop hangs lower in the PET, or at the SPECT, than reckoned, mm | that image is lower by as much; no controller sees it |
| `broken.pet_moved`, `broken.moved` | the patient has moved before the PET, or before the SPECT, mm | that image lies to the side, and its correction for the body is wrong |
| `broken.slip` | a capsule slides before the SPECT, mm | "misfit": both old alignments stay |
| `panel.load` | change it after the CT | the coordinator stops: its sag would be wrong |
| `broken.head_a`, `broken.head_b` | 0: no power, -1: the drive runs the wrong way | "it takes too long", or stopped before a head touches the body |
| `broken.silent`, `broken.clock_error`, `cooling.flow` | faults of the PET's detectors | see [pet-scan](../pet-scan); when the PET stops, all stops |
| `panel.door` | 0: door open or emergency stop | everything stops; **Reset**, then start again |
| `broken.drag`, `broken.coupling`, ... | faults of the table | see [patient-table](../patient-table) |

## Is the image right?

| | Allowed | Measured |
|---|---|---|
| chest, seven chips emulated: PET and SPECT off the CT, from the machine's true state | 4 mm | 0.14 and 0.17 mm |
| three capsules with 135 kg on the table, which bend the tabletop by 5.5 mm more at the SPECT, all chips emulated: alignment found | 0.6 mm | PET 0.14 mm off the truth, SPECT 0.14 mm; the capsules agree within 0.17 mm |
| the same capsules, read from the DICOM files, without chips | 4 mm | under 1.5 mm, asserted in a test |
| four faults at once: tabletop 3 mm lower in the PET and 2 mm at the SPECT, patient 2 mm to the left and 4 mm to the right, all chips emulated | the images move by as much | within 0.15 mm; no controller notices |
| nodule of 8 mm, drawn with 45 kBq/ml, at its brightest in the PET | | 26 kBq/ml: it is hardly larger than what the ring can tell apart |
| heart muscle in the SPECT, drawn with 95 kBq/ml | | 68 kBq/ml at its brightest: the cameras blur a wall of 11 mm |
| the place without blood, drawn with 12 kBq/ml | | 9.5 kBq/ml on average |
| images made from the one log alone | the same | the same to the last bit |

## The guards

`python bench.py guards` tries each one alone, with no guard at all, and with all of them. Without it the harm must appear, or the trial would prove nothing.

| Guard | What goes wrong | Alone | With none | With all | Measured |
|---|---|---|---|---|---|
| place | somebody pushes the tabletop | 0.5 | 19.3 | 0.5 | mm of motion while it counts |
| load | 40 kg less on the table after the CT | 0 | 40 | 0 | kg missing while PET or SPECT counts |
| alignment | nobody has measured the alignment | 0 | 1.8 | 0 | mm between the images |
| misfit | a capsule slides after the CT | 0 | 2.0 | 0 | mm that the new table is wrong |
| jump | the table's scale loses 4 mm | 0 | 4.0 | 0 | mm that the new table is wrong |
| heads | a head runs towards the body | -7.4 | 162 | -7.4 | mm that the head is in the body |
| time | a head's drive has no power | 10 | 71 | 10 | s of waiting |
| time | the PET's controller does not hear the order | 1 | 82 | 1 | s of waiting |
| time | the SPECT gantry does not hear the order | 1 | 70 | 1 | s of waiting |

82, 71 and 70 s are where the trial ends.

## Files of a scan

In `~/.local/share/embeddyn/scans` each run has a folder for each scanner, as its own example describes, and one for the study:

| File | Holds |
|---|---|
| `study.json` | which scans, hashes of their raw data and of the log, alignment, places of the capsules |
| `machine-log.bin` | the one log: a row for each view of the CT, block of the PET, and view of a head of the SPECT |
| `fused.png` | PET and SPECT over the CT, in three cuts |
| `dicom/CT`, `dicom/PT`, `dicom/NM` | the images |

The images can be made again with other numbers:

```bash
python -m embeddyn.mechatronics.imaging.study --help
```

## Files of the project

| File | Holds |
|---|---|
| `firmware/machine-l476/machine.c` | the coordinator's logic, without registers |
| `firmware/build.sh` | builds all seven (`arm-none-eabi-gcc`, `make`) |
| `parts/` | start button and safety chain; ring and heads of the gamma cameras |
| `embeddyn/mechatronics/imaging/study.py` | the one log, the three images, the console's computer |
| `embeddyn/mechatronics/imaging/dicom.py` | the DICOM files |
| `embeddyn/mechatronics/gui/static/scanview.js` | the scan viewer |

## Sources and limits

- DICOM: [PS3.3](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/PS3.3.html) (the modules of CT, PET and NM images), PS3.5 (the coding). Sizes of the scanners: see their own projects.
- Chosen, not measured: the way from plane to plane, how PET and SPECT are mounted off, the sag, all activities.
- The CT and all motion run at true speed. The PET counts 8 times, the SPECT 190 times faster than time.
- **Not modelled:** the two tracers disturb each other. In a real machine the PET tracer's 511 keV photons go through the collimators of the gamma cameras and darken the SPECT image; here each
  scanner sees only its own tracer. Also not modelled: scattered photons in CT and SPECT, breathing and heartbeat, decay between the scans, metal in the patient.
- The coordinator hears the others through memory of the chips, not through a real CAN bus.
- The PET has one bed of 15 cm here; the CT covers 15 cm. Outside the CT the map goes on with its last slice.
