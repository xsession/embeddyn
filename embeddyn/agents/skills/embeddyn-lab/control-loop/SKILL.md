---
name: control-loop
description: Close a control loop in embeddyn (speed, position, temperature), measure its step response and tune it. Use for "control", "regulate", "PI", "PID", "tune", "overshoot", "settling time".
version: 1.0.0
metadata:
  hermes:
    tags: [embeddyn, simulation, mechatronics]
    category: embeddyn-lab
---

# A control loop

## Build it

Target -> controller -> actuator -> what is measured -> back to the controller.

```
part_add  {"part": "motor_dc", "name": "motor"}
part_add  {"part": "pi_controller", "name": "pi", "parameters": {"kp": 0.01, "ki": 0.2}}
part_add  {"part": "slider", "name": "target", "settings": {"maximum": 500, "value": 300, "unit": "rad/s"}}
connect   {"source": "target.value", "target": "pi.target"}
connect   {"source": "motor.speed", "target": "pi.measured", "delay_steps": 1}
connect   {"source": "pi.command", "target": "motor.duty"}
project_set {"metrics": {"speed": {"type": "step_response", "signal": "motor.speed", "target": "target.value"}}}
run       {"signals": ["motor.speed", "pi.command", "motor.current"]}
```

**The wire that closes the loop gets `delay_steps: 1`.** The controller then reads the value of the last step, as a real one does.

With a run of 1 s at steps of 0.0005 s this gave: rise time 0.0050 s, no overshoot, settling time 0.117 s, final value 300 rad/s.

## Is the goal reachable?

Look before you tune. If `pi.command` stays at its limit (`maximum` 1) until the end, the motor cannot do it: a larger gain changes
nothing. Lower the target, raise the supply or take another motor, and tell the user why.

## Tune it

1. Start with a small `kp`, so that the command does not stay at its limit for long, and `ki` at 0.
2. Double `kp` until there is overshoot, or until rise time no longer gets shorter. Go back one step.
3. Raise `ki` until `steady_state_error` is small enough. Too much of it brings overshoot.
4. Try values with `run {"parameters": {"pi": {"kp": 0.02, "ki": 0.2}}}`: they count for this run only. Read the same three metrics each time and
   keep a list of the values and results.
5. At most about 8 runs. Then write the best values into the project with `part_set`, once.

| Seen | Do |
|---|---|
| overshoot | less `ki`, or more `kp` with the same `ki` |
| never quite reaches the target | more `ki` |
| slow, command far from its limit | more `kp` |
| rapid swinging that grows | halve `kp`; then try a smaller `step_seconds` |
| `settling_time` is null | it did not settle within the run: a longer `duration_seconds`, or the loop swings |

## Metrics

`step_response` gives `rise_time`, `settling_time`, `overshoot` (in percent of the step), `steady_state_error`, `iae`. A step that does not begin at
0 needs `"start": <time>`.
