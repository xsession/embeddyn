# CT scanner

A complete CT scan as a digital twin: a rotor turns twice a second, a table carries a chest through it, and the image is calculated from what the
controllers *report*. Four emulated chips do the work. The Verilog of an FPGA has the last word on whether there are X-rays.

| | |
|---|---|
| **Example** | **Open ▾ › Complete projects**: `ct-scan.yaml` |
| **Needs** | Renode; no graphics card. With Verilator the FPGA's Verilog runs, without it the same rules in Python |
| **Files** | `~/.local/share/embeddyn/scans`, a folder for each run |

!!! warning "Simulated images"
    They are for testing machines, firmware and image calculation. They are not for diagnosis.

![A drawn chest with heart, lungs, ribs and spine: a slice in two windows, and two cuts along the body](../images/lab/ct-chest.png)

## Scan

1. Open `ct-scan.yaml` and press **Run**. The first scan starts by itself.
2. Press **3-D view** to see rotor and table move.
3. **What the detector sees** fills while the X-rays are on. The **Image** follows when they are off. This takes about 3 minutes; ⛶ on its card makes it large.
4. Set voltage, current, turns, pitch, begin and length, and press **Start a scan**. Pitch 0 lets the table stand.

![Rotor with tube, detector and generator tanks, and the patient on the table](../images/lab/ct-3d.png)

## Break it

| Control | What you see |
|---|---|
| Open the door | the X-rays end at once, the rotor brakes, the table stops. Close it, press **Reset**, start again |
| Encoder loses counts | the FPGA notices that the place is wrong and switches off |
| Arc in the tube | the voltage is back after a millisecond; the scan goes on and three views are filled from their neighbours |
| One weak channel | a ring in the image |
| Error of the voltage | nothing complains, but water is no longer 0 HU |

![The same chest with one weak channel: a ring around the middle](../images/lab/ct-ring.png)

## Why it is safe

X-rays need all of these at the same moment: rotor at speed, encoder in step, table as planned, door and emergency stop closed, data link alive, generator
ready. One that fails takes the voltage away in hardware, and only **Reset** brings it back. A timer of its own ends the exposure at 110 % of its planned
length if the count of views is wrong.

20 guards in both controllers and the FPGA are each tried with and without it: a trial counts only if harm appears when the guard is off. Run them
yourself in a few seconds:

```bash
python examples/mechatronics/projects/ct-scan/bench.py
```

## Is the image right?

| | Allowed | Measured |
|---|---|---|
| water | 0 ± 7 HU | within 1.2 HU |
| noise | falls with the root of the dose | within 2 % of that, 12.5 to 200 mAs |
| ring of a weak channel | at 42.0 mm | 42.5 mm |
| resolution at 2 % contrast, filter `sharp` | 15.9 lp/cm ± 10 % | 15.2 lp/cm |

How it compares with a real scanner: [Is the CT realistic?](ct-phantom.md). Scattered X-rays and a moving patient are not modelled.

[All guards, file formats, sources and limits](https://github.com/xsession/embeddyn/tree/main/examples/mechatronics/projects/ct-scan).
The table is explained in [Patient table](patient-table.md), the other camera of such a scanner in [Medical scanner](scanner.md).
