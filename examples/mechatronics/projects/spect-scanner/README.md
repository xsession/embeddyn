# SPECT scanner: from the firmware to the image

Two gamma camera heads turn round a patient. Two STM32L476 run the scanner; the image is calculated from what they report.
The firmware is real and runs in Renode; mechanics, patient, photons and detectors are simulated.

**The images are simulated. They are not for diagnosis.**

| Project | What happens |
|---|---|
| `spect-calibration.yaml` | A point source in air. Head A sits 5 mm off its place, head B 3 mm. The firmware scans the point, finds the centre of rotation of both heads, and scans again: a smear turns into a point |
| `spect-patient.yaml` | A heart scan. The light curtains keep the heads near the body, the gantry turns half a turn in one go, and the image shows the heart's muscle with a weak place in it |

## In the Lab

**Open ▾ › Complete projects**, one of the two, then **Run**. **What the heads count** shows each view; **Image** gets its picture
when a scan is done. **3-D view** shows ring and heads as they move. Gantry and firmware run in steps of 1 ms (calibration) and 0.1 ms (patient): see [Time](#time).

Or in a terminal:

```bash
python -m embeddyn mechatronics run examples/mechatronics/projects/spect-scanner/spect-calibration.yaml
```

Each run makes a folder in `~/.local/share/embeddyn/scans` (or in `EMBEDDYN_SCANS_DIR`), and in it one for each scan:

| File | What is in it |
|---|---|
| `raw.bin`, `raw.jsonl` | the counts: for each head and view two pictures of 96 x 128 pixels, photopeak and scatter window. A line of the `.jsonl` says where a picture is, and has its SHA-256 |
| `machine-log.*` | for each picture: time, exposure, dead time, and the position twice: `true_` from the mechanics, `said_` from the firmware |
| `uniformity.*` | the flood table of both heads, from before any fault |
| `scan.json` | camera, phantom, seed, faults |
| `image.*`, `slices.png` | the image in Bq/ml, its picture, and cuts across the patient |

Another image from the same scan, for example without the correction for the patient's own absorption:

```bash
python -m embeddyn.mechatronics.imaging.scanfile <folder of the scan> --no-attenuation --iterations 8
```

## True and reported

The raw data is made with the true positions. The reconstruction gets only the reported ones: asking it for a true one is an error in
the program. So an encoder that loses counts, a head that sits wrong or a badly tuned drive spoils the image, as in a real scanner.

Try it: set `shift_a` in the calibration project, or `weak_tube_head: 1` of the camera, which makes a phototube weak after the flood
table was measured. Or add a fault to the project:

```yaml
faults:
  - {signal: sensors.encoder, type: offset, offset: 1000, start: 3.0}        # 0.5 degrees, from 3 s on
```

## Wires of the gantry controller

| Pin | Goes to |
|---|---|
| PA6, PA7 | encoder on the drive motor, 655360 counts in a turn of the gantry (TIM3) |
| PC0, PC1 | radius of head A and B, 5 V/m |
| PC4 | home switch, 1 on the positive side of 0° |
| PC5 | emergency stop chain, 1 = closed |
| PB0 | gate of the detectors, 1 = count |
| PB1 | brake of the gantry, 1 = released |
| PA5 | fault LED |
| PA2, PA3 | console, 115200 baud: `S` start, `X` stop, `?` status |

With 8 added to `sequence` a scan waits for an order from another controller (a new number at `0x2000018C`), as in [spect-ct](../spect-ct).

The torque goes to the drive amplifier, and the detectors' numbers come back, by registers at fixed addresses. They stand for the
messages of a drive bus and a detector link, which are not modelled.

The other controller, for the light curtains, is that of [`../../spect-body-contour.yaml`](../../spect-body-contour.yaml).
Both sources are in [`firmware`](firmware); `firmware/build.sh` builds them with `arm-none-eabi-gcc` and `make`.

## What is modelled, and what is put in

| | |
|---|---|
| **Put in from published data** | blur 7.4 mm at 10 cm and 170 cpm/µCi (LEHR collimator, Tc-99m). The tests check that the chain keeps them; they do not prove them |
| **Calculated** | blur at other distances, absorption in the body, chance of the counts, dead time, decay, motion during a view |
| **An estimate** | scattered photons: 3.5 % of the primary ones for each cm of tissue, spread by a bell of 28 mm |
| **Drawn** | the patient: ellipsoids with chosen uptakes, not a person |
| **Stands in for something** | the absorption map is the phantom's own; a real scanner takes it from its CT |
| **Not in it** | single photons, their energy spectrum, light and phototube signals, photons through the collimator's walls, breathing |
| **Shortened** | minutes of the scan. The firmware's gate is open for seconds; `time_factor` says how many seconds of counting one of them is |

## Time

The calibration takes 3 to 6 minutes, the patient scan about a quarter of an hour. The image itself takes well under a minute.

Most of the time goes into the emulated controllers: each has an emulator of its own, which stops and is read once in every step.
Measured on a laptop with 12 threads, the controllers side by side (`scheduler: {parallel: true}`):

| Controllers | Step | Real time for 1 simulated second |
|---|---|---|
| 4 | 0.1 ms | 41 s (one after the other: 66 s) |
| 8 | 0.1 ms | 78 s |
| 12 | 0.1 ms | 115 s |
| 12 | 1 ms | 34 s |

They also need 10 to 17 s each to start. Measure your computer with
`python examples/mechatronics/projects/spect-scanner/speed_test.py 4 8 12`.
