# The small CNC

The [OLSK Small CNC V3](https://github.com/Open-Lab-Starter-Kit/OLSK-Small-CNC) (CERN-OHL-W-2.0): an open-source router of 400 x 600 x 150 mm with a
spindle of 31 500 rpm, run here by [grblHAL](https://github.com/grblHAL) (GPL-3.0) with the settings its makers publish. The
[import from CAD](../import.md) made it; nothing of it was drawn by hand.

![The CNC in the 3-D view: the milled plate in its block, the spindle above it, and the camera picture of the plate](img/small-cnc.png)

## Try it

1. Build the firmware once: `make -C examples/mechatronics/milling/grblhal GRBLHAL=<your checkout of grblHAL/STM32F4xx>`. It is not the build of
   the laser cutter: a machine that mills has the switch of its z axis on another pin.
2. **＋ Add component… › System › Small CNC with grblHAL**, **Add to the schematic**.
3. Set **duration** to 95 s, press **3-D view**, then **Run**.
4. It lifts the spindle, looks for its zero with the end switches, and mills a round plate with a pocket and four holes from a block of 60 x 60 x 6 mm.
5. The camera **plate** looks down on the block. In the 3-D view, zoom in with the wheel until you are inside the housing.

!!! note "It takes a while"
    A second of the machine takes the computer about six, because its screws need 2048 steps for each millimetre. The whole plate is ready
    after about nine minutes.

**By hand:** set the slider **run** to 0 before the run and type into the **Serial monitor**: `?` tells the state, `$$` lists the settings, `$H` homes,
`G53 G0 Z0` lifts the spindle. **stop** is the emergency stop.

**Your own job:** G-code in mm. Put its name in the line `$job?=…` of `examples/mechatronics/milling/olsk-small-cnc/controller.resc`.

## What it measures

| Pin of the machine | What it says |
|---|---|
| `plate_removed` | material cut away, mm³ |
| `plate_load` | power at the cutter, W |
| `plate_crash` | way that the tool went through material without turning, mm. It should stay at 0 |

## Its CAD

As [for the printer](../printer/index.md#its-cad): fetched from its makers at the press of a button, and drawn as plain shapes until then. This one is
large: 63 MB to fetch, 371 MB unpacked, and SolidCraft needs about half an hour to read it, once.

## What happens inside

```mermaid
flowchart LR
  J[G-code] -- "line by line, waits for ok" --> F[grblHAL on an STM32F446<br/>in Renode]
  F -- "step pulses: x, y, z" --> M[Gantry, slide, head<br/>MuJoCo]
  M -- "end switches" --> F
  F -- "PWM: speed" --> S[Spindle]
  S --> C[Material cut away]
  M -- "where the tool is" --> C
```

## What is not as in the original

- **The controller.** The firmware here is grblHAL on an STM32F446, with the steps, speeds and travels of the original's settings file.
- **The tool changer** stands in its place but does nothing, and neither do compressed air and coolant. The job uses one tool of 4 mm.
- **A board of 12 mm lies under the block**, because the tool in the CAD ends that far above the bed at its lowest.
- **It starts near its zero**, so that homing is short.
- **The motors** are position drives with the force of the motor. They do not lose steps.
- **The cutter** does not bend, chatter or get dull, and it is flat at its end.
- **The cable routes** were laid by embeddyn, because the CAD shows only a part of them.

!!! danger "Not a safety check"
    A job that runs cleanly here can still break a tool or hurt someone on a real machine: clamps, tool lengths and materials are yours to check.

## Make it again

`PYTHONPATH=. python examples/mechatronics/milling/olsk-small-cnc/make.py` writes the machine anew from the CAD and the settings, after a change of the import.
