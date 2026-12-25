# The laser cutter

The [OLSK Small Laser V2](https://github.com/Open-Lab-Starter-Kit/OLSK-Small-Laser) (CERN-OHL-W-2.0): an open-source desktop
cutter of 600 x 400 mm with a CO2 tube of 40 W, run by [grblHAL](https://github.com/grblHAL) (GPL-3.0).

<figure class="video" markdown="span">
<video id="vid-laser" controls preload="metadata" poster="../video/laser-cutter-poster.jpg">
<source src="../video/laser-cutter.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="../video/laser-cutter.vtt">
</video>
<figcaption>22 s · 1.3 MB · no sound · <a href="../video/laser-cutter.mp4" download>MP4</a></figcaption>
</figure>

<div class="video-chapters" data-video="vid-laser" markdown>

| Time | What you see |
|---|---|
| [0:00](#){ data-seek="0.0" } | OLSK Small Laser, an open-source CO2 cutter |
| [0:01](#){ data-seek="2.0" } | grblHAL looks for its zero with the end switches |
| [0:04](#){ data-seek="4.0" } | Engraving a rosette into 3 mm plywood |
| [0:06](#){ data-seek="6.2" } | A ring around it, still at low power |
| [0:09](#){ data-seek="9.2" } | Slower and stronger: now it cuts through |
| [0:16](#){ data-seek="16.4" } | Done. The head goes back to its zero |
| [0:17](#){ data-seek="17.8" } | Open the window: its switch keeps the light off |
| [0:20](#){ data-seek="20.2" } | The coaster is ready |

</div>

## Try it

1. Build the firmware once: `make -C examples/mechatronics/firmware/grblhal-f446 GRBLHAL=<your checkout of grblHAL/STM32F4xx>`. The
   Makefile says what it needs.
2. **＋ Add component… › System › Laser cutter with grblHAL**, **Add to the schematic**, **3-D view**, **Run**.
3. It looks for its zero with the end switches, then engraves and cuts `examples/mechatronics/jobs/laser-coaster.gcode`. The coaster is
   ready after about 18 s of machine time.
4. To see it burn, zoom in with the wheel until you are under the orange window. Drag with the right button to move the view.
5. Put the slider **window** to 1 while it cuts: the window lifts and the light goes out. **stop** is the emergency stop.

**By hand:** set the slider **send** to 0 before the run and type into the **Serial monitor**: `?` tells the state, `$$` lists the
settings, `$H` homes, `G0 X100 Y50` moves.

**Your own job:** G-code in mm, zero at the rear left, y to the front, `S` from 0 to 1000 for the power, `M4` for the laser. Put its name
in the line `$job?=$ORIGIN/../jobs/laser-coaster.gcode` of `examples/mechatronics/renode/grblhal-f446.resc`.

## Mark or cut

The energy on each millimetre decides: power divided by speed. From `cut_energy` on (0.8 J/mm at the start) the sheet is cut through and the
line turns black; below it is only burnt brown, darker with more energy. The coaster uses both. The pins `plate_cut` and `plate_marked` of the
machine count the millimetres.

!!! note
    0.8 J/mm is a round number, not a measured one. Cut a test line in your own material and put its figure in.

## Its CAD

As [for the printer](../printer/index.md#its-cad): fetched from its makers at the press of a button, and drawn as plain shapes until then.

## What happens inside

```mermaid
flowchart LR
  J[G-code] -- "line by line, waits for ok" --> F[grblHAL on an STM32F446<br/>in Renode]
  F -- "step pulses: x, y" --> M[Gantry, head, window<br/>MuJoCo]
  M -- "end switches" --> F
  F -- "PWM: power" --> L[Laser]
  M -- "window open: off" --> L
  L --> S[Burnt and cut lines<br/>in the sheet]
  M -- "where the head is" --> S
```

13 cables run through it, those to the gantry in a drag chain of 35 mm. The panels at the back and the sides are drawn see-through.

## What is not as in the original

- **The controller.** The original has a Teensy 4.1. The firmware is the same, the chip under it is not.
- **The motors** are position drives with the force of the motor. They do not lose steps.
- **Left out:** hoses for air and water, the high voltage of the tube, the chiller, the lamps, the gas springs of the window.
- **Heat does not spread** in the sheet, and nothing catches fire.
- **The cable routes** were laid by embeddyn after the wiring documents, because the CAD shows none.

!!! danger "Not a safety check"
    The switch of the window works in this model. That says nothing about the one in your machine: test it there, without the tube.
