# Lecture 4 homework: a loop that holds its speed

`dc-speed-homework.yaml` is the speed loop of the lecture with another design from the Control workspace: an **LQR**
with a Kalman estimator (plant *From a motor* `dc_385_12v`, Ts = 1 ms, Q = [1, 0], R = 1). In the workspace its step
is excellent: no overshoot, settled in 13 ms, a phase margin of 78°. In the co-simulation the speed settles quickly
too, but under the 20 mN·m load it stays at 369 rad/s, 31 rad/s below the set point.

## Task

1. Run the starter and read its metrics:

   ```bash
   embeddyn mechatronics run examples/lectures/04-control/homework/dc-speed-homework.yaml -o lqr.csv
   ```

   Which checks fail? Where is the speed before the load arrives (0.25–0.3 s in the CSV), and why is it not exactly
   400 rad/s even then? (Compare the motor's parameters in the project with the plant the design used.)

2. Open the Control workspace (`embeddyn lab`, then *Control*), take the plant *From a motor* `dc_385_12v` at
   Ts = 0.001 s, and design a controller that cannot leave a constant error: an **LQI**, or a PID. It must also be
   stiff against the load: the speed may dip to 370 rad/s at most when the 20 mN·m arrive, and the lecture's PID dips
   to 366. Watch the step, the margins and the poles while you change the weights or gains; keep a phase margin of at
   least 40°. Put a load step in the workspace's test to see the dip there: its disturbance adds to the command,
   and 20 mN·m against the motor is −2.2 V (torque · R / K).

3. Put the design into the project: **Save**, then **Add to the schematic** gives a `control_<id>` part whose
   parameters (`n`, `a`, `b`, `c`, `d`, `period`, `minimum`, `maximum`, `integrators`) replace those of the
   `controller` instance. Without the Lab, the same numbers come from Python:

   ```python
   import numpy as np
   from embeddyn.mechatronics import controlkit
   r = controlkit.analyse({"plant": {"motor": "dc_385_12v"}, "sample_time": 0.001,
                           "controller": {"kind": "lqi", "q": [0.0, 0.0], "qi": 10.0, "r": 1.0},
                           "test": {"duration": 0.4, "reference": 400.0}})
   c = r["controller"]
   flat = lambda m: [float(f"{v:.9g}") for v in np.ravel(m)]
   print(r["step"]["metrics"], r["loop"]["phase_margin"], r["loop"]["gain_margin_db"])
   print({"n": len(c["A"]), "a": flat(c["A"]), "b": flat(c["B"]), "c": flat(c["C"]), "d": flat(c["D"]),
          "period": c["Ts"], "minimum": -12.0, "maximum": 12.0, "integrators": c["integrators"]})
   ```

   (The weights there are only a start: that design holds the speed, but the load pulls it down to 350 rad/s.)

4. Check it:

   ```bash
   embeddyn mechatronics verify examples/lectures/04-control/homework/dc-speed-homework.yaml --check scenarios
   ```

5. Answer in two or three sentences each:
   - Why does the LQR leave an error under a constant load, and why does your controller not? (Think about what
     makes the extra voltage the load needs.)
   - In the `low-battery` scenario the motor gets 10.5 V instead of 12 V, yet the LQR's speed under load is the
     same to a hundredth of a rad/s. Why? (Look at the coupling from the controller's volts to the motor's duty.)
   - Try the `heavy-load` scenario with 40 mN·m instead of 30. No controller holds 400 rad/s there. Work out the
     voltage the motor needs at 400 rad/s under 40 mN·m (R = 2 Ω, ke = 0.01815 V·s/rad, about 5 mN·m of dry friction)
     and compare it with the supply.

## What passes

| Scenario | Check |
|---|---|
| nominal (12 V, 20 mN·m at 0.3 s) | overshoot ≤ 5 %, settling time ≤ 0.05 s, `held.mean` (0.5–0.6 s) within 398–402 rad/s, `loaded.min` ≥ 370 rad/s (the dip), current peak ≤ 6.5 A |
| low-battery (10.5 V) | overshoot ≤ 5 %, settling time ≤ 0.06 s, `held.mean` within 398–402 rad/s |
| heavy-load (30 mN·m) | `held.mean` within 398–402 rad/s |

Hand in your design (its kind, weights or gains, margins), the changed `controller` instance, the `verify` output and
your answers.

The instructor's solution is in `solution/`.
