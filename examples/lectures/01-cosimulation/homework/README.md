# Lecture 1 homework: a fan with a slow tachometer

`fan-speed-homework.yaml` is the fan of the lecture with one change: the speed reaches the controller through a
tachometer that is 6 macro steps (3 ms) late. With the lecture's gains the loop is now too slow, and the load pulls
the speed down too far.

## Task

1. Run the starter and read its metrics:

   ```bash
   embeddyn mechatronics run examples/lectures/01-cosimulation/homework/fan-speed-homework.yaml -o fan.csv
   ```

   Which scenario check fails, and by how much?

2. Open it in the Lab (`embeddyn lab examples/lectures/01-cosimulation/homework/fan-speed-homework.yaml`), run it
   and look at the scope: speed (B), duty (C) and current (D). Where does the duty hit its limit?

3. Change `ctl.kp` and `ctl.ki` in the `parameters:` block until every scenario passes:

   ```bash
   embeddyn mechatronics verify examples/lectures/01-cosimulation/homework/fan-speed-homework.yaml --check scenarios
   ```

   You can try values without editing the file:

   ```bash
   embeddyn mechatronics run examples/lectures/01-cosimulation/homework/fan-speed-homework.yaml \
     --parameter-overrides '{"ctl.kp": 0.003, "ctl.ki": 0.1}'
   ```

4. Answer in two or three sentences each:
   - Why can't more gain bring the dip under load above about 350 rad/s here? (Think about what the controller
     knows during the first 3 ms after the load arrives.)
   - Set `delay_steps` back to 1. How far does the dip go now, with your gains?

## What passes

| Scenario | Check |
|---|---|
| nominal | overshoot ≤ 5 %, settling time ≤ 0.1 s, speed under load ≥ 348 rad/s, current peak ≤ 6 A |
| low-battery (10.5 V) | settling time ≤ 0.12 s, speed under load ≥ 345 rad/s |

Hand in the changed `parameters:` block, the `verify` output and your answers.

The instructor's solution is in `solution/`.
