"""A drawing of CHSM as a plant of a co-simulation: the machine itself runs, without any firmware.

```yaml
logic:
  domain: firmware
  model: statecharts/oven.html
  options:
    backend: python
    parameters: {tick: TICK, period: 0.01}             # the signal TICK every 10 ms
    inputs: {TOAST: operator.toast, DOOR_OPEN: operator.door}
    outputs: {heater: oven.heater, state: oven.state}
    events: {trace: oven.trace}                        # a line "@oven off TOAST toasting" for each event
```

Inputs: every signal (sent when its input goes above 0.5), every guard that has no C in the drawing (true above 0.5), and
every variable that no C in the drawing writes. Outputs: ``state`` (the number of the state in the generated code),
``in_<state>`` for every state (1 while the machine is in it or inside of it) and the variables that the C writes.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from . import library, read

_WRITES = re.compile(r"\b(?:self|me)\s*->\s*(\w+)\s*(?:=(?!=)|\+\+|--|(?:[-+*/%|&^]|<<|>>)=)|(?:\+\+|--)\s*(?:self|me)\s*->\s*(\w+)")


def plant_class(path: str | Path) -> type:
    """The class for a drawing; its ports are those of the machine."""
    path = Path(path)
    chsm, model = library(), read(path)
    probe = chsm.simulate.Simulator(model)
    name = chsm.project.identifier(path.stem)
    written = {a or b for body in probe.data["code"].values() for a, b in _WRITES.findall(body)}
    numbers = {k: v for k, v in probe.variables.items() if isinstance(v, (bool, int, float))}
    guards = {chsm.project.identifier(g.replace("()", "")): g for g in probe.guards}
    signals = list(probe.signals)
    titles = {chsm.project.identifier(f"in_{s['title']}"): key for key, s in model["states"].items() if s["type"] == "normal" and key != "__top__"}
    order = chsm.live.moves(probe.data)["numbers"]

    class StateMachine:
        inputs = tuple(dict.fromkeys([*signals, *guards, *(n for n in numbers if n not in written)]))
        outputs = ("state", *titles, *(n for n in numbers if n in written))
        states = ()
        event_outputs = text_outputs = ("trace",)
        drawing = path

        def __init__(self, tick: str = "", period: float = 0.01) -> None:
            if tick and tick not in signals:
                raise ValueError(f"{path.name} has no signal {tick!r}: {', '.join(signals)}")
            if tick and not period > 0:
                raise ValueError("period must be positive")
            self.tick, self.period, self.ticks = tick, float(period), 0
            self.machine = chsm.simulate.Simulator(model)
            self.level: dict[str, bool] = {}
            self.events: list[tuple[float, str, Any]] = []
            self.started = False

        def initial_state(self) -> list[float]:
            return []

        def derivatives(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> list[float]:
            return []

        def _title(self) -> str:
            return model["states"][self.machine.current]["title"]

        def _read(self, u: Mapping[str, float]) -> None:
            for port, guard in guards.items():
                self.machine.answers[guard] = u.get(port, 0.0) > 0.5
            for variable, value in u.items():
                if variable in numbers and variable not in signals and variable not in guards:
                    kind = type(numbers[variable])
                    self.machine.variables[variable] = value > 0.5 if kind is bool else kind(value)

        def _send(self, t: float, signal: str) -> None:
            before = self._title()
            self.machine.log.clear()
            self.machine.send(signal)
            self.events.append((t, "trace", f"@{name} {before} {signal} {self._title()}"))

        def advance(self, start: float, end: float, u: Mapping[str, float]) -> None:
            self._read(u)
            if not self.started:
                self.started = True
                self.machine.start()
                self.events.append((start, "trace", f"@{name} - - {self._title()}"))
            for signal in signals:
                high = u.get(signal, 0.0) > 0.5
                if high and not self.level.get(signal, False):
                    self._send(start, signal)
                self.level[signal] = high
            while self.tick and (self.ticks + 1) * self.period <= end + 1e-12:
                self.ticks += 1
                self._send(self.ticks * self.period, self.tick)

        def output(self, t: float, x: Sequence[float], u: Mapping[str, float]) -> dict[str, float]:
            active = set(self.machine.active())
            return {"state": float(order.index(self._title())) if self.started else 0.0,
                    **{port: float(key in active) for port, key in titles.items()},
                    **{n: float(self.machine.variables[n]) for n in numbers if n in written}}

        def pop_events(self) -> list[tuple[float, str, Any]]:
            events, self.events = self.events, []
            return events

    StateMachine.__name__ = StateMachine.__qualname__ = "StateMachine"
    StateMachine.__doc__ = f"The state machine {path.name}."
    return StateMachine
