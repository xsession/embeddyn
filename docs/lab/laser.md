# Laser cutter and engraver

Draw or open what a laser cuts and engraves, look at the way the head takes and how long it needs, save the G-code or run the machine from here.

| | |
|---|---|
| **Open it** | the **Laser** button in the **HW** group of the activity bar |
| **Needs** | the module *Laser cutter and engraver* of [Settings](settings.md); no other program |
| **Machines** | controllers with GRBL 1.1, grblHAL or FluidNC over USB or the network. For Marlin and Smoothieware it writes G-code files |
| **Also** | `embeddyn mechatronics laser` |

![A tag with text and two plates on three layers](../images/lab/laser.png)

!!! danger "A laser burns eyes and houses"
    Start a job only with the lid closed or the right goggles on, the exhaust running and somebody beside the machine. The Lab asks for this
    before each job. **Stop** in the Lab goes through the computer, its cable and the controller: the machine's own emergency stop comes first.
    Never cut PVC or vinyl: it gives off chlorine.

## Your first piece

1. Open **Sheet and machine** at the right and enter the size of your machine, its controller and **S of full power** (the value of `$30`).
2. Press the **Cut** layer below the drawing, choose the rectangle at the left, and draw. Or type `REC 20,20 @120,70 8` and press Enter: a
   plate of 120 × 70 mm with round corners of 8 mm.
3. Press **Engrave**, then the letter tool, and click where the text begins.
4. Press **Test card…**, burn the card on a rest of your material, and enter the speed and power of its best field in the layer.
5. Press **Preview**. Move the slider, or play, to see in which order it is done.
6. Press **Save the G-code**, or open **Machine**, connect, press **Frame** to see where it will lie, and **Start**.

The speeds and powers in a new drawing are only a start. They are not measured on your machine.

## Draw

| Tool | What it does |
|---|---|
| **Choose** | move, size, turn; **Shift** adds, a frame drawn to the left takes all it touches |
| **Nodes** | drag points and their handles; a double-click on a line makes a new one |
| **Lines, free hand** | straight and curved lines, closed by a click on the first point |
| **Shapes** | rectangle, ellipse, polygon, star, slot. Their measures stay changeable under **Shape** |
| **Text** | fonts of the computer, or letters of a single line, which are fast to engrave; also bent along a circle |
| **Measure** | a length and its angle |
| **Tabs** | bridges that keep a part in the sheet |
| **Ready things…** | boxes with finger joints, tags, signs, gears, rulers, puzzles, QR codes and more, made to your measures |

**Shape** lines up, spreads, flips, copies in a grid or around a point, welds, subtracts, intersects and offsets. **Lay out…** puts the parts
close together on the sheet; what lies inside a part goes with it.

The line below the drawing takes commands. `20,30` is a point, `@50,10` goes on from the last one, and `@40<30` goes 40 mm at 30°.
**Commands** lists them all.

## Open and save

| | |
|---|---|
| **Import…** | SVG, DXF, LightBurn (`.lbrn`, `.lbrn2`), PDF, pictures, G-code |
| **Export…** | G-code, SVG, DXF, LightBurn, PDF |

Colours in the file become layers. What the Lab cannot read is named after the import, not left out silently. DWG files are not read: save them as DXF.

## Layers and their steps

A click on a layer below the drawing chooses it for what you draw next, and moves the chosen shapes to it. Each layer has one or more steps, done one after another:

| What it does | For |
|---|---|
| **Line** | cutting and scoring, with passes, cut width, lead-in, tabs and dashes |
| **Fill** | engraving areas row by row, at any angle, also crosswise |
| **Offset fill** | engraving areas along their outline |
| **Picture** | photographs, as dots or as shades. **As it will be burnt** shows the dots |

Inner lines are cut before outer ones, so that a part does not move before its holes are done. A line that two parts share is cut once.

**Materials…** keeps the settings that worked, by material and thickness. The list begins empty, because numbers of another machine do not hold for yours.

**Test card…** can also find **the cut width**, which is how much the beam takes away: push the squares together, measure the free room, and divide it by their number plus one.

## Checks

**Checks** names what would go wrong: shapes outside the sheet or the machine, open lines on a layer that fills, lines that lie on each other, speeds
above the machine's, and more. The preview shows the first of them too. A click on a line shows the place.

## The preview

![The way of the head, with its jumps](../images/lab/laser-preview.png)

The time counts the acceleration and the slowing down in corners, from the values under **Sheet and machine**. Enter the values of your controller
(`$110`, `$120`, `$11`), or the time will be wrong.

## Run the machine

Choose where the machine is: a serial port, an address in the network such as `192.168.1.30:23`, or **a pretended machine** to try everything without a laser.

- **Home**, **Unlock**, the arrows and **Set zero here** move the head and set where the job begins.
- **Frame** drives around the job with the laser off, or with weak light to see where it goes: goggles on.
- **Speed** and **Power** change a running job in steps of ten percent.
- **Pause** stops the head and turns the beam off; **Go on** continues. **Stop** ends the job and locks the controller: unlock and home it again.

When the Lab ends, a running job is stopped.

## From the command line

```bash
embeddyn mechatronics laser part.svg                                     # what is wrong with it, how long it takes
embeddyn mechatronics laser part.dxf --speed 8 --power 80 -o part.nc     # its G-code
embeddyn mechatronics laser part.lbrn2 -o part.svg                       # another kind of file
```

## What has been tried, and what not

The G-code was run on the pretended machine and on real grblHAL firmware in the emulator. No real laser was driven yet, so begin with low power and your hand at the emergency stop.
LightBurn files are written by what is known of the format; they were not opened in LightBurn itself. Ruida controllers and galvo lasers are not supported.

## Where things are

Drawings lie in `~/.local/share/embeddyn/laser` as `<name>.laser.json`, with the materials beside them. `EMBEDDYN_LASER_DIR` names another folder.
