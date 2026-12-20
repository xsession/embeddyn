# Lecture 12 homework: a fan for a harsher product

`fan-homework.yaml` is the fan of the lecture in a new product. Three things change:

- a **bigger blade**: up to 1.5 × the inertia (`motor.j` 2.25e-6 kg·m²);
- a **smaller driver**: it trips above **5.5 A**;
- a **wider temperature range**, −20 to 100 °C: the winding's resistance goes from 1.7 Ω to 2.62 Ω.

The gains are still the lecture's (`ctl.kp` 0.0023, `ctl.ki` 0.3), which `tune` found at the nominal values only.
Two of the five corners fail.

## Task

1. Run the starter's checks and note which corners fail, with which values:

   ```bash
   embeddyn mechatronics verify examples/lectures/12-verification/homework/fan-homework.yaml --check scenarios
   ```

2. Explain each failure with the physics, in a sentence or two:
   - The current peak happens in the first milliseconds, when the motor is still. What sets the duty then, and how
     does the current follow from it? Which gain does that limit?
   - Which gain makes the heavier blade overshoot, and why does more inertia make it worse?

3. Run the tuning spec as it is:

   ```bash
   embeddyn mechatronics tune examples/lectures/12-verification/homework/specs/tune-homework.yaml --workers 4 -o tune.json
   ```

   It finds the lecture's gains again. `tune` only ever runs the project at its own parameter values: it cannot see
   the corners. Make it see them: point the spec at a copy of the project with the values of a corner, and carry
   the limits of the other corners over to it (Ohm's law helps with the current). Careful: the corner that is
   hardest for one limit is not the hardest for another, and the overshoot at nominal says little about the
   overshoot with the heavy blade. Check every candidate with `verify`.

   Put the gains you find in the `parameters:` block of `fan-homework.yaml` (round them) and check:

   ```bash
   embeddyn mechatronics verify examples/lectures/12-verification/homework/fan-homework.yaml --check scenarios
   ```

4. Run the tolerance spec, which spreads every part at once over the product's range:

   ```bash
   embeddyn mechatronics tolerance examples/lectures/12-verification/homework/specs/tolerance-homework.yaml --workers 4 -o tol.json
   ```

   Report the yield and its 95 % interval, for the lecture's gains and for yours. Which limit fails most now, and
   for which combination of parts? Could any gains reach 100 %?

## What passes

| Scenario | Check |
|---|---|
| nominal | overshoot ≤ 2 %, settling time ≤ 0.08 s, current peak ≤ 5.5 A |
| low-battery (10.8 V) | settling time ≤ 0.08 s, speed under load ≥ 340 rad/s |
| hot-winding (2.62 Ω) | settling time ≤ 0.08 s, speed under load ≥ 340 rad/s |
| cold-winding (1.7 Ω) | overshoot ≤ 2 %, current peak ≤ 5.5 A |
| heavy-blade (2.25e-6 kg·m²) | overshoot ≤ 2 %, settling time ≤ 0.08 s |

Hand in the changed `parameters:` block, the tuning spec (and project copy) you used, the `verify` output, the two
yields and your answers.

The instructor's solution is in `solution/`.
