# Lecture 8 homework: a current-sense chain that clips

`hbridge-sense-homework.yaml` is the H-bridge drive of the lecture with a new current-sense chain: a 10 mΩ shunt and
a current-sense amplifier with a gain of 50, so 0.5 V per ampere into a 3.3 V, 12-bit ADC. The firmware scales the
counts back with 2 A/V. At the 11.4 A start current the amplifier wants 5.7 V and clips at 3.3 V, the shunt drops
114 mV and gets hot, and under a heavy load the firmware reads 6.6 A where 8.6 A flow.

## Task

1. Run the starter and read its metrics (`shunt`, `adc`, `sensed`, `reading`):

   ```bash
   embeddyn mechatronics run examples/lectures/08-electronics/homework/hbridge-sense-homework.yaml -o hb.csv
   ```

   Without libngspice add `--mock`. Which scenario checks fail, and by how much?

2. Open it in the Lab (`embeddyn lab examples/lectures/08-electronics/homework/hbridge-sense-homework.yaml`), run it
   and look at the scope: the true current (C) and the firmware's reading (D). Where do they part?

3. Change `sense.shunt`, `sense.amp_gain` and `fw.amps_per_volt` in the `parameters:` block until every scenario
   passes:

   ```bash
   embeddyn mechatronics verify examples/lectures/08-electronics/homework/hbridge-sense-homework.yaml --check scenarios
   ```

   You can try values without editing the file:

   ```bash
   embeddyn mechatronics run examples/lectures/08-electronics/homework/hbridge-sense-homework.yaml \
     --parameter-overrides '{"sense.shunt": 0.003, "sense.amp_gain": 60, "fw.amps_per_volt": 5.56}'
   ```

4. Answer in two or three sentences each:
   - Which limit sets the largest shunt, and which the smallest gain? Write both as formulas of the start current.
   - You changed the gain but forgot `fw.amps_per_volt`. Which check catches it, and why does `adc.max` not?
   - The shunt sits in the low side of the bridge here, as a coupling. What would a real low-side shunt see while the
     bridge recirculates the current through its high-side switches?

## What passes

| Scenario | Check |
|---|---|
| nominal (0.2 N·m load) | final speed 7.8 … 8.2 rad/s, shunt ≤ 25 mV, ADC 2.0 … 3.0 V at its peak, `reading.iae` ≤ 0.005 A·s |
| heavy-load (0.5 N·m) | final speed 7.8 … 8.2 rad/s, ADC ≤ 3.0 V, `reading.iae` ≤ 0.005 A·s |

The checks pass or fail alike with ngspice and with `--mock` (the averaged winding starts at 11.9 A instead of
11.4 A), so leave a little margin.

Hand in the changed `parameters:` block, the `verify` output and your answers.

The instructor's solution is in `solution/`.
