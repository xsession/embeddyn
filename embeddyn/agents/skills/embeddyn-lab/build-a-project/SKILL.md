---
name: build-a-project
description: Build a new embeddyn project from catalog parts, wire it, check it and run it. Use for "make / build / model a machine, circuit or test bench".
version: 1.0.0
metadata:
  hermes:
    tags: [embeddyn, simulation, mechatronics]
    category: embeddyn-lab
---

# Build a project from parts

## Steps

1. Write down for yourself: what is driven, what drives it, what measures it, what the user wants to see.
2. `project_new` with a full path that ends in `.yaml`. Choose the times:

   | What happens | step_seconds | duration_seconds |
   |---|---|---|
   | motor current, fast control | 0.0001 to 0.0005 | 0.5 to 2 |
   | motion, servos | 0.001 | 2 to 5 |
   | heat, tanks | 0.05 to 1 | 300 and more |

3. For each thing: `part_search` with one or two words, `part_info` of the best hit, `part_add` with a short name.
4. `connect` each input that matters. An input that is not connected keeps the part's default; `project_check` lists them.
5. `project_check`, `run`.

## Example: a motor on a slider (every call was run)

```
project_new  {"path": "/home/me/projects/spin.yaml", "duration_seconds": 1.0, "step_seconds": 0.0005}
part_add     {"part": "motor_dc", "name": "motor"}
part_add     {"part": "slider", "name": "throttle", "settings": {"maximum": 1, "value": 0.5}}
connect      {"source": "throttle.value", "target": "motor.duty"}
project_check {}
run          {"signals": ["motor.speed", "motor.current"]}
run          {"inputs": {"throttle": 1.0}, "signals": ["motor.speed"]}
```

`motor_dc` has the inputs `duty` (-1 to 1), `supply [V]` and `load [N·m]`. Without a wire, `supply` is the parameter `voltage` (12 V)
and `load` is 0.

## What often goes wrong

- **Two motors in the catalog.** `motor_dc` is a whole motor with its shaft: `duty` in, `speed` out. `dc_motor_rl` is only the
  electrical half: its `speed` is an *input* and needs a mechanical part that gives it. Take `motor_dc` unless you need the halves apart.
- **Two outputs on one signal** is an error. An input has one wire; a new wire replaces the old one.
- **Units**: rad/s to rpm, rad to deg and similar are converted by `connect` itself, and the answer says so. If it says that it
  knows no conversion, give `gain`.
- **Scopes and gauges** are for the user to look at. You do not need them: every signal is recorded.
