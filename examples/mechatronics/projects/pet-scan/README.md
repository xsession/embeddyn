# PET from the firmware to the image

A patient got a sugar with fluorine-18. Each decay sends two photons of 511 keV in nearly opposite directions. A ring of 24 detector modules looks for photons that
arrive together, the pair finder's Verilog decides which belong together, and an image is calculated from the pairs, corrected with a CT. Three emulated
STM32L476 move the table, watch the ring and order the beds.

> **Simulated, not for diagnosis.** Many sizes are chosen or taken from similar machines (see [Limits](#sources-and-limits)). It is a model for
> learning and testing, not a safety case for a medical device.

| Project | Does |
|---|---|
| `pet-chest.yaml` | a chest with a nodule of 8 mm in the left lung, in two beds |
| `pet-quality.yaml` | six balls of 10 to 37 mm in a warm body, as in the image quality test of NEMA NU 2 |

## Run it

In the Lab: **Open** > **Complete projects**, then **Run**. Or in a terminal:

```bash
embeddyn mechatronics run examples/mechatronics/projects/pet-scan/pet-chest.yaml
```

The scan starts by itself. In the scan controller's console `s` scans, `x` stops, `?` tells where it is.

**bench.py** is the quick way: the same `pet.c`, compiled for your computer (it needs `cc`).

```bash
python examples/mechatronics/projects/pet-scan/bench.py          # the scan step by step, and all guards: seconds
python examples/mechatronics/projects/pet-scan/bench.py image    # with the project's ring, up to the image: some minutes
```

## How a pair is found

| Step | Where |
|---|---|
| a photon stops in a crystal: module, crystal, time, energy | `imaging/petring.py` |
| only 435 to 650 keV, only modules that may be used, time corrected with the module's own clock table | `fpga/pet_core.v` |
| two photons less than 2.5 ns apart, in modules that are at least 6 apart | `fpga/pair_finder.v` |
| the same again with one of them 100 ns late: these pairs can only be chance, and tell how many of the others are | `fpga/pair_finder.v` |
| counters for every module, read by the controller | `fpga/pet_core.v`, `firmware/pet-l476` |

The gate that lets pairs through opens only if the controller asks for it, says that the table is in place, and the safety chain is closed. That is in the Verilog, not only in the program.

## What the image is corrected for

| | With | Without it |
|---|---|---|
| photons weakened by the body | the CT, changed to 511 keV | 0.08 |
| photons turned in the body | a simulation of the first image | 1.40 |
| pairs by chance | the late pairs | 0.99: with the time of flight most of them seem to come from outside the body, and do little harm |
| crystals that see more or less, clocks that differ | a service scan of a rod source, made for this detector | nobody counts: "service", or "clock" with another detector's tables |

(Even barrel of 21 cm; a number is the activity in its middle, 1.00 is right. With all corrections: 1.01.)

## Who does what

| | Does |
|---|---|
| `pet_mcu` | order of the beds, sag of the tabletop, voltage of the detectors by their warmth, looks at every module's counts and clock, tells the computer when to begin |
| `table_mcu`, `safety_mcu` | the table and its safety node, the same as in [patient-table](../patient-table) |
| `fpga/` | finds the pairs |
| `ring` | body, crystals, cooling; writes the pairs to files |
| `images` | the image, over the CT |

## Break it

| Signal | What it does | What happens |
|---|---|---|
| `broken.silent` | number of a module without signal | its lines are left out of scan and image; more than one stops the scan |
| `broken.clock_error` | ns that the clock of module 5 is wrong | "clock" above 0.35 ns. Without the guard 1.5 ns make the barrel 0.90 on average, and 0.83 on one side, because the time of flight puts the pairs in the wrong place |
| `cooling.water` | degrees of the cooling water | the voltage follows, and the counts stay |
| `cooling.flow` | 0: the pump stands still | "hot" |
| `broken.hangs` | the tabletop hangs lower than reckoned, mm | the image is lower by as much; no controller sees it |
| `broken.moved` | the patient has moved after the CT, mm | the image is off by as much, and the map does not fit |
| `broken.travel_brake`, `broken.drag`, ... | faults of the table | see [patient-table](../patient-table) |
| `panel.door` | 0: door open or emergency stop | the gate closes at once; **Reset**, then start again |

## Is the image right?

| | Limit | Measured |
|---|---|---|
| a small source 1 cm off the middle: across | 5.2 mm | 4.4 mm wide |
| the same along the patient | 4.9 mm | 3.0 mm wide |
| 10 cm off the middle: across | 5.5 mm | 4.7 mm wide |
| sensitivity | 5.0 counts/s per kBq | 5.0; fitted, so it proves nothing |
| pairs with a turned photon | 44 % | 32 %; photons turned twice are not simulated |
| even barrel of 21 cm, corrected with the CT | ±10 % | 0.98 to 1.01 in all rings, 0.95 to 1.03 in all slices |
| the same with a dead module | ±10 % | 0.94 to 1.04 all round; without the guard it is 0.92 on average, and 0.89 on one side |
| chest, three chips emulated: liver, tissue, heart muscle | | 5.90 of 6, 2.18 of 2.2, 21.1 of 22 kBq/ml |
| the nodule of 8 mm | | 24 of 45 kBq/ml at its brightest: it is hardly larger than what the ring can tell apart |

The six balls of `pet-quality.yaml`, in 40 s of counting, with all three chips emulated. Contrast: 100 % would be perfect. Spread: how much places differ that should be equal.

| Ball | Contrast, limit | Measured | Spread, limit | Measured |
|---|---|---|---|---|
| 10 mm, hot | 15 % | 37 % | 9 % | 13 % |
| 13 mm, hot | 30 % | 63 % | 8 % | 11 % |
| 17 mm, hot | 35 % | 62 % | 7 % | 8 % |
| 22 mm, hot | 50 % | 71 % | 7 % | 7.2 % |
| 28 mm, cold | 70 % | 71 % | 5 % | 6.6 % |
| 37 mm, cold | 85 % | **77 %** | 5 % | 5.4 % |

The largest ball and the spread miss their limits. The ball stays too bright: the blur of ring and filter alone takes 17 points, and places without tracer get near to zero only slowly in this calculation. The spread is too large because
so few pairs are counted. The limits are those the real product was approved with ([FDA K253844](https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253844.pdf)).

## The guards

`python bench.py guards` tries each one alone, with no guard at all, and with all of them. Without it the harm must appear, or the trial would prove nothing.

| Guard | What goes wrong | Alone | With none | With all | Measured |
|---|---|---|---|---|---|
| place | the table slips | 0.5 | 8.0 | 0.5 | mm off while it counts |
| modules | a module dies | 0 | 1 | 0 | 1: its lines are in the image as if they had counted nothing |
| modules | four modules die | 0 | 1 | 0 | the same; the scan stops |
| clock | a clock jumps | 0 | 1 | 0 | 1: counted on with a wrong clock |
| clock | a clock drifts beside a dead module | 0 | 1 | 0 | the same; each clock is compared with the nearest modules in use |
| voltage | the room warms | 0 | 0.75 | 0 | part of the light that is missing |
| hot | the cooling fails | 35.0 | 60.0 | 35.0 | degrees of the detectors |
| time | the image processor does not answer | 7 | 40 | 7 | s of waiting |
| service | the tables are those of another detector | 0 | 1 | 0 | 1: counted with them |

40 s is where the trial ends.

## Files of a scan

In `~/.local/share/embeddyn/scans` each run has a folder with one folder for each scan:

| File | Holds |
|---|---|
| `raw.bin` | every pair: two crystals, difference of the times, prompt or late |
| `modules.bin` | what each module counted |
| `machine-log.bin` | what the controllers reported, and beside it the truth |
| `gains.bin`, `clocks.bin` | the detector's tables from the service scan |
| `scan.json`, `truth.json` | settings; how many pairs of each kind there really were |
| `image.bin`, `slices.png`, `image.png` | the image in Bq/ml, three cuts of it, and the same over the CT |

The image is made without the truth. It can be made again with other numbers:

```bash
python -m embeddyn.mechatronics.imaging.petfile --help
```

## Files of the project

| File | Holds |
|---|---|
| `firmware/pet-l476/pet.c` | the scan controller's logic, without registers |
| `firmware/build.sh` | builds all three (`arm-none-eabi-gcc`, `make`) |
| `ct/*.npz` | the CT of each body on cells of 4 mm, from the simulated scanner of [ct-scan](../ct-scan); made again with `python -m embeddyn.mechatronics.imaging.petbody chest ct/chest.npz` |
| `embeddyn/mechatronics/imaging/petring.py` | crystals and photons |
| `embeddyn/mechatronics/imaging/petimage.py` | the image from the pairs |
| `embeddyn/mechatronics/imaging/petquality.py` | the tests of NEMA NU 2, made simpler |

## Sources and limits

- Ring, crystals and energy window are those of a published scanner (24 modules, 27 x 38 crystals each). Its sensitivity is a setting here, fitted to the published 5.0 counts/s per kBq: it proves nothing.
  Energy and time resolution, dead time and the spread of the crystals are chosen.
- **Two ways to the pairs.** The Verilog sees every photon of 1 ms in each 10 ms, and its counters go to the controller. The pairs of the image are drawn directly by a fast model for the whole time, because
  tens of millions of photons per second are too many to simulate. A test gives the fast model's pairs to the Verilog photon by photon, and it finds the same ones.
- The scan runs 8 times faster than time: a bed of 2.5 s gets the pairs of 20 s. Clinical beds take minutes, so these images are noisier.
- **Not modelled:** photons turned twice or more, scattered in the table or from outside the body's drawing, breathing and heartbeat, decay and motion of the tracer during the scan, positrons that go further in the lung.
- The correction for turned photons uses the same physics as the simulation. On a real scanner it would fit less well.
- The CT was calculated beforehand with a perfect gantry, not scanned in the same run. The service scan is calculated too.
- Detectors warm up in seconds instead of minutes. The computer for the image is Python, not firmware.
