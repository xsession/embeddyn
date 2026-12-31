# Patient table

The table of a scanner: it lifts a patient of up to 229 kg and carries them through the planes of CT, PET and SPECT. Two emulated
STM32L476 run real firmware. One moves the table. The other, the safety node, only watches, with sensors of its own, and can take the power away.

> The mechanical data (motors, brakes, friction, stiffness) are **chosen, not measured**: no maker publishes them. The distances in which this
> table stops say nothing about a real one. It is a model for learning and testing, not a safety case for a medical device.

## Run it

In the Lab: **Open** > **Complete projects** > `patient-table`, then **Run**. Or in a terminal:

```bash
embeddyn mechatronics run examples/mechatronics/projects/patient-table/patient-table.yaml
```

22 seconds of table time take 3 to 5 minutes. The table rises from 740 to 800 mm, then goes to 700 mm (CT), 1350 mm (PET) and 2000 mm (SPECT).

**bench.py** is the quick way: it compiles the same `table.c` and `safety.c` for your computer (it needs `cc`) and joins them to the same mechanics.

```bash
python examples/mechatronics/projects/patient-table/bench.py          # accuracy, sway, stopping, all guards: about a minute
```

## Break it

Use the switches and sliders beside the table while it runs, or add a fault to the project:

```yaml
faults:
  - {signal: broken.coupling, type: stuck, value: 0.0, start: 2.0}       # the lift's motor turns alone
```

| Signal | What it does |
|---|---|
| `broken.motor_brake`, `broken.screw_brake`, `broken.travel_brake` | grip of each brake: 1 is healthy, 0 is gone |
| `broken.coupling` | 0: the shaft between the motor and the lift's screw is broken. It stays broken until the next run |
| `broken.main_nut` | 0: the thread of the main nut is gone, the table falls 5 mm onto the safety nut |
| `broken.drag` | N at the nut: a screw that runs hard |
| `broken.obstacle` | mm of travel where something is in the way |
| `panel.load` | kg on the table |
| `panel.chain`, `panel.reset`, `panel.clear` | emergency stop (0 is pressed), reset, 0 for a gantry head in the way |

After a stop: remove the cause, press **Reset**. The table does not go on by itself; it waits for a new order. The scan plan sends none after a
fault, so type one in the table controller's console: `h800 t700 v100` and Enter. `x` stops, `?` tells where it is. While the table moves it refuses
other orders.

## How it holds a patient

- **Lift.** Motor, gear, ball screw, scissor. The lower the table, the more force the screw needs: 13 kN at the bottom for 135 kg.
  A ball screw does not hold by itself, so two brakes, closed by springs, hold it: one on the motor, one on the screw behind the gear.
- **Two sensors for each axis.** The encoder on the motor and a scale at the table. If the coupling breaks, the encoder still looks healthy; only the scale
  shows that the table falls.
- **Brake test before every lift.** The motor's brake opens first, without torque: the second brake must hold alone. After the move the motor's brake holds
  alone for 0.4 s before the second one closes.
- **If the brakes do not hold at rest**, the motor takes the load again and the controller reports a fault.
- **Smooth travel.** The tabletop sways at 5 Hz with a damping of 0.025. The speed rises over two periods of that sway, which leaves the top nearly at rest.

## The guards

`python bench.py guards` tries each one three times: alone, with no guard at all, and with all of them. Without it the harm must appear,
or the trial would prove nothing.

| Guard | What goes wrong | With it | Without it | Measured |
|---|---|---|---|---|
| table: follow | the screw runs hard | 0 | 6 | N m of the motor against the screw, after 1 s |
| table: stall | the screw runs hard | 0 | 6 | N m of the motor against the screw, after 1 s |
| table: sensor | the height scale stands still | 3.31 | 78.03 | mm between the height and what it reports |
| table: brake | both lift brakes lose their grip at rest | 0.71 | 140 | mm fallen |
| table: screw brake | the second brake is worn, nobody knows | 0 | 1 | 1: the table goes on with one brake |
| table: load | 280 kg on a table for 229 kg | 0 | 100.36 | mm lifted |
| table: range | an order beyond the end | 0 | 190.02 | mm travelled |
| table: gantry | an order while the heads are in the way | 0 | 300.02 | mm travelled |
| table: safety | the safety node takes the power away | 0 | 3 | N m still asked for, a jump when power returns |
| table: settle | something soft holds the table back | 0 | 3 | N m of the motor against it, for ever |
| safety: stop | the emergency stop is pressed | 2.39 | 99.91 | mm to standstill |
| safety: pad | someone is in the way | 230.48 | 1166.95 | N against them |
| safety: speed | the controller goes mad | 347.7 | 3152.74 | mm/s at most |
| safety: drift | the controller moves without announcing it | 4.04 | 401.67 | mm travelled |
| safety: disagree | the coupling of the lift breaks | 8.11 | 165.99 | mm fallen |
| safety: end | the controller drives slowly past the end | 2.46 | 5 | mm past the end (5 is the hard stop) |
| safety: beat | the controller's program stops | 7.4 | 214.83 | mm travelled without a master |
| safety: sensor | the wire of a potentiometer breaks | 0 | 1 | 1: the drives still have power |
| safety: gantry | a head swings into the way | 2.38 | 199.87 | mm to standstill |

What the guards cannot do: if the coupling breaks **and** the second brake is worn, nothing holds the lift. The controller sees it after about 1 mm,
but the table goes down. That is why the second brake is tested before every lift.

## Files

| File | Holds |
|---|---|
| `firmware/table-l476/table.c` | the controller's logic: brake test, profile, control, guards |
| `firmware/safety-l476/safety.c` | the safety node's logic |
| `firmware/*/main.c`, `firmware/common/chip.h` | pins, converter, console: bare metal, no SDK |
| `firmware/build.sh` | builds both (`arm-none-eabi-gcc`, `make`) |
| `parts/scan_plan.py` | sends the places; edit them in its settings: "height travel speed; ..." |
| `embeddyn/mechatronics/imaging/table.py` | the mechanics |

A guard can be switched off in the chip too: `set.guards`, the second word at 0x20000000 of each controller.

## Sources and limits

- Travel 3885 mm, height 460 to 830 mm, 229 kg: brochure of the Mediso AnyScan. Tolerances 0.25 and 0.5 mm: usual for CT tables.
- Sway: [US9161726B2](https://patents.google.com/patent/US9161726B2/en). Comparing motor and load, and checking the brakes: after
  [US8136184B2](https://patents.google.com/patent/US8136184B2/en) and published recalls.
- Set-points of the drives and the two scales go through memory of the chip, not through a real bus. CANopen between table and scanner is not built yet.
- The patient is a load without a shape: no shift of its middle, no body that rolls. Free movement by hand, the pallet's two sections and tilt are not modelled.
- The current loops of the drives are left out: a torque that is asked for is there.
