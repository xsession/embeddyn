# Gears and pulleys

Put gears, racks, planetary sets and belt pulleys together, let them run, and save their files. Or say which speed you have and which one you want:
the Lab finds the teeth.

| | |
|---|---|
| **Open it** | the **Gears** button in the **HW** group of the activity bar |
| **Needs** | the module *Gears and pulleys* of [Settings](settings.md); no other program |
| **Writes** | STL, STEP, DXF, SVG; sends parts to the [Slicer](slicer.md) and the [Laser](laser.md) |
| **Also** | `embeddyn mechatronics gears` |

![A gearbox with two stages that turns 120 rpm into 10 rpm](../images/lab/gears.png)

## Your first drive

1. Press **Find teeth…**. Enter the speed that goes in and the one that comes out, and how much room there is.
2. Click a result. It opens as a drive that you can change; **Undo** brings the one before back.
3. Press **Run**. **0.1 ×** slows fast gears down, **Reverse** turns the other way.
4. Choose a part in the list or in the picture, and set its bore, hub and screws at the left.
5. Press **Export…** and save the files, or send the parts to the Slicer.

To build a drive by hand, press **Add…**: the new part is mounted on the chosen one. The first part can be any kind: change **Kind**.

## Parts

| Part | What can be set |
|---|---|
| **Gear** | straight, helical or herringbone teeth; pressure angle, profile shift, head, clearance, rounding at the root, backlash |
| **Ring gear** | teeth inside, its wall, screw holes |
| **Rack** | length by teeth, height, holes from the back, the teeth, the sides or the ends |
| **Planetary gear set** | teeth of sun, planets and ring; which of them is held and which is driven; the profile shifts are worked out |
| **Bevel gear** | angle between the shafts, teeth of the partner, thickness of the back |
| **Timing belt pulley** | 21 belts, flanges, extra room in the grooves for printing |
| **Belt pulley** | round, square, V and flat belts; several grooves, a second diameter, two halves that print without supports, a crowned face |

Gears and pulleys also have a **bore** (round, D, hexagon, motors, servos, bearings), a keyway after DIN 6885, a **hub** with set screws and pockets for
square nuts, **holes** in the face, a **seat for a bearing** with a groove for a circlip, and recesses, ribs or round holes that save material.

## How parts are mounted

| Way | What happens |
|---|---|
| **Tooth in tooth** | the distance follows from the teeth. Module, angles and backlash come from the other gear and cannot be changed here |
| **By a belt** | the belt is drawn and measured. **Fit a whole belt** moves the shafts to the nearest distance at which a belt with a whole number of teeth is tight |
| **On the same shaft** | above or below, with a gap. **Make both in one piece** fills the gap with a round shoulder, or with the smaller teeth, which prints without supports |

One part is the **driver**. Speed and load belong to it; all other speeds, torques and forces follow. Losses are not counted.

If something cannot be made, a yellow bar says why and with which part. The picture keeps the last drive that works, and **Back to the last that works**
returns to it. Until then nothing can be exported.

## Find teeth

| Search | You say | You get |
|---|---|---|
| **Gears** | speeds, and a box or the distance of the shafts | one to three stages of spur gears |
| **Planetary set** | speeds, and the outer diameter or the distance from sun to planet | teeth, number of planets, what is held and what is driven |
| **Timing belt** | speeds, and a box or the distance of the shafts; the width, or the load | pulleys and a belt with a whole number of teeth |
| **Other belts** | speeds, and a box, the distance, or the length of a belt you have | two diameters, and how far the belt goes around the smaller one |

The width by load is a cautious rule of thumb, and only some belts have one. For a drive that matters, use the tables of the belt's maker.

## Look and measure

**3D** turns with the left button, moves with the right one and zooms with the wheel. **2D** shows the sections along the first shaft; parts on other shafts
(bevel gears) are left out there. **Pitch circles**, **Shafts** with their distances, **Box**, **Mesh** and **Inch** are buttons above the picture. The tables
at the right belong to the chosen part; **Copy** takes them as text.

| Key | |
|---|---|
| **Space** | run and pause |
| **F** | all parts in the picture |
| **Del** | delete the chosen part |
| **Ctrl+Z**, **Ctrl+Shift+Z** | undo, redo |
| **Ctrl+S** | save |

## Files

| File | What is in it |
|---|---|
| **STL** | each part flat on the plate; several parts come as a ZIP, equal planets once with their number in the name |
| **STEP** | solids at their real places. Curves are made of short flat faces, which leave the true curve by about 0.01 mm. It is no model with smooth round faces |
| **DXF, SVG** | the sections from the front in millimetres, with the pitch circles apart |

A laser cuts straight down: send it only parts with straight teeth.

## How exact is it?

- The teeth are involutes with the root that a rack-shaped tool cuts, undercut included. Tests check that no tooth cuts into another.
- Bevel gears use the usual stand-in of an unrolled flat gear (Tredgold), not exact spherical teeth.
- The forces come from the torque alone. The Lab does not work out if a tooth or a belt is **strong enough**, and not how long it lasts.
- The Lab warns when gears on parallel shafts run into each other. It does not check racks, bevel gears, shafts and belts for that.

The makers of many belts keep their drawings to themselves. So the grooves are not all equally sure:

| Belts | Where the groove comes from |
|---|---|
| MXL, XL, L, H | the table of ISO 5294 |
| GT2, GT3, GT5, HTD 3M, 5M, 8M | two open sources that agree |
| GT8, GT14, HTD 14M, S2M to S14M, T2.5, T5, T10 | depth and pitch line were compared with one other tool, the flanks are an **estimate**: print a small test piece first |
| V belts Z/O | ISO 4183 |
| V belts 2L, 3L/M | the section of the belt, with the line of pull estimated |

## By command

```bash
embeddyn mechatronics gears --find gearbox --rpm 120 --to 10                                     # teeth for a speed
embeddyn mechatronics gears --find timing --to 40 --want room=distance --want distance=70 -o belt.gears.json
embeddyn mechatronics gears belt.gears.json                                                      # speeds and torques
embeddyn mechatronics gears belt.gears.json -o belt.step                                         # its files: .zip or .stl, .step, .dxf, .svg
```

Drives are saved as `<name>.gears.json` in `~/.local/share/embeddyn/gears`, or in the folder that `EMBEDDYN_GEARS_DIR` names.
