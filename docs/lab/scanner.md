# Medical scanner: SPECT, from firmware to image

A dual-head SPECT camera as a digital twin: real firmware turns the gantry, simulated detectors count, and the image is
calculated from what the firmware *reports*. If the firmware is wrong, you see it in the image.

| | |
|---|---|
| **Examples** | **Open ▾ › Complete projects**: `spect-calibration.yaml`, `spect-patient.yaml` |
| **Needs** | Renode; no graphics card |
| **Files** | `~/.local/share/embeddyn/scans`, a folder for each run |

!!! warning "Simulated images"
    They are for testing machines, firmware and image calculation. They are not for diagnosis.

![A drawn patient's heart, scanned and reconstructed: three cuts](../images/lab/scanner-patient.png)

## Find the centre of rotation

1. Open `spect-calibration.yaml` and press **Run**. A point source is on the table. Head A sits 5 mm off its place, head B 3 mm;
   nobody has told the firmware.
2. **What the heads count** shows the point in both heads, view by view.
3. After the first scan **Image** shows a smear, twice as wide as it should be. The firmware fits a sine to where it saw the point and
   prints on its console: `centre of rotation: A -5.01 mm, B 3.01 mm`.
4. It scans again with these numbers. **Image** now shows a point.

![The same point source before and after the firmware's calibration](../images/lab/scanner-calibration.png)

## Scan a patient

Open `spect-patient.yaml` and press **Run**. One controller moves the heads to the body with infrared light curtains and
follows its shape; the other turns the gantry through half a turn with the detectors open. The image shows the muscle of the
heart with a weak place at its front, and the liver below it.

This one is slow: see [Speed](#speed).

## Watch it move

Press **3-D view** above the schematic. Ring and heads stand where the mechanics have them; head A has the blue stripe, head B
the orange one. In the patient scan you see the heads come to the body and follow it round. Drag to look from another side.

![The scanner in the 3-D view, during the patient scan](../images/lab/scanner-3d.png)

## The gamma camera in your own project

Add a Python part with the model `embeddyn.mechatronics.imaging.gammacamera:GammaCamera`.

| Input | From |
|---|---|
| `angle`, `radius_a`, `radius_b`, `shift_a`, `shift_b` | the mechanics: where the heads really are |
| `said_angle`, `said_radius_a`, `said_centre_a`, ... | the firmware: where it believes they are |
| `gate`, `view`, `scan`, `state`, `fault` | the firmware: when to count. `state` 6 ends a scan, 7 is a fault |

| Setting | Meaning |
|---|---|
| `phantom` | `point`, `cylinder` (warm water with six cold spheres) or `torso` |
| `activity` | Bq for the point, Bq/ml for the cylinder, a factor for the torso; 0 takes the usual one |
| `time_factor` | how many seconds of counting one simulated second stands for |
| `seed` | another number gives other noise; the same number gives the same counts, bit by bit |
| `weak_tube_head`, `weak_tube_across`, `weak_tube_along`, `weak_tube_left` | a phototube that lost a part of its gain after the flood table was made: head (0 is none), place in mm, what is left |
| `iterations`, `smooth` | of the image: rounds of the calculation, and the filter at the end in mm |

Events tell of each picture; the pictures themselves go to files, so telemetry stays small.
[File formats, wires, and what is modelled and what is not](https://github.com/xsession/embeddyn/tree/main/examples/mechatronics/projects/spect-scanner).

## Speed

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
