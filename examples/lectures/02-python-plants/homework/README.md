# Lecture 2 homework: the axis homes into its buffer

`belt-axis-homework.yaml` is the belt axis of the lecture homing: the set point is 0.3 m, past the end of the travel
at 0.25 m, where a rubber buffer stops the carriage (stiffness 10⁷ N/m, damping 4000 N·s/m). The project uses its own
copy of the plant, `plants/belt_axis_stop.py`, which has the buffer's parameters but not the buffer: the carriage
drives on to 0.3 m, through the frame, and never reports the contact.

## Task

1. Run the starter and read its metrics:

   ```bash
   embeddyn mechatronics run examples/lectures/02-python-plants/homework/belt-axis-homework.yaml -o homing.csv
   ```

   How far does the carriage get (`travel.max`)? What is `contact.time`, and why?

2. Finish the plant in `plants/belt_axis_stop.py` (its three TODOs):
   - `_stop_force`: the buffer's force on the carriage while it is past `stroke`: a spring and a damper that push it
     back. A buffer never pulls: when the spring and the damper together would pull the carriage on (as it leaves the
     buffer, the damper's force changes sign), the force is 0.
   - `at_stop` in `output`: 1.0 while the carriage touches the buffer, else 0.0.
   - `step_limit`: the project keeps `max_step: 0.001`, one substep a millisecond, which the coil (stepped exactly in
     `integrate`) and the carriage are happy with. The buffer is not. Work out its natural frequency from the
     stiffness and the moving mass (the carriage and the reflected rotor, `self.m`), and set `self.step_limit` in the
     constructor so that RK4 takes about 20 substeps a period of it.

3. Check it:

   ```bash
   embeddyn mechatronics verify examples/lectures/02-python-plants/homework/belt-axis-homework.yaml --check scenarios
   ```

   Look at the position on the Lab's scope (`embeddyn lab …`), zoomed in near 0.25 m.

4. Answer in two or three sentences each:
   - Leave out `step_limit` (set it back to `None`) and run `verify` again. What fails, and why does it fail more in
     the `fast-homing` scenario? Why would you rather set `step_limit` in the plant than a smaller `max_step` in the
     project?
   - Leave out the damper (only the spring). What does the carriage do at the buffer? Which check catches it?
   - Why does the coil need no `step_limit`, though its time constant (0.42 ms) is shorter than the buffer's period?

## What passes

| Scenario | Check |
|---|---|
| homing (`ctl.kp` = 2) | `travel.max` ≤ 0.2505 m (the buffer gives at most 0.5 mm), `bounce.min` ≥ 0.2497 m after 0.4 s (it rests on the buffer), `contact.time` ≤ 0.4 s |
| fast-homing (`ctl.kp` = 4: it hits the buffer faster) | the same, with `contact.time` ≤ 0.3 s |

Hand in your `plants/belt_axis_stop.py`, the `verify` output and your answers.

The instructor's solution is in `solution/`.
