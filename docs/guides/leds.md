# Light shows on addressable LEDs

The Lab's **LEDs** workspace makes light shows for addressable LED chains (WS2812, SK6812, APA102, SK9822): strips,
rings, matrices and large walls of panels. You build a show from effects, palettes and segments and keep it as
presets and playlists. You can design the mechanics of a matrix module, export the show as Arduino firmware, and watch
that firmware drive the chain in Renode. This guide goes through it in that order. Every field is listed in the
[Lab reference](../reference/lab.md#leds-workspace).

Open it from the activity bar (the LEDs icon). The example used throughout is
`examples/mechatronics/neopixel-ring-uno.yaml`: a 16-LED NeoPixel ring on D6 of an Arduino Uno.

```bash
embeddyn lab examples/mechatronics/neopixel-ring-uno.yaml
```

## 1. Pick a chain and an effect

![A comet on the 16-LED ring, Spectrum palette](../images/leds-ring.png)

**Chain** offers three kinds of chain:

- *On the schematic*: the chain parts of the open project (here the ring). Changes to a matrix's wiring and build
  are saved in the part's settings.
- *Catalog parts*: every NeoPixel and DotStar part of the [Arduino bench](../reference/lab.md#arduino-bench), tried
  here only.
- *Strip, ring or matrix of my own*: any size up to 1,024 LEDs.

The LEDs are drawn where they sit on the part, so a ring is a circle and a matrix a grid. Pick an **effect** from the
list (24 of them; the ones marked ◫ use where the LEDs are, as plasma, ripples or a radar sweep do). Then pick a
**palette** and the three **colours**; the dots under the colours are quick picks (shift-click sets colour 2).
**Speed** 128 is the effect's natural pace. **Intensity** is its size, density or trail length. The status line under
the chain says how many LEDs, the frame rate and the current the chain draws: *16 LEDs (ring), WS2812 · on, 60 fps ·
about 43 mA at 5 V · lights ring in the 3-D view*. The ring part in the 3-D view lights with the same colours.

## 2. Segments: several effects on one chain

![The ring split into two segments: a comet on LEDs 0–7, twinkle on 8–15](../images/leds-segments.png)

A show is made of **segments**, runs of LEDs with an effect each. **Split** cuts the selected segment in two (here a
comet on LEDs 0–7 and twinkle on 8–15); **Remove** gives its LEDs back to its neighbour. Click a segment's name to edit
it, type its first and last LED, or switch it off with its check box. *Reverse* runs the effect from the segment's
last LED, and *mirror* plays it on the first half and mirrored on the second. **Opacity** says how much a segment
covers the ones before it, so segments can overlap.

## 3. Power: what the chain draws

**Power** estimates the current from the colours at 5 V: *mA per channel* at full brightness (about 20 mA for a
WS2812B) plus 1 mA per LED at rest. White on all 256 LEDs of a 16 × 16 wall is over 15 A, more than a USB port or a
small supply gives. Set a **Limit** in mA and the whole chain is dimmed to stay under it, as a power-supply limiter or
FastLED's power management does. The status line says when the limit acts. ⏻ and ☀ in the toolbar switch the
show off and set the master brightness.

## 4. Presets and playlists

![Two presets and a playlist that plays them for 10 s each](../images/leds-presets.png)

Type a name under **Presets** and press **Save** to keep the show of the chain (the same name replaces it). Click a
preset to show it again. Under **Playlists**, name one and press **New**. Then **+▶** next to a preset adds it to the
playlist you are editing. Each entry plays for its seconds (1 to 3,600), and *repeat* starts again after the last
one. ▶ plays the playlist on the chain.

Presets and playlists are shared by all projects. They are kept in `leds/leds.json` of the Lab's data folder
(`EMBEDDYN_LOCAL_DATA_DIR`), or in the folder `EMBEDDYN_LEDS_DIR` names.

## 5. Export the show as firmware

![The export dialog: 4 s at 25 frames per second, Adafruit NeoPixel on pin 6](../images/leds-export.png)

**Export…** renders the show, or a playlist, at a frame rate and writes firmware that plays it:

| Write | For |
|---|---|
| Arduino sketch, Adafruit NeoPixel | WS2812 and SK6812 on one data pin |
| Arduino sketch, Adafruit DotStar | APA102 and SK9822, with a clock pin |
| Arduino sketch, FastLED | any of them through FastLED |
| C header (frame table only) | your own firmware: `R, G, B` per LED in chain order, one row per frame |

The frames are stored in flash (`PROGMEM`) with the brightness and the current limit already applied, so the board
shows exactly what the preview showed. The dialog says what it costs: 4 s at 25 frames per second on the 16-LED ring
is 100 frames, 4.7 KiB of flash. An export holds at most 1,200 frames and 256 KiB; the board's
flash must hold the table and the sketch.

## 6. Run the firmware and watch the chain

![The run's frames: the firmware's colour wheel on the ring at 19.97 s, about 242 mA](../images/leds-frames.png)

The example's sketch, `firmware/neopixel-ring-uno/neopixel-ring-uno.ino`, was exported from this workspace: colour
wheel, comet and flames, 2 s each, Adafruit NeoPixel on D6. Its build, `firmware/neopixel-ring-uno.hex`, links the
Adafruit NeoPixel library (LGPL-3.0). Press **Run**. The Uno runs the hex
in Renode, and Renode's `Parts.WS2812` decodes the bit stream on PD6 into colours. Set **Show** to *The run's frames*:
the workspace shows the latest frame the firmware sent, with its current (*Frame 483 of mcu.ring at 19.970 s · about
242 mA at 5 V*). The ring in the 3-D view shows the same colours during the run.

This needs a Renode build with the Arduino support (`RENODE_BIN`) and two connections in the project:

- the chain part's `frame` pin wired to the frame signal of the board (`channels: {frame: mcu.ring}`);
- a `frame` display binding that reads the chain model through a `Video.DisplayFrame` of the board's platform:

```yaml
displays:
  - {name: ring, signal: mcu.ring, controller: frame, base: 0xF0000000, period: 0.04}
```

To change the show, make it again here, export it into the sketch's folder (Adafruit NeoPixel, pin 6), and build it:

```bash
arduino-cli compile -b arduino:avr:uno --output-dir build examples/mechatronics/firmware/neopixel-ring-uno
cp build/neopixel-ring-uno.ino.hex examples/mechatronics/firmware/neopixel-ring-uno.hex
```

## 7. A wall of matrix panels

![Four 8 × 8 panels chained in zigzag; panel 2 is mounted turned round](../images/leds-matrix.png)

For a matrix, **Matrix** sets how the data line runs through it: the size, the corner where the data comes in, along
the rows or down the columns, and zigzag (serpentine) or not. The preview draws the line from **DATA IN** to
**DATA OUT**. For a wall, set the panel size and how many panels across and down, then how the chain goes from panel to
panel. A panel mounted otherwise gets its own wiring: pick it in *Wiring inside ▸ Of*, or click it in the preview, and
set its data in. In the picture, panel 2 (marked `*`) has its data in at the bottom right. The dashed lines are the
wires between panels, so a long jump shows at once. The status line sums it up: *256 LEDs (matrix 16 × 16), WS2812 ·
4 panels of 8 × 8, from the top left panel along the rows, zigzag; out of panel 4 at its bottom left*.

On a matrix part of the schematic the wiring is saved in its settings, and the 3-D view and the firmware's frames
follow it. The Renode chain model must then have all the LEDs (`count` = LEDs per panel × panels):

```yaml
settings: {component: neopixel-matrix-8x8, panels_x: 2, panels_y: 2, panel_zigzag: true, panel_wiring: "1,0=bottom-right"}
```

## 8. Design the module: capacitors, grid, joints, diffuser

![One module's parts: 5050 LEDs, 0603 capacitors, grid walls with notches, tab-and-slot joints](../images/leds-build.png)

**Build** designs the mechanics of one matrix module, the same for every panel of the wall. Choose the pitch and the
LED package (5050, 3535, 2020), and a decoupling **capacitor** at each LED (0402 to 1206, on the LED side or the back,
where it sits). Add **grid walls** between the LEDs so each one lights its own square, and **joints** between
modules: screw posts, tab and slot, or magnets. *Look ▸ parts and joints* draws them. A wall that passes over a
capacitor gets a notch (orange), and the checks under the fields say what does not fit: a capacitor that reaches into the
next cell, a joint post too large for the parts around it (with the largest that fits), the wall left above a notch.

![The same wall through an opal acrylic diffuser 10 mm above the LEDs](../images/leds-diffuser.png)

Add a **diffuser** (a sheet at a distance, its thickness and material) and *Look ▸ through the diffuser* shows the
light on the sheet. The estimate uses the LEDs' 120° beam, the free height, the sheet's scattering and, with a grid,
the light the white walls send back. Under the fields it reports how much light comes through and how even a cell is.
**Module .scad** saves the module as an OpenSCAD file: `grid()` to print, `diffuser()` to cut and `board()` as a
reference.

## Read more

- [The Lab: LEDs workspace](../reference/lab.md#leds-workspace) — every field, effect, palette, setting and the API
- [The Lab: Arduino bench](../reference/lab.md#arduino-bench) — the chain parts and their 3-D shapes
- [Dev boards](dev-boards.md) — the Arduino Uno and other boards in Renode
