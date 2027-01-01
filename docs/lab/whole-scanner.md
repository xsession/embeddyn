# CT, PET and SPECT in one machine

One patient lies on one table and goes through three scanners. The CT takes the shape of the body, the PET and the SPECT show what two tracers do in it, and all
three images fit over each other. Seven emulated chips and the Verilog of two FPGAs run the machine.

| | |
|---|---|
| **Examples** | **Open ▾ › Complete projects**: `whole-scanner-patient.yaml`, `whole-scanner-alignment.yaml` |
| **Needs** | Renode and about 6 GB of free memory; no graphics card. With Verilator the FPGAs' Verilog runs, without it the same rules in Python |
| **Files** | `~/.local/share/embeddyn/scans`: a folder for each scanner, and one for the study with its DICOM files |

!!! warning "Simulated images"
    They are for testing machines, firmware and image calculation. They are not for diagnosis.

![A drawn chest in three cuts: CT in grey, both tracers over it in colour](../images/lab/whole-scanner-viewer.png)

## Scan

1. Open `whole-scanner-patient.yaml` and press **Run**. The scan starts by itself.
2. Press **3-D view** to see the table go from ring to ring, and the gamma cameras close in on the body.
3. **Coordinator** says what happens: CT, heads out, PET, heads in, SPECT, heads back, images.
4. **The three images** comes at the end. On our computer the scan takes 15 to 30 minutes, the emulated chips most of it.

![The table in the PET ring, between the CT and the gamma cameras](../images/lab/whole-scanner-3d.png)

While counts and images are calculated, the simulated time stands still for up to some minutes. Switches that you move meanwhile act when it goes on.

## Look at the images

The scan viewer shows three cuts through one place of the body, marked by a cross.

| | |
|---|---|
| Click, or drag | sets the cross; the two other cuts follow |
| Wheel | goes through the body, across the cut that the mouse is on |
| Arrow keys, Page up, Page down | the same without a mouse, after a click |
| **PET**, **SPECT**, **PET + SPECT**, **CT alone** | what is laid over the CT. PET is red to yellow, SPECT is blue |
| **soft tissue**, **lung**, **bone** | which CT numbers go from black to white |
| The slider | how strong the colours are |
| The line below | the CT number and both activities at the cross, or under the mouse |
| **DICOM** | downloads all three images for any other viewer (.zip) |
| ⛶ | makes the viewer large |

The patient's right hand is on the left, as in every radiology viewer. In the front wall of the heart the SPECT shows less: blood is missing there. In the left lung the PET shows a nodule of 8 mm.

The viewer is also in the parts list under **Instruments**: wire it to the `study` of the block `images`.

## Align the scanners

No scanner is mounted exactly where the drawing says. `whole-scanner-alignment.yaml` scans three capsules that all three see, and the coordinator finds how far the PET and the SPECT are off the CT.
It prints both tables. Put them into the patient's project as `set.pet_align_…` and `set.spect_align_…`; there they are already.

Without tables the coordinator refuses to scan a patient.

## Break it

| Control | What you see |
|---|---|
| PET, SPECT: tabletop hangs lower | that image lies lower than the body. No controller notices |
| PET, SPECT: patient moved to the right | that image lies to the side |
| A capsule has slid before the SPECT | the alignment does not fit: both old tables stay |
| Patient on the table | change it after the CT: the coordinator stops, because it reckoned the table's bend from the load |
| Head A runs inwards | stopped before it touches the body |
| Module without signal, Clock of module 5, Cooling water | faults of the [PET](pet.md) |
| After the CT | 1 only the PET, 2 only the SPECT, 3 both |
| Open the door | everything stops. Close it, press **Reset**, start again |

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

## DICOM

The three series have one study and one frame of reference, so a viewer can lay them over each other. The word SIMULATED is in the patient's name and in the pixels.

ImageMagick, a program that shares no code with the Lab, opens all three and reads the places of CT and PET as they should be. A radiology viewer has **not** tried them, and the direction of the SPECT's slices
rests on a reading of the standard that leaves room: if a viewer swaps head and feet there, please report it.

## What is not simulated

- The two tracers do not disturb each other. In a real machine the PET tracer's strong photons go through the cameras' lead and darken the SPECT image.
- Breathing, the heartbeat, decay between the scans, and scattered photons in CT and SPECT.
- The chips hear each other through their memory, not through a real CAN bus.

[All guards, wiring, file formats and limits](https://github.com/xsession/embeddyn/tree/main/examples/mechatronics/projects/whole-scanner).
The scanners one by one: [CT scanner](ct.md), [PET scanner](pet.md), [Medical scanner](scanner.md) (gamma cameras), [SPECT/CT scanner](spect-ct.md), [Patient table](patient-table.md).
