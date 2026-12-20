---
lecture: 8
title: Electronics with ngspice
subtitle: Switching bridges, current sensing and circuits in the loop
intro: >
  Welcome to lecture eight of the series on mechatronics co-simulation with embeddyn. In this lecture the electronics
  stop being an equation: ngspice switches a real H-bridge circuit at every edge, and you follow the motor current
  through a shunt, an amplifier and an ADC into the firmware.
---
# Why simulate the circuit?

- Earlier lectures drove the motor with an **averaged** model: `L di/dt = d·V − R·i − e`
- That is right for tuning, and it hides what the circuit does:
  - losses in the supply and the switches
  - dead time and shoot-through in a bridge
  - what the current-sense chain really hands the firmware
- ngspice solves the circuit **edge by edge**, in the same loop

Note: Until now the motor's winding was one equation: duty times supply voltage, minus the resistive drop and the
back EMF. That model is right for tuning a speed loop, but it hides the circuit. It has no losses in the supply or the
switches, no dead time, and no sense resistor. In this lecture a circuit simulator, ngspice, switches the bridge at
every edge, inside the same co-simulation loop.

---
# Three levels of the electrical domain

| Level | Backend | Resolves |
|---|---|---|
| averaged ODE | `python` (`DCMotorRL`), `mock` | the mean current |
| switching circuit | `ngspice-shared` | every PWM edge, ripple, dead time, supply sag |
| vendor-model check | `ngspice`, `ltspice` batch | one process per step, no state kept |

- All three take **duty in** and give **current and voltage out**
- So a project moves between them without touching firmware or mechanics

Note: The electrical domain has three levels of detail. An averaged equation, in Python or the built-in mock. A
switching circuit in libngspice, which keeps its state from step to step. And a batch run of a vendor model, which is
slow and meant for checking. All three take a duty and give a current and a voltage, so you can swap one for another
without touching the rest of the project.

---
# A netlist in the loop

```spice
Vbus vsrc 0 dc 0 external              * driven from the co-simulation each step
Rsrc vsrc vbus 0.05
Cbus vbus 0 470u ic={{electrical.supply_voltage}}
Vtri tri 0 PULSE(0.01 0.99 0 24.995u 24.995u 10n 50u)   * 20 kHz carrier
Vdutyp dutyp 0 dc 0 external
S1 vbus a dutyp tri sw                 * leg A high side: on while duty > carrier
...
Vsense a wa dc 0                       * a 0 V source that measures the winding current
```

- `external` sources take a signal's value; `{{signal}}` takes its start value
- The adapter strips `.tran` and `.end` and runs **one transient for the whole run**

Note: The circuit is a plain SPICE netlist. Sources that the co-simulation drives are written as external, and
ngspice asks embeddyn for their value at every internal time step. Placeholders in double braces take a signal's
start value. The adapter removes the netlist's own analysis and runs one transient analysis for the whole
co-simulation, pausing it at every macro step, so capacitor voltages and inductor currents carry over.

---
# Bindings: signals to sources and vectors

```yaml
bindings:
  - {signal: electrical.pwm_duty, direction: input, source: Vdutyp, min: 0.0, max: 1.0}
  - {signal: electrical.pwm_duty, direction: input, source: Vdutyn, scale: -1.0, min: 0.0, max: 1.0}
  - {signal: electrical.back_emf, direction: input, source: Vbemf}
  - {signal: electrical.motor_current, direction: output, vector: "i(Vsense)", mode: mean}
  - {signal: electrical.motor_voltage, direction: output, vector: "V(a,b)", mode: mean}
```

- One signed duty drives two legs (`scale: -1`, clamped at 0)
- `mode: mean`: the average over the macro step, so the 20 kHz ripple does not alias into the mechanics

Note: A bindings file connects signals to the circuit. Inputs name an external source, or a device to alter. Outputs
name a vector, such as the current through the sense source, and how to reduce it over the step. The mean is the
right choice for a slower domain: the mechanics integrate torque over the step, and the mean current gives exactly
that impulse, whatever the phase of the ripple.

---
# The project: ngspice is one instance

```yaml
instances:
  controller: {domain: firmware, options: {backend: mock}}
  bridge:
    domain: electrical
    model: ../../mechatronics/circuits/motor-hbridge.cir
    options: {backend: ngspice-shared, bindings: ../../mechatronics/bindings/ngspice-hbridge.yaml,
              max_step: 1.0e-6}
  rotor: {domain: mechanical, options: {backend: mock}}
```

- `max_step: 1.0e-6`: ngspice steps at most 1 µs, enough for a 20 kHz carrier
- `NGSPICE_LIBRARY` names `libngspice.so.0`; `--mock` swaps in the averaged R-L winding

Note: The lecture's project reuses the bridge of tutorial two. Only the electrical instance names a netlist and the
ngspice shared backend; the controller and the rotor are the built-in mocks. The maximum ngspice step of one
microsecond resolves the twenty kilohertz carrier. Run it with the mock flag and the bridge becomes the averaged
winding, which is how the lecture's checks run on a computer without ngspice.

---
# Ideal against switching

| | ngspice bridge | averaged (`--mock`) |
|---|---|---|
| start current (duty 1) | 11.37 A | 11.89 A |
| current at 0.23 N·m | 4.84 … 5.00 A | 4.875 … 4.876 A |
| speed settles (±2 % of 8 rad/s) | 0.060 s | 0.060 s |
| run time, 0.15 s | about 5 s | about 1.3 s |

- At full duty the 0.05 Ω source and two 0.02 Ω switches cost about half an ampere
- The switching current wanders from step to step; the average does not

Note: Here is the same project both ways. At full duty the switching bridge starts with eleven point four amperes
instead of eleven point nine, because the source resistance and the two closed switches drop voltage. Under load the
ngspice current wanders by about a sixth of an ampere from step to step, while the averaged model stays flat. The
speed loop does not care; a current limit or a sense chain might.

---
# Dead time and shoot-through

- A MOSFET leg must never have both switches on: **dead time** between them
- `dc-motor-mosfet.yaml`: four VDMOS devices, gate drivers, body diodes; `{{bridge.dead_time}}` is a parameter

| Dead time | mean MOSFET loss | loss energy, 0.1 s | supply energy |
|---|---|---|---|
| 200 ns | 0.85 W | 85 mJ | 8.93 J |
| 0 | 11.16 W | 1.12 J | 10.00 J |

- Each run took 33 to 40 s: use this circuit where switching matters

Note: Real switches are not ideal. The MOSFET bridge example models four power MOSFETs with their body diodes and the
gate drivers. Its dead time is a project parameter that reaches the netlist. With two hundred nanoseconds the devices
lose under one watt. With no dead time both switches of a leg conduct at every edge, and the loss jumps to eleven
watts. Such a circuit is slow, about forty seconds for a tenth of a second, so use it only where switching matters.

---
# Current sensing: shunt, amplifier, ADC

```yaml
couplings:
  - {source: electrical.motor_current, target: sense.shunt_voltage, gain: "@sense.shunt"}
  - {source: sense.shunt_voltage, target: sense.amp_out,
     transform: {type: affine, gain: "@sense.amp_gain", min: 0.0, max: 3.3}}
  - {source: sense.amp_out, target: sense.adc, transform: {type: quantize, quantum: 0.000805664}}
  - {source: sense.adc, target: sense.current, gain: "@fw.amps_per_volt"}
```

- 5 mΩ × 20 = 0.1 V/A; the ADC rail is 3.3 V, 12 bits, 0.8 mV a count
- The firmware turns volts back into amperes: 10 A/V

Note: A drive never sees its current directly. It sees the voltage across a shunt resistor, amplified into the range
of an ADC, and turned back into amperes by the firmware. The example builds that chain from couplings: a gain for the
shunt, a gain clamped to the three point three volt rail for the amplifier, a quantizer for the twelve bit ADC, and the
firmware's scale. The clamp is the amplifier's output saturating.

---
# Is the reading right?

```yaml
reading: {type: step_response, signal: sense.current, target: electrical.motor_current, start: 0.05, end: 0.15}
```

| Metric | ngspice | `--mock` |
|---|---|---|
| `adc.max` | 1.14 V | 1.19 V |
| `shunt.max` | 57 mV | 59 mV |
| `reading.iae` (0.1 s) | 0.0002 A·s | 0.0002 A·s |

- A step response toward another **signal**: its `iae` is the summed error of the reading
- 0.0002 A·s over 0.1 s is a mean error of 2 mA

Note: How do you check that the firmware reads the true current? A step response metric accepts a signal as its
target. Its integral of absolute error then sums how far the reading strays from the true current. Over the last
tenth of a second that is two ten thousandths of an ampere second, a mean error of two milliamperes, from the ADC's
steps. The ADC sees at most one point one four volts here, a third of its range.

---
# The Lab

![The H-bridge drive in the Lab: schematic, scope and the ADC meter](lab.png)

`embeddyn lab examples/lectures/08-electronics/hbridge-current-sense.yaml`

Note: In the Lab the project is a schematic: the mock controller, the ngspice bridge, the rotor and the load. The
scope shows speed, duty, the true current and the firmware's reading on top of each other. The multimeter shows the
ADC's input. Drag the replay cursor to the load step at fifty milliseconds and watch the reading follow the current.

---
# The breadboard view

![The MOSFET bridge's netlist on the breadboard in 3-D](../../images/lab-breadboard-3d.png)

- **Breadboard** tab: the project's netlist laid out as on a solderless board, or in 3-D
- Live values on the board: `V(node)` flags, `i(Vsense)` on its ammeter
- **Export .cir** writes the board back as a netlist a project can use

Note: The breadboard tab draws the project's ngspice circuit the way it would sit on a solderless breadboard. The
holes connect like the real board, so a misplaced leg shows as an open or a short. After a run the bound vectors show
on the board: node voltages as flags and the sense current on its ammeter. Export writes the board back as a netlist.

---
# From KiCad to a netlist

```bash
embeddyn mechatronics kicad-export hardware/driver.kicad_sch -o circuits/driver.cir
embeddyn mechatronics kicad-inspect examples/mechatronics/circuits/motor-hbridge.cir
```

- `kicad-export` calls `kicad-cli sch export netlist --format spice`
- Then: driven sources become `dc 0 external`, and a bindings file names them
- `kicad-inspect` lists devices and models without KiCad: 17 devices and the `sw` model in the bridge

Note: The circuit of your own board starts in KiCad. The export command calls KiCad's command line tool and writes a
SPICE netlist, the same one KiCad's simulator would use. Mark the sources the co-simulation drives as external and
write a bindings file. The inspect command lists what a netlist holds without KiCad: for the bridge, seventeen
devices and one switch model.

---
# Homework

**A current-sense chain that clips** — `examples/lectures/08-electronics/homework/`

- A 10 mΩ shunt and a gain-50 amplifier: 0.5 V/A, the ADC clips at 6.6 A
- Choose `sense.shunt`, `sense.amp_gain` and `fw.amps_per_volt` so that:
  - the shunt drops at most 25 mV, the ADC sees 2.0 to 3.0 V at the start current
  - the firmware reads the true current, also at 8.6 A under a heavy load

Note: Your homework is the sense chain of this drive. The starter's ten milliohm shunt and gain of fifty clip the
amplifier at six point six amperes, and the shunt drops over a tenth of a volt. Choose the shunt, the gain and the
firmware's scale so the shunt stays cool, the ADC uses its range without clipping, and the firmware reads the true
current under a heavy load too.

---
# Summary

- ngspice runs **one transient** for the whole co-simulation; `external` sources and bindings connect it
- Outputs are **step means**: the right coupling for a slower domain
- The switching bridge shows losses, ripple and dead time that the averaged model hides
- A sense chain is couplings: gain, clamp, quantize, scale; check it against the true current
- Next: **Lecture 9 — Mechanics: MuJoCo and SolidCraft**

Note: To sum up: ngspice runs one transient analysis for the whole co-simulation, connected through external sources
and bindings. Its outputs are means over the step, which is what the mechanics need. The switching bridge shows the
losses and dead time that the averaged model hides. And a sense chain is a few couplings you can check against the
true current. Next time the mechanics get the same treatment, with MuJoCo.
