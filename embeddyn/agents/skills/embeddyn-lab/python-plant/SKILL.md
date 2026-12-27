---
name: python-plant
description: Write a model of your own in Python for embeddyn (a tank, a spring, a heater, a pump) when the catalog has no fitting part, and use it in a project.
version: 1.0.0
metadata:
  hermes:
    tags: [embeddyn, simulation, mechatronics]
    category: embeddyn-lab
---

# A model of your own

Search the catalog first (`part_search`): a ready part has been tested. You need a tool that writes files for this skill; inside the
Lab's own assistant it is not possible.

## 1. Write the class into the project's folder

```python
class Tank:
    """Water tank with an outlet: A dh/dt = inflow - k sqrt(h)."""

    inputs = ("inflow",)          # read in each step
    outputs = ("level",)          # recorded
    states = ("level",)           # integrated

    def __init__(self, area=0.5, outlet=0.02, level=0.0):      # the parameters, all with defaults, SI units
        self.area, self.outlet, self.level = area, outlet, level

    def initial_state(self):
        return [self.level]

    def derivatives(self, t, x, u):                            # d(states)/dt
        return [(u.get("inflow", 0.0) - self.outlet * max(x[0], 0.0) ** 0.5) / self.area]

    def output(self, t, x, u):
        return {"level": x[0]}
```

- `derivatives` and `output` only calculate from `t`, `x`, `u` and the parameters. They never store anything in `self`.
- No sudden jumps: a stiff spring for an end stop, `math.tanh(v / 0.01)` for dry friction.
- Second-order motion needs two states: position and speed. The derivative of position is speed.

## 2. Use it

```
project_new {"path": "/home/me/projects/tank.yaml", "duration_seconds": 300, "step_seconds": 0.05}
part_add    {"model": "tank.py:Tank", "name": "tank", "parameters": {"area": 0.4}}
part_add    {"part": "slider", "name": "valve", "settings": {"maximum": 0.05, "value": 0.01, "unit": "m^3/s"}}
connect     {"source": "valve.value", "target": "tank.inflow"}
run         {}
```

`model` is relative to the project's folder. If it "could not be loaded", the file has an error: run `python tank.py` to see it.

## 3. Prove it

Work out one case by hand and compare. Here the level must settle where inflow = k sqrt(h), so h = (0.01 / 0.02)^2 = 0.25 m; the run
ended at 0.25. With `run {"inputs": {"valve": 0.02}}` it must be 1.0 m; the run ended at 0.99959, still rising a little.
If a value grows without end, the step is too long for the model: make `step_seconds` ten times smaller and compare.
