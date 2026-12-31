# Patient table

A complete example of a machine that must never let go: the table of a medical scanner lifts a patient and carries them through the planes of
CT, PET and SPECT. One emulated chip moves it. A second one, the **safety node**, watches it with sensors of its own and can take the power away.

![The table under the three rings of the scanner](../images/lab/patient-table-3d.png)

!!! warning "Not a real table"
    Motors, brakes, friction and stiffness are chosen, because no maker publishes them. Stopping distances and forces here say nothing about a real table.

## Try it

1. **Open** > **Complete projects** > `patient-table`.
2. Press **Run**. The table rises to 800 mm and goes to 700, 1350 and 2000 mm. The whole way takes 3 to 5 minutes.
3. While it moves, switch on **Break the lift's coupling**, or press **Emergency stop**.
4. Read in the **Safety node** window what it saw.

To go on: undo the cause, press **Reset**, and type an order in the **Table controller** window, for example `h800 t700 v100`.
It gives height and travel in mm and the speed in mm/s. While the table moves it refuses other orders.

![Switches to break things, and what both controllers say](../images/lab/patient-table-stop.png)

## What you can break

| Control | What happens |
|---|---|
| Emergency stop | power off, all brakes close |
| Break the lift's coupling | the motor turns alone. Its encoder looks healthy, only the scale at the table shows the fall. The second brake catches it; the safety node says "too fast" or "motor and table disagree", whichever it sees first |
| Grip of the motor's brake, grip of the second brake | 0 is no grip. With both gone at rest, the motor takes the load again |
| Something in the way at | the table runs into it, and the pad at its front stops it |
| Patient | more than 232 kg is refused (229 kg is allowed; the rest is the error of the load cell) |
| Head in the way | the gantry blocks the table |

## Does it do what it should?

Measured in this model, with the mechanics above:

| | Allowed | Measured |
|---|---|---|
| height, 0 to 229 kg | 0.5 mm | 0.04 mm |
| travel, 0 to 229 kg | 0.25 mm | 0.06 mm |
| sway of the tabletop | 5 Hz | 4.99 Hz |
| sway left after a 100 mm step | | 0.08 mm with smooth ramps, 0.89 mm with plain ones |

19 guards stop the table or refuse an order. Each is tried with it and without it: a trial counts only if harm appears when the guard is off. Run them
yourself in about a minute, with the same C code that is in the chips:

```bash
python examples/mechatronics/projects/patient-table/bench.py
```

[All guards with their numbers, signals, and what is not modelled](https://github.com/xsession/embeddyn/tree/main/examples/mechatronics/projects/patient-table).
The scanner that takes pictures is [another example](scanner.md).
