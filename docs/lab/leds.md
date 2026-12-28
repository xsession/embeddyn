# LEDs

Make a light show for an addressable LED strip, ring or matrix, and write it as firmware.

| | |
|---|---|
| **Open it** | the **LEDs** button of the activity bar (no keyboard shortcut) |
| **Needs** | nothing: the effects run in the browser. To watch firmware drive a chain, a Renode build with the Arduino support (`RENODE_BIN`) |
| **Works on** | the chain parts of the open project (NeoPixel and DotStar parts), any chain part of the catalog, or a chain of your own. Presets and playlists are kept in `leds/leds.json` of the Lab's data folder, shared by all projects. A matrix part's wiring and build are saved in the part's settings |

![The LEDs workspace: an effect, its palette and the chain live](../images/lab-leds.png)

This is a workspace of the Lab itself, not a frame around another tool. It is a controller for chains of WS2812,
SK6812 and APA102 LEDs, the kind a hobby or product board drives.

## When to use it

- You want to try effects and colours on a ring or matrix before you write any firmware.
- You need to know how much current a show draws, and what a current limit does to it.
- You want the show as an Arduino sketch or as a table of frames for your own firmware.
- The firmware already drives a chain and you want to see what it sends.
- You build a wall of matrix panels and must get the wiring order right.

## Your first five minutes

The example is `examples/mechatronics/neopixel-ring-uno.yaml`: a 16-LED NeoPixel ring on D6 of an Arduino Uno.

1. Start the Lab on it: `embeddyn lab examples/mechatronics/neopixel-ring-uno.yaml`.
2. Click **LEDs**. **Chain** already offers the ring of the schematic. The LEDs are drawn where they sit on the
   part, so the ring is a circle.
3. Pick an effect in the **Effect** list, for example the comet. The ring animates. The line under it tells you
   the number of LEDs, the frame rate and the current at 5 V.
4. Change the **Palette** and the three **Colours**. Move **Speed** and **Intensity**: 128 is an effect's natural
   pace.
5. Press **Split** under **Segments**. The chain is now two segments, and each can have its own effect.
6. Type a name under **Presets** and press **Save**. The show is kept.
7. Press **Run**, then set **Show** to *The run's frames*. You now see what the Uno's firmware sends to the ring,
   not the effect you made. The example's sketch was exported from this workspace.

## What is on the screen

| Area | What it does |
|---|---|
| **Chain** | which chain to light: one on the schematic, a catalog part, or a strip, ring or matrix of your own |
| **Show** | *Effects* made here, or *The run's frames*: what the emulated firmware sent in the latest run |
| ⏻ and ☀ | light on or off, and the master brightness |
| **Export…** | writes the show, or a playlist, as an Arduino sketch or a C header of frames |
| **Segments** | runs of LEDs with an effect each. **Split** cuts the selected one in two, **Remove** gives its LEDs to its neighbour |
| **Effect**, **Palette**, **Colours** | what the selected segment shows; *reverse* and *mirror* turn it round |
| **Power** | *mA per channel* for the estimate, and a *Limit mA* that dims the whole chain to stay under it |
| **Presets** | the show of the chain under a name |
| **Playlists** | presets played one after another; **New** makes one |
| **Matrix** (matrix only) | how the data line runs: panel size, panels, *Data in*, *Runs*, *Zigzag*, *Data out* |
| **Build** (matrix only) | the mechanics of one module: pitch, capacitors, diffuser, grid walls, joints. **Module .scad** saves it as an OpenSCAD file |
| the preview | the chain, with the data line from **DATA IN** to **DATA OUT** on a matrix |

## Trying effects, with pictures

![Three effects on the ring of the Arduino example](../images/lab/leds-effects.gif)

Effects marked ◫ in the list are made for a matrix and need rows and columns; the others run along the chain.
The line under the preview gives the number of LEDs, the frames a second and the current at 5 V. The current
follows the picture, so a white frame shows the worst case.

## How it connects to the rest

- **To the 3-D view.** While a chain of the schematic is shown with effects, the 3-D view of
  [Design](design.md) lights that part with the same colours.
- **To firmware.** **Export…** writes an Arduino sketch (Adafruit NeoPixel, Adafruit DotStar or FastLED) or a C
  header with the frame table. The colours are stored in flash with the brightness and the current limit applied,
  so the board shows what the preview showed.
- **From firmware.** *The run's frames* reads the `frame` pin of the chain part. Wire it to the frame signal of
  the board's chain model, and add a `frame` display to the project. The guide shows both lines.
- **To the workshop.** **Module .scad** gives `grid()` to print and `diffuser()` to cut.

## Go deeper

- Guide: [Light shows on addressable LEDs](../guides/leds.md), task by task with pictures.
- [LEDs workspace](../reference/lab.md#leds-workspace) in the Lab reference: every field, the effects, the export
  limits and the API.
- [Build: capacitors, diffuser and joints](../reference/lab.md#build-capacitors-diffuser-and-joints): the module's
  fields and checks.
- [Arduino bench](../reference/lab.md#arduino-bench): where the chain parts come from.
