# 3-D printing slicer

Lay models on the plate of a 3-D printer, slice them with OrcaSlicer, look at every layer, and send the result to the printer.

| | |
|---|---|
| **Open it** | the **Slicer** button in the **HW** group of the activity bar |
| **Needs** | the module *3-D printing* of [Settings](settings.md). [OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer) is downloaded the first time you open the tab |
| **Printers** | the more than 1,200 printer profiles that come with OrcaSlicer |
| **Also** | `embeddyn mechatronics slice` |

![Three bodies on the plate](../images/lab/slicer.png)

OrcaSlicer does the slicing, as a program of its own without its window. The page around it belongs to the Lab.

## Your first print

1. Choose maker, model and nozzle of your printer at the right, then the print profile and the filament.
2. Press **Add model…**, or drop files on the plate: STL, 3MF, OBJ, AMF, STEP or SolidCraft. **Add body…** makes a simple one.
3. Press **Slice**.
4. Look through the layers with the slider at the right of the picture.
5. Press **Save the G-code**, or **Send to a printer…**.

## On the plate

Drag an object to move it, and the empty space around it to turn the view. The right or middle button shifts the view, the wheel zooms.

| Tool | What it does |
|---|---|
| **Move, turn, scale** | by the handles in the picture or by numbers at the left |
| **Lay on a face** | click the face that shall lie on the plate |
| **Cut** | divides the object across X, Y or Z |
| **Supports, seam, filament** | paint where supports must or must not be, where the seam goes, and which filament a surface has |

**Upright** finds a position that needs few supports. **Arrange** lays all objects side by side. **Take apart** divides a file with several bodies.

Settings can also hold for a part of the print only:

- **Settings of this object only** changes them for one object.
- **Other settings here** puts a body into the object, inside which other settings hold, such as a full core around a screw.
  **Supports here**, **No supports here** and **Cut out** work the same way.
- **Add heights** changes them between two heights, such as thinner layers in a round top.

## Settings

All settings of OrcaSlicer are there, by page, with a search. Changed ones are orange, and the arrow beside them brings the old value back.
**Keep as my own…** saves the changes under a name.

Settings that start other programs on this computer, such as post-processing scripts, are left out, also when a file from somebody else has them.

## The layers

![Half of the layers, coloured by what they are](../images/lab/slicer-layers.png)

The colours show what a line is, or its speed, width, height, flow, fan or filament. The bars show how long each layer takes.

At the layer you look at, the print can **pause** (to put in a nut), **change the colour** by hand, or run **G-code** of your own. Slice again to get it into the file.
The Lab uses a pause command that fits the printer's firmware if its profile has none. If nothing is printed at that height, a warning says so after slicing.

## Send it to the printer

Under **Printer**, add the printer with its address and, if it wants one, its key:

| Runs | Key |
|---|---|
| Klipper with Moonraker (Mainsail, Fluidd) | only if Moonraker asks for one |
| OctoPrint | from its settings |
| PrusaLink | from the printer's menu |

Then you see its state and temperatures, can send the file, print it, pause and stop. Before a print starts, the Lab names the printer and the
filament that the G-code was made for. Look that the plate is free: the Lab cannot see it.

Printers of Bambu Lab are not reached over the network: save the G-code and use their own program.

## Plates

**Save** writes a 3MF project that OrcaSlicer opens too, with the positions, settings and painting. Plates lie in `~/.local/share/embeddyn/print`;
`EMBEDDYN_PRINT_DIR` names another folder.

## From the command line

```bash
embeddyn mechatronics slice --printer "voron 2.4"                                  # which printers are called so
embeddyn mechatronics slice part.stl --printer "Creality Ender-3 V2 0.4 nozzle" --set sparse_infill_density=30% -o part.gcode
embeddyn mechatronics slice plate.3mf -o plate.gcode                               # a plate saved by the Lab
```

Add `--setup` on a computer that has no OrcaSlicer yet.

## What has been tried, and what not

- A box was sliced for each of the 1,248 printer profiles. OrcaSlicer refuses six of them: Cubicon xCeler-I, Mini and Plus; LONGER LK10 and
  LK10 Plus with the 0.2 mm nozzle; Snapmaker U1 with 0.4 and 0.6 mm nozzles.
- Sending was tried with a pretended printer only, not with a real one.
- The download was tried on Linux, not on Windows or macOS.

## Licence

OrcaSlicer is free software under the AGPL-3.0. embeddyn does not contain it: it downloads the unchanged program from its makers and starts it as a separate one.
