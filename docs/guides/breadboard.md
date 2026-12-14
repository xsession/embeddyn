# Build a circuit on a breadboard

Put parts into a breadboard in 3-D, wire them, switch the supply on and watch what happens: LEDs light, a motor turns, a
resistor that gets too much smokes. The circuit is a SPICE netlist, and ngspice computes it while you work on it.

![A 555 blinker in 3-D with a multimeter and an oscilloscope](../images/breadboard-instruments.png)

You need ngspice as a library (`libngspice0` on Debian and Ubuntu, or the path in `NGSPICE_LIBRARY`).

## Start from an example

1. Open the Lab and go to the **Breadboard** tab.
2. Pick a circuit under *Examples* in the list on the left of the toolbar.
3. Click **3-D**, then **▶ Run**.

| Example | Try this |
|---|---|
| `blinker-555.cir` | turn the knob: the blinking changes its speed |
| `night-light.cir` | click **Dark**: the light sensor sees the dark room and the LED comes on |
| `nand-latch.cir` | press one button, then the other: the gates remember which was last |
| `motor-speed.cir` | turn the knob: the pulses get wider and the motor faster |

![The night light in a dark room](../images/breadboard-night-light.png)

## Build your own

Choose *New board…* in the circuit list and name the file. **＋ Part** holds resistors, capacitors, diodes, LEDs,
transistors, buttons, switches, a potentiometer, a light sensor, a seven-segment digit, a buzzer, a motor, the NE555,
the LM358, the 74HC00, batteries and a bench supply.

| To do this | Do that |
|---|---|
| Draw a wire | drag from a free hole or a supply terminal to another hole |
| Move a part | drag its body |
| Bend one leg to another hole | drag the end of the leg |
| Press a button, turn a knob | click it, drag it |
| Flip, remove, undo | `R`, `Del`, `Ctrl+Z` |
| Look around | drag the desk, scroll to zoom, `F` for the whole board |

You can change the board while it runs. Capacitors keep their charge and the time goes on.

**Save layout** keeps the places of the parts next to the netlist. **Export .cir** writes the board as a netlist that
any SPICE program reads, and a [project](../reference/lab.md) can use it as its electrical part.

## See what the current does

The list beside the speed changes what the colours mean:

- **Voltage**: every wire and strip has the colour of its voltage.
- **Current**: charges run through the wires, faster for more current.
- **Logic**: high, low, or neither.

![The current in a motor circuit](../images/breadboard-current.png)

**Meter** and **Scope** put instruments on the desk. Drag a probe into a hole. The meter measures DC and AC volts,
continuity, and current through the wire its clamp is on; turn its dial by clicking the range. The scope has up to four
channels. Pointing at a part shows its voltage, current and power.

## When a part fails

Parts have the ratings of common types: 0.25 W for a resistor, 30 mA for an LED, the voltage of a capacitor. Up to twice
that for a moment does no harm. More heats the part until it fails, sooner the more it gets. It smokes, goes dark and
conducts no more, and the list on the right says why, for example *874 mA of 30 mA*. **New part** replaces it.

Write the rating into the value for a stronger part: `90 2W`, `10u 16V`.

## Limits

- A circuit that switches fast is slow to compute. The number in the corner of the picture says how fast it runs. The
  H-bridge examples, with their 20 kHz pulses, run at a small part of real time; choose a slower rate for them.
- The models are simple ones written for embeddyn, not the makers'. Heat, smoke and the limits of the parts are there to
  learn from, not to design by.
- Without WebGL the Lab draws the board with a simpler painter, without shadows and glow.
