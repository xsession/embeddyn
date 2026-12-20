# Lecture 6 homework: a cheap encoder

`encoder-speed-homework.yaml` is the speed loop of the lecture with a cheaper sensor: the 11-pulse magnetic encoder on
the back of a small gearmotor, counted ×4, so 44 counts a motor turn. The encoder interface gives the firmware a speed
once a millisecond, made with the difference (M) method. The loop does not work: the firmware reads either 0 or
142.8 rad/s, and the duty chatters from one limit to the other.

The hardware is fixed. **Keep the encoder** (`kind`, `ppr`, `decoding`, `index`, `period`); you may change only how its
speed is estimated: `speed_method` (`difference`, `period`, `filtered`, `pll`) and its parameters (`tau`,
`bandwidth`, `timeout`).

## Task

1. Run the starter's checks (`--mock` stands in for the firmware with a PI of the same gains; drop it to run the
   real firmware in Renode):

   ```bash
   embeddyn mechatronics verify examples/lectures/06-sensors-buses/homework/encoder-speed-homework.yaml --check scenarios --mock
   ```

2. Work out on paper, before you change anything:
   - the encoder's resolution in rad, and the speed that one count makes in a 1 ms sample;
   - how many counts the shaft moves in 1 ms at 8 rad/s, and how many edges a second that is.

   You can check your numbers with `embeddyn.mechatronics.encoders.check(spec, 0.001, max_speed=8.0)`.

3. Open it in the Lab (`embeddyn lab examples/lectures/06-sensors-buses/homework/encoder-speed-homework.yaml`), run it
   with **mock hardware** on, and look at the scope: true speed (A), the firmware's measured speed (B), duty (C).

4. Change the speed estimate in the `encoder` instance's `parameters:` until every check passes. Try at least two
   methods and write down what each gives for `measured.min`, `measured.max` and `speed.settling_time`.

5. Answer in two or three sentences each:
   - Why does the edge-period method suit this encoder at 8 rad/s, and what would it read if the motor stopped?
   - Sweep the PLL's `bandwidth` (or the low-pass's `tau`). Why does none of them bring the reading within
     ±0.25 rad/s? (Think about the size of one step of the position it is given, and the lag that smoothing it
     costs.)

## What passes

| Scenario | Check |
|---|---|
| nominal | `speed.settling_time` ≤ 1.0 s (±2 % of 8 rad/s); from 1.0 to 1.5 s: true speed 7.9…8.1 rad/s, the speed the firmware reads 7.75…8.25 rad/s, duty 0.65…0.8 |

Hand in the changed `parameters:` line, the `verify` output (with `--mock`, and without it if you have Renode) and
your answers.

The instructor's solution is in `solution/`.
