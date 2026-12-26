# The 3-D printer

The [Voron V0.2](https://github.com/VoronDesign/Voron-0) (GPL-3.0): an open-source CoreXY printer of 120 x 120 x 120 mm,
run by [Klipper](https://github.com/Klipper3d/klipper) (GPL-3.0).

<figure class="video" markdown="span">
<video id="vid-printer" controls preload="metadata" poster="../video/printer-poster.jpg">
<source src="../video/printer.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="../video/printer.vtt">
</video>
<figcaption>20 s · 1.1 MB · no sound · <a href="../video/printer.mp4" download>MP4</a></figcaption>
</figure>

<div class="video-chapters" data-video="vid-printer" markdown>

| Time | What you see |
|---|---|
| [0:00](#){ data-seek="0.0" } | Voron V0.2, an open-source 3-D printer |
| [0:01](#){ data-seek="1.5" } | Klipper homes x and y, then the bed comes up |
| [0:04](#){ data-seek="4.7" } | Nozzle to 210 °C, bed to 60 °C |
| [0:06](#){ data-seek="6.5" } | The first layer: every step is a pulse from an emulated STM32 |
| [0:09](#){ data-seek="9.5" } | Three layers of 0.2 mm, each across the last |
| [0:14](#){ data-seek="14.5" } | A star on top |
| [0:16](#){ data-seek="16.6" } | Done: the head drives away, the tag lies on the bed |

</div>

## Try it

1. Build the firmware once: `make -C examples/mechatronics/firmware/klipper-f407 KLIPPER=<your checkout of Klipper>`. The
   Makefile says what it needs. The host program runs from the same checkout.
2. **＋ Add component… › System › 3-D printer with Klipper**, **Add to the schematic**, **3-D view**, **Run**.
3. It homes x, y and z, warms up, and prints `examples/mechatronics/jobs/printer-tag.gcode`: a tag of 24 mm with a star, three
   layers of 0.2 mm. It is ready after about 65 s of machine time.
4. The part grows on the bed in the 3-D view. The instrument **Camera** shows the bed from above.

**By hand:** set the slider **print** to 0 before the run. Then type into the **Serial monitor**, which is Klipper's console:

| Type | It |
|---|---|
| `STATUS` | says whether Klipper is ready |
| `G28` | homes |
| `M104 S200` | heats the hotend to 200 °C |
| `M105` | tells the temperatures |

**Your own part:** slice it for a 120 mm bed, 1.75 mm filament and a 0.4 mm nozzle, put the G-code into `examples/mechatronics/jobs`,
and its name in the line `$job?="printer-tag.gcode"` of `examples/mechatronics/renode/klipper-f407.resc`. Begin with a small one: every
step is a pulse in the emulation.

## Its CAD

The CAD is not part of embeddyn. Without it the printer is drawn as plain shapes and moves just the same. To get it, open the
machine's mechanism in the editor (**✎ Change…**): a button there fetches the files from their makers, with size and licence beside it.
SolidCraft reads the STEP file once, which takes minutes. The result lies in `~/.local/share/embeddyn/machines` with its licence.

## What happens inside

```mermaid
flowchart LR
  J[G-code] --> H[Klipper's host program<br/>on simulated time]
  H <-- "serial line" --> F[Klipper on an STM32F407<br/>in Renode]
  F -- "step pulses: A, B, z, filament" --> M[CoreXY, bed<br/>MuJoCo]
  F -- "heaters, fans" --> T[Hotend and bed<br/>thermal model]
  T -- "2 temperatures" --> F
  M -- "ends of the axes" --> F
  M --> P[The printed part]
```

- **Klipper is two programs,** and both run: the host plans the moves, the chip makes the steps. The host's clock is that of the
  simulation, so it neither hurries nor gives up when the simulation is slow.
- **Pins, speeds and currents** are in `examples/mechatronics/renode/klipper-f407.cfg`, an ordinary Klipper configuration.
- **The part is what came out of the nozzle:** the filament that the motor fed, laid where the nozzle was.
- **16 cables:** the loop to the head hangs free over two slides, those of the bed run in a drag chain of 12 mm, the others lie still.
  Their life is counted as at [the cat](../robot-cat/index.md#break-a-cable).

## How the fan cools the hotend

The part's fan blows at the fresh plastic, and past the hotend on its way. How much heat that takes was calculated in SolidCraft from
the CAD of the head: its cowling with both ducts, the two blowers with the pressure and flow of their data sheet (Delta BFB0305HHA, 92 Pa and
0.77 L/s each), the bed 0.2 mm under the nozzle, and the heater as a clean body of the same size.

| Fan | Heat per degree, as solved | With the correction | What the fan adds to still air |
|---|---|---|---|
| 20 % | 0.023 W/K | 0.023 W/K | 0.014 W/K |
| 40 % | 0.032 W/K | 0.032 W/K | 0.023 W/K |
| 60 % | 0.039 W/K | 0.041 W/K | 0.032 W/K |
| 80 % | 0.045 W/K | 0.050 W/K | 0.040 W/K |
| 100 % | 0.050 W/K | 0.058 W/K | 0.048 W/K |

The model has the last column as one path: **21 K/W at full speed, with the fan's speed to the power 0.78**.

- **Check with a sixth speed.** 50 % was not used for the curve. The curve says 0.0358 W/K, the flow study 0.0358 when it is averaged over
  0.14 s of air. Over 0.07 s, as the others were, it said 0.0375: a single value scatters by up to 5 %.
  60 % was repeated in the same way and came out 1 to 2 % lower than in the table.
- **Three grids** at full speed, 0.4, 0.3 and 0.25 mm: 0.045, 0.050 and 0.052 W/K. The table is made with 0.3 mm.
- **The correction** comes from a sphere of 10 mm, for which a law from measurements is known. On the 0.3 mm grid the same method finds
  all of the heat in slow air, and down to three quarters of it in fast air, because the layer of air at the wall is thinner than a cell.
- **Klipper holds the temperature.** When the fan comes on, 210 °C drops by 1.7 °C at the true speed and by 2.8 °C with `quick` at 8, and comes back.

**How far to trust it:** about 20 %, a guess from the scatter of the law and the correction. The fan is taken to turn as fast as its duty cycle says. The heater has no
silicone sock here; with one it loses less. A cooling curve measured on a real head would settle it: heat to 200 °C, switch the
heater off, and log the temperature with the fan off and with it on.

## What is not as in the original

- **The controller.** The original has an SKR Pico (RP2040) and a Raspberry Pi. The firmware is the same, the chip under it is not.
- **The motors** are position drives with the force of the motor. They follow the steps and give way under load, but do not lose steps.
- **The drivers** (TMC2209) are plain step and direction, at 16 microsteps instead of 32. The original feels the end of x and y by
  the stall of the motor; here the place of the head says so.
- **Warming up is shortened.** `quick` and `bed_quick` make it 8 and 25 times as fast. Set both to 1 for the true time: then the
  heating alone takes minutes. The heaters hold their temperature at both, without tuning.
- **What the fans take** from the hotend: the part's fan is [calculated](#how-the-fan-cools-the-hotend), the hotend's own fan (60 K/W) and
  still air (12 K/W) are estimated. Nothing of it is measured.
- **The cable routes** were laid by embeddyn after the wiring documents, because the CAD shows none.
- **Plastic does not flow, sag or stick.** A print that works here may still come off a real bed.
- **The panel at the back** is drawn see-through, to show the electronics.
