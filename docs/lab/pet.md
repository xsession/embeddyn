# PET scanner

A sugar with a radioactive tracer collects where the body burns much of it. Each decay sends two photons in opposite directions, and a ring of 24 detector
modules looks for photons that arrive together. Three emulated chips, the Verilog that finds the pairs, and the image calculation do the work.

| | |
|---|---|
| **Examples** | **Open ▾ › Complete projects**: `pet-chest.yaml`, `pet-quality.yaml` |
| **Needs** | Renode; no graphics card. With Verilator the pair finder's Verilog runs, without it the same rules in Python |
| **Files** | `~/.local/share/embeddyn/scans`, one folder for each run |

!!! warning "Simulated images"
    They are for testing machines, firmware and image calculation. They are not for diagnosis.

![Three cuts through a drawn chest: the CT in grey, the tracer over it in colour](../images/lab/pet-fused.png)

## Scan

1. Open `pet-chest.yaml` and press **Run**. The scan starts by itself.
2. Press **3-D view** to see the table go into the ring.
3. **Scan controller** says what happens: table to the first bed, counting, next bed, image. **What the ring counts** comes after some seconds: how many pairs, by their place along the ring (down) and their angle (across).
4. **PET over the CT** comes last; ⛶ on its card makes it large. The bright dot in the left lung is a nodule of 8 mm; seen from the feet it is on the right.

![The table with the patient in the ring](../images/lab/pet-3d.png)

`pet-quality.yaml` does the same with six balls of known activity, to check the image itself.

While the pairs and the image are calculated, the simulated time stands still for up to some minutes. Switches that you move meanwhile act when it goes on.

## Break it

| Control | What you see |
|---|---|
| Module without signal | the controller leaves it out and goes on. With more than one it would stop the scan |
| Clock of module 5 is off | "a module's clock is wrong": its pairs would be lost |
| Cooling water | up to a few degrees more, the controller raises the detectors' voltage, and the counts stay. Too warm, it stops |
| Cooling water flows | off: the detectors warm up until the controller stops the scan |
| Brake of the travel holds | off: the table slides, and counting stops before it has gone 1 mm |
| Tabletop hangs lower in the PET | the colours lie lower than the body. No controller notices |
| Patient has moved to the right | the same to the side, and the edge of the lung is wrong, because the map no longer fits the body |
| Open the door | everything stops. Close it, press **Reset**, start again |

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

![The image quality phantom: four hot balls, two cold ones, and the lung in the middle](../images/lab/pet-quality.png)

The pairs of the image are drawn by a fast model; the Verilog sees 1 ms of every 10 ms, and a test shows that both find the same pairs. Breathing, the heartbeat and the decay during the scan are not modelled.

[All guards, wiring, file formats and limits](https://github.com/xsession/embeddyn/tree/main/examples/mechatronics/projects/pet-scan).
The other scanners: [CT scanner](ct.md), [Medical scanner](scanner.md) (gamma cameras), [SPECT/CT scanner](spect-ct.md), [Patient table](patient-table.md).
