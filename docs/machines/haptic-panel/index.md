# The haptic panel

A flat panel whose surface rises where the firmware wants it: keys that can be felt, waves, letters. Under a soft film lie 64 electroosmotic pumps,
which move liquid with a voltage and have no moving parts. The idea is that of
[Flat Panel Haptics](https://www.figlab.com/research/2023/flat-panel-haptics) (Future Interfaces Group, Carnegie Mellon University, CHI 2023).

![A wave runs over the panel under a finger: orange cells stand out, blue ones are sucked in](img/wave.png)

## Try it

1. In [Design](../../lab/design.md), press **＋ Add component…**, choose **System** and **Haptic panel with its firmware**.
2. Press **Add to the schematic**, open the **3-D view** and press **▶ Run**.
3. A finger presses the key in the middle. The serial monitor tells each press and its force.

| Slider | What it does |
|---|---|
| **shape** | 0 flat, 1 a wave, 2 a key, 3 the letters C and M |
| **auto** | 1: the finger goes down and up by itself. 0: **press** moves it |
| **side** | moves the finger left and right |

The key gives way at 1.5 N and comes back when the finger leaves: the program reads the force and drives the cells the other way.

## Use it in a machine of your own

In the mechanism editor, **What it makes › ＋ Work**, and choose *pumps under a film, felt by a finger*. Its pins:

| Pin | Meaning |
|---|---|
| `pad_row0`, `pad_row1`, … | a row of up to eight cells in one number, four bits a cell, -7 to 7. This is what firmware writes to driver chips |
| `pad_volts` | the supply of the pumps |
| `pad_force` | what the finger feels (N). Wire it to the finger's `_push`, and the cells push it back |
| `pad_top`, `pad_pressure`, `pad_power` | the highest cell (mm), the highest pressure (kPa), the electric power (W) |

The firmware is in `examples/mechatronics/haptics/panel-f405`. Change `main.c` and run `make` there.

## How it is worked out

- **Pump:** the flow falls in a straight line with the pressure, and both follow the voltage. Without a voltage the liquid runs back, so a shape is
  only held while it is driven.
- **Film:** a round plate, held at its rim, that bends and then stretches (Roark's formula).
- **Finger:** a soft ball that presses on the cells it reaches.

## Where the numbers come from

| Number | Source |
|---|---|
| pumps 1.5 mm thick, ±50 kPa, their whole volume in 1 s | the authors' page |
| 10 mW for each cell | the group's later work, Fluid Reality (2023) |
| cells of 5 mm, 7 mm apart; film of 0.15 mm, 0.5 MPa; 300 V; how soft a finger is | **assumed**: that page does not say. Measure yours and set them |

One check that was not put in: 50 kPa on a cell of 5 mm is 0.98 N, and the authors report features that hold just under 1 N.

## What it does not do

- No bubbles or heat in the pumps, and no wear.
- Neighbouring cells do not share liquid.
- The high-voltage driver chips are not emulated: the rows are read from the memory of the microcontroller.
