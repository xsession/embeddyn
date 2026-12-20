# Lecture 9 homework: a gearbox for the rotary table

`turntable-homework.yaml` is the rotary table of the lecture (`../turntable.xml`, 0.2062 kg·m² about its axis) with
one change: someone fitted a 40:1 gearbox. The motor (24 V, 2 Ω, 0.08 N·m/A) now runs out of voltage before the table
reaches 10 rad/s. A second scenario adds a heavier cutting force, and the motor may draw at most 2.5 A under load,
its rated continuous current.

## Task

1. Run the starter and read its metrics:

   ```bash
   embeddyn mechatronics run examples/lectures/09-mechanics/homework/turntable-homework.yaml -o table.csv
   ```

   Without MuJoCo add `--mock`. Which scenario checks fail, and by how much?

2. Open it in the Lab (`embeddyn lab examples/lectures/09-mechanics/homework/turntable-homework.yaml`), run it and
   look at the scope: speed (B), motor current (C) and table torque (D). Why does the speed stop short of 10 rad/s
   while the current is small?

3. Before you run anything else, work out two bounds of the ratio N on paper:
   - **speed**: at 10 rad/s the motor turns at 10·N rad/s; its back-EMF plus the R·i drop must stay under 24 V;
   - **current**: under the 2.5 N·m cut plus the bearing's 0.05 N·m·s/rad × 10 rad/s, the motor current
     (table torque / (0.08·N)) must stay at or under 2.5 A.

4. Choose `gear.ratio` in the `parameters:` block between your bounds and check it:

   ```bash
   embeddyn mechatronics verify examples/lectures/09-mechanics/homework/turntable-homework.yaml --check scenarios
   ```

   You can try ratios without editing the file:

   ```bash
   embeddyn mechatronics run examples/lectures/09-mechanics/homework/turntable-homework.yaml \
     --parameter-overrides '{"gear.ratio": 10}'
   ```

5. Answer in two or three sentences each:
   - How close did your paper bounds come to the ratios that pass? What did the paper leave out?
   - The motor's rotor has inertia too, and the project leaves it out. Through a gear of N it adds J_rotor·N² at the
     table. Where would you put it in `turntable.xml`, and which signal must change with it so `--mock` still agrees?

## What passes

| Scenario | Check |
|---|---|
| nominal (1.5 N·m from 0.6 s) | settling time ≤ 0.4 s, overshoot ≤ 5 %, speed under load ≥ 9 rad/s, motor current under load ≤ 2.5 A |
| heavy-cut (2.5 N·m) | speed under load ≥ 9 rad/s, motor current under load ≤ 2.5 A |

The checks pass or fail alike with MuJoCo and with `--mock`.

Hand in the changed `parameters:` block, your two bounds with their working, the `verify` output and your answers.

The instructor's solution is in `solution/`.
