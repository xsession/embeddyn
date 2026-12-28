# Identify a real actuator

You have a motor, a gearbox, a servo or a belt drive in your hand, and no datasheet. Here you measure it, and get a part that behaves like it.

| | |
|---|---|
| **Open it** | **＋ Add component… › Identify**, or **⌕ Identify it…** in the [actuator editor](builder.md#which-editor) |
| **Needs** | for the guided way, what each step names: a multimeter, a kitchen scale, a ruler, a phone. For the advanced way, a recording |
| **Gives** | a part of your own in the library, with its readings kept in it, so that you can go on measuring later |

## Guided: step by step

1. Choose what you have.
2. Go through the steps at the left. Each one says what it takes and how it is done.
3. Leave out what you cannot measure. That value is then **estimated**, and marked as such.
4. Open **Result**, then press **Save** or **Add to the schematic**.

![A step: the motor runs free, two readings are in, and the values follow at the right](../images/lab-identify-step.png)

| What you have | What is measured |
|---|---|
| **DC motor**, with or without gears | gear ratio, winding, motor constant, friction, efficiency, inertia, inductance, heating |
| **Linear actuator** | way, winding, speed with and without a weight, heating |
| **Hobby servo** | pulse and angle, speed, strength, smallest step, end stops |
| **Stepper motor** | steps, coils, strength at rest, how it swings, heating |
| **Brushless motor** | magnets, winding, voltage when a drill turns it, running free, with its propeller, inertia |
| **Solenoid** | coil, plunger, spring, pull over the gap, heating |
| **Gearbox** | ratio, play, stiffness, losses, friction, inertia |
| **Belt drive** | pulleys, tension from the tone of the belt, stretch, where it slips or jumps, losses, inertia |
| **Belt axis** | way, tension, stretch, where it jumps, friction, moving mass |

Only the steps marked with a coloured ring are needed. For a DC motor that is **Running free**: voltage, current and speed.

The values are at the right as you type:

- **±** is how far usual errors of such readings carry. Point at a row to see where the value comes from.
- **measured** follows from your readings, **estimated** does not. An estimate comes from a similar part.

**Result** runs the model with your readings and shows how far it is off. When a row is off by more than about 10 %, repeat that reading.

![The result: the model against the readings, and what the motor does over the torque](../images/lab-identify-result.png)

!!! warning "Hold it well"
    A motor that starts turns its own housing too. Clamp it, keep hair and cables away, and set a current limit on the supply. With the shaft held, a winding
    is hot in seconds: read the current and switch off.

## Advanced: fit it to a recording

For friction, inertia and play, a recording says more than single readings. The model gets the same voltage as the real one, and its values are changed until it does
the same.

1. Choose a part and press **Fit this part…**, or press **Refine with a recording…** in the guided way.
2. Take a recording: a **File** (CSV or text), **Text** pasted in, a **Lab run**, or a **Board** that measures.
3. Check which column is which pin, and its unit. Names such as `voltage_V` or `rpm` are found by themselves.
4. Press **Choose for me**. It ticks the values that show in this recording.
5. Press **Find them**. A motor with six values takes 10 to 30 seconds.

![Six values of a motor found in a recording of two seconds](../images/lab-identify-fit.png)

This recording is a simulated one with noise added, so the true values are known:

| Value | True | Found |
|---|---|---|
| resistance | 3.45 Ω | 3.42 ± 0.05 Ω |
| motor constant | 21.2 mV·s/rad | 21.2 ± 0.03 mV·s/rad |
| inertia | 2.40·10⁻⁶ kg·m² | 2.42·10⁻⁶ ± 3·10⁻⁸ kg·m² |
| friction, constant | 2.1 mN·m | 1.98 ± 0.1 mN·m |
| friction, with speed | 4.2·10⁻⁶ N·m·s/rad | 4.5·10⁻⁶ ± 4·10⁻⁷ N·m·s/rad |
| inductance | 1.1 mH | 0.9 ± 0.6 mH |

The inductance shows how to read the ±: 500 lines a second are too few to see it well.

### A good recording

- Steps of different size, both ways, with pauses in between.
- Voltage and speed at least. With the current too, resistance and motor constant can be told apart.
- 200 lines a second or more, for 2 to 20 seconds.

### What it tells you afterwards

- **On the last part, which it had not seen:** the values are found on the first 70 % and tried on the rest. If this number is much lower than the first one, do not
  trust the values.
- **not seen:** this recording says nothing about the value. It stays as it was.
- **cannot be told apart:** two values do the same to the curves. Measure one of them in the guided way.
- Values without a tick count as right. A wrong one among them makes the others wrong, and the ± does not show it.

The gear ratio and the efficiency are never ticked by themselves, because from outside they look like another motor constant. Count the ratio by hand.

### A board that records

**Board** writes a sketch for an Arduino with an H-bridge, an encoder and a current sensor. You upload it yourself. Nothing is opened or moved before you
press **Start the recording…** and confirm: then the letter `g` goes to the chosen port, and the sketch drives the motor both ways for some seconds.

!!! note "Not tried on a real motor yet"
    The recorder was tested against a simulated serial port. The sketch has not run on a real board: check its pins against your wiring first.

## How far to trust it

- The guided formulas and the fit were checked against simulated actuators with known values, not against real ones.
- A part has the physics of its model. What the model leaves out, such as cogging of a DC motor or rubber that creeps, ends up in the friction.

## Go deeper

- [Actuators, drivers and power supplies](actuators.md) has the ready parts, and the belts.
- [Real hardware](hardware.md) lets the real one run beside its model.
- [Builder](builder.md) for a part from its datasheet or its equations.
