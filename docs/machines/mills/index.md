# One part on three mills

A valve body with a dome, four slanted ports, two side pockets, a bore and a groove all round. It is milled from a block of 40 x 40 x 48 mm on a
machine of **three**, of **four** and of **five** axes. Real [grblHAL](https://github.com/grblHAL) (GPL-3.0) steers all three, on an emulated
STM32F446.

![The 5-axis mill at work: on the trunnion the upper part of the valve body is nearly done, and the camera shows what still has to go](img/five-axis.png)

## What the axes are good for

| | 3 axes | 4 axes | 5 axes |
|---|---|---|---|
| The table | stands still | turns about x (A) | tilts about x (A) and turns (C) |
| Clampings of the part | **7** | **2** | **1** |
| Job time, without the hands of the operator | 165 s | 159 s | 153 s |
| Still too much at the end, mm³ of 33 649 | 0.3 | 0.0 | 0.02 |
| Cut away wrongly, mm³ | 0 | 0 | 0 |
| Collisions of shank and holder | 0 | 0 | 0 |

Measured in runs with the firmware; the times are read to about 6 s. All three make the same part. The difference is the seven clampings: each costs minutes on a real machine,
and each can be a little off.

![The 4-axis mill: the block on the turning head, and the drag chains with the cables](img/four-axis.png)

![The finished valve body on the table of the 5-axis mill: grey-blue all over, no red](img/finished.png)

## Try it

1. Build the firmware once. For three axes `make -C examples/mechatronics/milling/grblhal GRBLHAL=<your checkout of grblHAL/STM32F4xx>`, for four and
   five the same with `grblhal-axes`.
2. **＋ Add component… › System**, choose **3-**, **4-** or **5-axis mill with grblHAL**, **Add to the schematic**.
3. Set **duration** to 170 s, press **3-D view**, then **Run**.
4. It homes, takes the first tool, and mills. The camera **part** and the 3-D view show the same block:

| Colour | Meaning |
|---|---|
| straw | has to go yet |
| grey-blue | as wanted, within 0.25 mm |
| red | cut away wrongly |

!!! note "It takes a while"
    A second of the machine takes the computer five to seven, so a job is ready after 13 to 20 minutes. To check the programs without firmware, in a few
    minutes:
    `PYTHONPATH=. python examples/mechatronics/milling/valve-body/make.py check`

**The operator** who changes tools and clamps the part anew is played by the sender of the G-code: at `M0 (tool 2)` and `M0 (clamping 3)` it waits until the
machine stands, changes, and goes on.

## What it measures

| Pin of the machine | What it says |
|---|---|
| `part_removed` | material cut away, mm³ |
| `part_left` | what is still too much, mm³ |
| `part_gouge` | what was cut away wrongly, mm³ |
| `part_load` | power at the cutter, W |
| `part_crash` | way that a shank, a holder or a tool that stands still went through something, mm |

## Heat, coolant and chips

Say in the mechanism editor which **material** the block is of, and the Lab works out what the cut does to the part, to the tool and to the machine.
The mills here have a value `material`: 1 foam, **2 POM**, 3 aluminium 6061, 4 brass, 5 grey cast iron, 6 steel C45, 7 stainless 304, 8 titanium.

- **Force and power** from the thickness of the chip (Kienzle), and from the force how far the tool bends.
- **Heat:** how much goes into part, tool and chip, how hot the edge gets, how the part warms through, cools, and grows.
- **Coolant** comes out of the nozzle in droplets that fly, hit the part or the clamps, run down as a film and take the heat to the tank. Choose
  emulsion, cutting oil, oil mist, an air jet or a **suction hose**. The program switches it with `M8` and `M9`.
- **Chips** leave the edge at the speed of the cut. They fly, bounce, slide, lie in pockets, are washed or blown away, or get cut a second time.

Press **Heat** in the 3-D view for the temperature of the part, with its scale.

![Aluminium on the 5-axis mill: the place under the tool is at 51 °C, the rest still at 22, and droplets of emulsion run off](img/heat.png)

| Pin of the machine | What it says |
|---|---|
| `part_coolant` | in: above 0.5 the coolant runs |
| `part_force`, `part_bend` | force at the cutter in N, and how far the tool bends, mm |
| `part_edge`, `part_hottest`, `part_warm` | °C at the edge, at the hottest place of the part, and on average |
| `part_grown` | how much the part grows by its heat, µm |
| `part_wear` | how much of the life of a tool is used, % |
| `part_tank` | °C of the coolant in its tank |
| `part_flute` | how full of chips the flutes are, % |
| `part_piled`, `part_recut` | loose chips on the part, and chips cut twice, mm³ |

### Where chips clog

The same three-axis job, cut dry in two materials, and in foam with a suction hose:

| | Foam, dry | Foam, suction | Cast iron, dry |
|---|---|---|---|
| Where the chips end | all on the part and the table | 99 % in the hose | 81 % beyond the table |
| Cut a second time | 16 % | under 1 % | 4 % |
| What to watch | dust in guides, fan and lungs; pockets | corners | grinding paste on the guides |

![Foam cut dry: light blue crumbs lie on the edges of the block and all round its foot](img/chips.png)

What the Lab looks at: the **flutes** of the tool, the **edge** (does it smear and weld on), **holes, pockets and corners** of the part, the **sieve,
pump and nozzle**, the **drain** of the pan (long curls knot together), and the **guides**.

## Fit the program to the material

Click the machine and press **Optimize the job…**. Choose material, coolant and what the spindle can give. The Lab

1. reads the G-code and cuts it out once to know what each millimetre takes away,
2. sets the speed of each tool and the feed of each piece, so that chip, tooth, power, bending, edge and flutes stay within their limits,
3. tries the **old and the new** program with heat, coolant and chips, and shows them side by side with what can clog.

![The window with the old and the new program side by side](img/optimize.png)

**Use the new program** saves it in the folder `jobs` beside your project and lets the controller send it in the next run. The old file stays as it is.

The way of the tool is never changed. Results for the valve body, on a spindle of 500 W:

| Job | As it was | New | What changes |
|---|---|---|---|
| 3 axes, foam, suction | 168 s | **128 s** | faster everywhere; the machine is the limit |
| 3 axes, POM, dry | 168 s | **162 s** | power 334 instead of 551 W, the tool bends 0.10 instead of 0.20 mm |
| 4 axes, aluminium, emulsion | 161 s | 368 s | power 795 instead of 3125 W, bending 0.25 instead of 1.14 mm |
| 3 axes, cast iron, layers of 3 mm, dry | 205 s | 48 min | power 332 instead of 4065 W |
| 3 axes, steel, layers of 3 mm, emulsion | 205 s | 43 min | power 401 instead of 6059 W, edge 831 instead of 1188 °C; the tool still bends too much in 13 places |
| 3 axes, steel, layers of 1 mm, emulsion | 336 s | 64 min | the same: up to 0.15 mm in the pocket and the bores |

In metal the new program is **slower**, because the old one cannot be done: it asks the spindle for six to eight times its power. What does not fit
even with the thinnest chip is named with its line, here the layers of 7 mm in aluminium. Make those layers thinner in your CAM program.

**Steel** is too much for this mill and this program. The pocket and the bores are cut in steps of 3 to 3.5 mm of their
own, with a tool of 6 mm that sticks out 45 mm. Take a shorter or thicker tool there, or smaller steps. The long curls gather
over the drain of the pan: empty it in between. Heat and power of steel were replayed in cells of 1 mm, not 0.5 mm, and only for layers of 3 mm; no run with
the firmware was made in steel.

The optimizer replays a program without the controller. In a run with the real firmware short peaks can be higher: the aluminium job on five axes took up to
1160 W for a moment. It was still milled to the end without a wrong cut.

The same in a terminal:

```bash
embeddyn mechatronics gcode-optimize mill.yaml --material aluminium --coolant emulsion -o new.gcode
```

## Your own part

In the [mechanism editor](../../lab/builder.md#the-mechanism-editor), **What it makes › a milling cutter, from all sides** has the block, the shape you want
(boxes, balls, cylinders, slots, grooves, added and cut), the tools, and for each clamping how the part lies and what holds it. Your G-code goes into the
line `$job?=…` of `examples/mechatronics/milling/valve-body/controller-5axis.resc`.

## How the tip stays on its way

When the table of the 5-axis machine turns, the part moves away under the tool. grblHAL corrects that itself (*RTCP*): it knows where the turning axes cross
(`$640`–`$646`), the program switches it on with `M851` and off with `M850`, and gives only places on the part.

```mermaid
flowchart LR
  P[Paths on the part] --> G[G-code for 3, 4 or 5 axes]
  G -- "line by line" --> F[grblHAL on an STM32F446<br/>in Renode]
  F -- "step pulses: x, y, z, A, C" --> M[Gantry, spindle, table<br/>MuJoCo]
  M -- "end switches" --> F
  M -- "tool seen from the part" --> C[Block in cells of 0.5 mm]
  C --> V[too much, as wanted, wrong]
```

## What to know about it

- **The machines are no product.** Sizes, weights and motors are of the kind of a strong desktop mill.
- **The motors** are position drives with a delay of 6 ms, the same on all axes. They do not lose steps.
- **The cutter** bends in the numbers, not in the shape of the part. It does not chatter or break, and the block is not pushed out of its clamps.
- **Cells of 0.5 mm:** what is smaller than about 0.25 mm is not seen.
- **Heat** is worked out in cells of about 2 mm. The hottest place of the part is a mean over such a cell; the thin skin under the edge is hotter.
- **Coolant and chips** are parcels that do not push each other. Good to see where they go and where they stay, not to the last gram.
- **Numbers of the materials:** cutting forces of steel, stainless, brass and cast iron follow a
  [table of ISCAR](https://www.iscar.com/lms/wp-content/uploads/2021/04/Materials-group.pdf). POM is fitted to
  [16 measured forces](https://journals.pan.pl/Content/130026/PDF/AME_2024_149184.pdf), within 9 %. Aluminium is a published value, corrected for the sharp edge of a
  cutter for aluminium. How loosely aluminium and iron chips lie comes from tables of [loose goods](https://plan4-engineering.de/en/bulk-material-table/) and
  [chip shapes](https://www.chemie.de/lexikon/Span.html).
  The cutting force of **foam**, the heat between POM and the tool, the length of the chips and how they stick are **estimates**. Try a new job on a spare block first.
- **The optimizer** sets one speed for each tool. It reads G0 to G3, G20/21, G90/91 and tool changes; cycles (G81) and radius compensation (G41) it refuses.
- **RTCP** is a plugin that its author calls experimental. One line of it is corrected here, in a copy, so that it builds with today's grblHAL.
- **The turning axes have no end switches.** They stand at 0 when the machine is switched on.

!!! danger "Not a safety check"
    A job that runs cleanly here can still break a tool or hurt someone on a real machine: clamps, tool lengths and materials are yours to check.
