# Lecture 8 — Electronics with ngspice

Switching bridges, current sensing and circuits in the loop: a SPICE netlist as one instance of the co-simulation,
what a switching bridge shows that an averaged model hides, and how the current reaches the firmware.

<video controls preload="metadata" width="100%" src="video/lecture-08.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-08.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/08-electronics/slides.md)

## You will learn

- the three levels of the electrical domain (averaged, switching circuit, batch check) and when to use each;
- how the `ngspice-shared` backend runs **one transient** for the whole run, with `external` sources, `{{signal}}`
  placeholders and a **bindings** file;
- why outputs are **means over the step**, and what the switching bridge shows: losses, ripple, **dead time** and
  shoot-through;
- how to model a **current-sense chain** (shunt, amplifier, ADC, firmware scaling) and check the reading against the
  true current;
- the **Breadboard** view, and `kicad-export` / `kicad-inspect` for netlists from KiCad.

**Needs:** libngspice (`libngspice0`, or `NGSPICE_LIBRARY`; see
[installation](../../getting-started/installation.md#external-simulators)). Without it every project of this lecture
runs with `--mock`, where the averaged R-L winding takes the bridge's place.

## Example: an H-bridge drive with current sensing

`examples/lectures/08-electronics/hbridge-current-sense.yaml` — the 20 kHz ideal-switch H-bridge of
[Tutorial 2](../../tutorials/ngspice.md) (`circuits/motor-hbridge.cir`, used by relative path) drives a DC motor in
a speed loop (the built-in mock firmware and mock rotor). A load of 0.2 N·m arrives at 50 ms. The current goes through
a 5 mΩ shunt, a gain-20 amplifier clamped to a 3.3 V rail and a 12-bit ADC; the firmware scales the counts back with
10 A/V. All four are couplings, and the three values are parameters.

```bash
export NGSPICE_LIBRARY=/usr/lib/x86_64-linux-gnu/libngspice.so.0
embeddyn mechatronics run examples/lectures/08-electronics/hbridge-current-sense.yaml -o hb.csv
embeddyn mechatronics run examples/lectures/08-electronics/hbridge-current-sense.yaml --mock      # without ngspice
embeddyn lab examples/lectures/08-electronics/hbridge-current-sense.yaml
```

| Metric | ngspice bridge | `--mock` (averaged) |
|---|---|---|
| `current.peak` (duty 1 at the start) | 11.37 A | 11.89 A |
| `speed.final_value` (target 8 rad/s) | 8.00 rad/s | 8.00 rad/s |
| `speed.settling_time` (±2 %) | 0.060 s | 0.060 s |
| `loaded.mean` / `min` … `max` (current under 0.23 N·m) | 4.88 A / 4.84 … 5.00 A | 4.88 A / 4.875 … 4.876 A |
| `bridge_voltage.mean` (under load) | 10.41 V | 10.39 V |
| `shunt.max` | 57 mV | 59 mV |
| `adc.max` | 1.14 V | 1.19 V |
| `reading.iae` (firmware reading against the true current, 50–150 ms) | 0.0002 A·s | 0.0002 A·s |
| run time (0.15 s simulated) | about 5 s | about 1.3 s |

`reading` is a `step_response` metric whose target is a **signal** (`electrical.motor_current`): its `iae` sums how
far the reading strays from the true current. The scenarios (`nominal` and `heavy-load`, 0.5 N·m, about 8.6 A) check
the final speed, that the ADC never goes above 3.0 V and that `reading.iae` stays under 0.005 A·s. They pass with
and without ngspice; the test of the lecture series (`tests/lectures/`) runs them with `--mock`. What only the real
bridge shows is in the table: the lower start current and the current that wanders by about 0.16 A from step to step.

The switching losses of a MOSFET bridge are in `examples/mechatronics/dc-motor-mosfet.yaml` (0.1 s, from our runs):

| `bridge.dead_time` | `bridge_loss.mean` | `loss_energy.integral` | `energy.integral` (supply) | run time |
|---|---|---|---|---|
| 200 ns | 0.85 W | 85 mJ | 8.93 J | 40 s |
| 0 | 11.16 W | 1.12 J | 10.00 J | 33 s |

```bash
embeddyn mechatronics run examples/mechatronics/dc-motor-mosfet.yaml --parameter-overrides '{"bridge.dead_time": 0.0}'
```

## Homework: a current-sense chain that clips

`examples/lectures/08-electronics/homework/` — the drive with a 10 mΩ shunt and a gain-50 amplifier: the ADC clips
at 6.6 A and the shunt drops 114 mV. Choose `sense.shunt`, `sense.amp_gain` and `fw.amps_per_volt` so the shunt drops
at most 25 mV, the ADC sees 2.0 to 3.0 V at the start current, and the firmware reads the true current under a heavy
load too. The checks pass or fail the same with ngspice and with `--mock`. The task is in the folder's `README.md`; a
solution for instructors is in `homework/solution/`.

## Read more

- [Tutorial 2: a switching bridge in ngspice](../../tutorials/ngspice.md)
- [Theory: electronics](../../theory/electronics.md) — why step means are the right coupling, dead time and losses
- [ngspice shared library](../../reference/ngspice.md) — configuration, bindings, `save`, the MOSFET bridge
- [Build a circuit on a breadboard](../../guides/breadboard.md) and the [Breadboard view](../../reference/lab.md#breadboard-view)
- [Export a KiCad schematic to SPICE](../../guides/kicad.md)
