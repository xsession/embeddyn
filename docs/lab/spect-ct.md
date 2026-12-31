# SPECT/CT scanner

One patient, one table, two scanners. A CT takes the body's shape, the table carries it on to two gamma cameras, and the CT tells how much the body
weakened the photons. Six emulated chips and the Verilog of one FPGA do the work.

| | |
|---|---|
| **Examples** | **Open ▾ › Complete projects**: `spect-ct-patient.yaml`, `spect-ct-alignment.yaml` |
| **Needs** | Renode; no graphics card. With Verilator the FPGA's Verilog runs, without it the same rules in Python |
| **Files** | `~/.local/share/embeddyn/scans`, two folders for each run |

!!! warning "Simulated images"
    They are for testing machines, firmware and image calculation. They are not for diagnosis.

![Three cuts through a drawn chest: the CT in grey, the heart's activity over it in colour](../images/lab/spect-ct-fused.png)

## Scan

1. Open `spect-ct-patient.yaml` and press **Run**. The scan starts by itself.
2. Press **3-D view** to see the table go through both scanners and the two heads close in on the body.
3. **Coordinator** says what happens: CT, heads out, table on its way, heads in, SPECT, heads back, images.
4. **CT and SPECT together** comes last, after 10 to 15 minutes; ⛶ on its card makes it large.

![The table with the patient between the CT and the gamma cameras](../images/lab/spect-ct-3d.png)

## Align the two scanners

No two scanners are mounted exactly behind each other. `spect-ct-alignment.yaml` scans three capsules that both of them see. The coordinator finds
how far they are off, and the numbers show on its console:

```text
alignment 1.89 -1.27 0.83 mm, capsules agree within 0.24 mm
```

They last until you press **Stop**. To keep them, write them into the signals `set.align_x`, `set.align_y` and `set.align_z` of `spect-ct-patient.yaml`.

## Break it

| Control | What you see |
|---|---|
| Tabletop hangs lower at the SPECT | the colours lie lower than the heart. No controller notices |
| Patient has moved to the right | a defect in the heart's wall that is not there, because the map no longer fits the body |
| A capsule has slid | "misfit": the capsules do not agree, the old alignment stays |
| Head A runs inwards | the coordinator stops before it touches the body |
| Error of the voltage | nothing complains; the activity is a few percent wrong |
| Open the door | everything stops. Close it, press **Reset**, start again |

## Is the image right?

| | Allowed | Measured |
|---|---|---|
| three capsules, all six chips emulated | 1 mm | 0.14 mm off the truth; they agree within 0.24 mm |
| tabletop hangs 5 mm lower at the SPECT | the image moves by 5 mm | within 0.4 mm |
| even cylinder of 21 cm, corrected with the CT | ±10 % | −5 to +1 % in all rings, 0.986 of its activity |
| the same without the CT | | less than 40 % in the middle |
| attenuation of water from the CT | 0.0153 per mm | 0.0153 |

Scattered photons, breathing and the heartbeat are not modelled.

[All guards, wiring, file formats and limits](https://github.com/xsession/embeddyn/tree/main/examples/mechatronics/projects/spect-ct).
The parts by themselves: [Medical scanner](scanner.md) (the gamma cameras), [CT scanner](ct.md), [Patient table](patient-table.md).
