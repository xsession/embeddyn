# Lecture 3 homework: a soft start for the conveyor

`soft-start-homework.yaml` is the 0.75 kW induction motor of the lecture's bench driving a conveyor: motor and
conveyor have 0.05 kg·m² at the motor shaft (twenty times the motor's own), and the conveyor is loaded with 4 N·m at
1.6 s. A contactor puts the motor on line (`drive: grid`) at 50 ms. It starts in well under a second, but its phase
current peaks at 12.4 A, and the supply's fuse allows 6 A.

## Task

1. Run the starter and read its metrics:

   ```bash
   embeddyn mechatronics run examples/lectures/03-motors/homework/soft-start-homework.yaml -o start.csv
   ```

   Which check fails, and by how much? How long does the current stay high (look at `motor.ia` in the CSV or on the
   Lab's scope, channel B)?

2. Give the motor an inverter with V/f control:
   - change its `drive` to `vf`. Its input is then `frequency` (Hz) instead of `on`: the inverter sets the voltage in
     proportion, from the `boost` (10 V) up to 400 V at 50 Hz;
   - replace the contactor (`start`) by a frequency ramp: a `FunctionGenerator` with `waveform: ramp` gives
     `amplitude · frequency · (t − delay)`, and it does not stop by itself. Stop it at 50 Hz with a coupling to the
     motor's frequency signal: `transform: {type: clamp, max: 50.0}` (the clamp goes inside `transform:`);
   - make the ramp's rate a project parameter, so you can try values with `--parameter-overrides`.

3. Find a ramp that passes every scenario:

   ```bash
   embeddyn mechatronics verify examples/lectures/03-motors/homework/soft-start-homework.yaml --check scenarios
   ```

   Try a few rates first and write down the current peak and the run-up time of each, for both conveyors:

   ```bash
   embeddyn mechatronics run examples/lectures/03-motors/homework/soft-start-homework.yaml \
     --parameter-overrides '{"conveyor.inertia": 0.07, "conveyor.load": 5.0}'
   ```

4. Answer in two or three sentences each:
   - Why does a faster ramp draw more current? Estimate the torque needed to accelerate 0.07 kg·m² from 0 to
     1500 rpm in your ramp's time, and compare it with the 3 N·m of the lecture's load.
   - Why does the motor on V/f draw so much less current than on line, though it ends at the same speed? (Think about
     the slip while it runs up.)
   - What would happen with a much faster ramp, say 0 → 50 Hz in 0.2 s?

## What passes

| Scenario | Check |
|---|---|
| nominal (0.05 kg·m², 4 N·m from 1.6 s) | `phase.peak` ≤ 6 A, at 1350 rpm by 1.5 s (`up.time`), ≥ 1380 rpm under the load |
| full-conveyor (0.07 kg·m², 5 N·m) | `phase.peak` ≤ 6 A, at 1350 rpm by 1.5 s, ≥ 1350 rpm under the load |

The window is narrow: too fast and the full conveyor draws too much, too slow and it arrives late.

Hand in the changed project file, your table of tried rates, the `verify` output and your answers.

The instructor's solution is in `solution/`.
