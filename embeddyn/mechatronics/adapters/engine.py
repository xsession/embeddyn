"""A simulator of a plugin (or of a project) beside embeddyn's own ones: another program, a library, a machine on the bench.

```python
class Solver(Engine):
    inputs = ("power",)                       # its pins; or `port_names(settings)`, when they depend on the settings
    outputs = ("temperature",)
    units = {"power": "W", "temperature": "degC"}

    def __init__(self, model: str = "", mesh: float = 0.1): ...   # the settings that the Lab shows
    def start(self, values): ...              # {input pin: value} at time 0; start the program here, not in __init__
    def step(self, now, until, values): ...   # calculate up to `until` (s), give {output pin: value}
    def stop(self): ...                       # always called, also after an error
```

A project names it like a Python part, ``backend: python`` and ``model: module:Solver``, so its pins, settings and wires work in
the Lab as those of every part. Unlike a Python part, which embeddyn integrates, an engine has its own time steps.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Mapping

from .base import StepResult
from .python_model import PythonModelAdapter, load_plant_class


class Engine:
    """Base class of a simulator that calculates by itself. See the module's text."""
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    units: dict[str, str] = {}
    own_process = False                        # True: it runs in a process of its own, e.g. for a library that may crash
    folder: Path = Path(".")                   # of the project: names of files in the settings are relative to it
    largest_step = 1e-4                        # s, what the user chose for the part under "Calculation"

    @classmethod
    def port_names(cls, settings: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """(inputs, outputs) with these settings. The Lab asks when a project is opened: read files here, but start nothing."""
        return cls.inputs, cls.outputs

    @classmethod
    def port_units(cls, settings: Mapping[str, Any]) -> Mapping[str, str]:
        """{pin: unit} with these settings."""
        return cls.units

    def start(self, values: Mapping[str, float]) -> None:
        """Time 0."""

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        raise NotImplementedError

    def stop(self) -> None:
        """End what `start` began. Also called when `start` or `step` failed."""

    # Optional: ``save() -> JSON value`` and ``load(value)``, to go on from a checkpoint. Events as in a Python part:
    # ``event_outputs``, ``event_inputs``, ``receive(t, port, payload)``, ``pop_events() -> [(t, port, payload)]``.
    save = None
    load = None


class EngineAdapter(PythonModelAdapter):
    name = "engine"

    def _pins(self, plant_class: type) -> tuple[tuple[str, ...], tuple[str, ...]]:
        return plant_class.port_names(dict(self.parameter_spec))

    def start(self, initial_signals: Mapping[str, float]) -> None:
        self.time = 0.0
        self.plant = self.plant_class(**self._resolve_parameters(initial_signals))
        self.plant.largest_step = self.max_step
        try:
            self.plant.start(self._plant_inputs(initial_signals))
        except BaseException:
            self.stop()
            raise

    def step(self, time_seconds: float, step_seconds: float, inputs: Mapping[str, float]) -> StepResult:
        if self.plant is None:
            raise RuntimeError(f"{self.model} is not started")
        until = float(time_seconds)
        self._hand_over_events()
        given = self.plant.step(self.time, until, self._plant_inputs(inputs))
        outputs = {}
        for pin, signal in self.output_map.items():
            if pin not in given:
                raise ValueError(f"{self.model} gave no value for its output {pin}")
            value = float(given[pin])
            if not math.isfinite(value):
                raise FloatingPointError(f"{self.model}: its output {pin} is {value} at t={until:.6g} s")
            outputs[signal] = value
        self.time = until
        events = self._collect_events()
        return StepResult(outputs, {"events": events} if events else {})

    def stop(self) -> None:
        plant = self.plant
        if plant is None:
            return
        try:
            super().stop()
        finally:
            self.plant = None
            plant.stop()

    def checkpoint(self) -> object:
        return {"time": self.time, "engine": self.plant.save()} if self.plant is not None and self.capabilities()["checkpoint"] else None

    def restore(self, checkpoint: object) -> None:
        if checkpoint is None:
            return
        if not self.capabilities()["checkpoint"]:
            raise NotImplementedError(f"{self.model} cannot go on from a checkpoint")
        data = dict(checkpoint)
        self.time = float(data["time"])
        self.plant.load(data["engine"])

    def capabilities(self) -> dict[str, bool]:
        return {**super().capabilities(), "checkpoint": callable(self.plant_class.save) and callable(self.plant_class.load)}


def pins(model: str, settings: Mapping[str, Any], root: Path) -> dict[str, dict[str, str]] | None:
    """{"inputs": {pin: unit}, "outputs": {pin: unit}} of an engine with these settings; None for another kind of part."""
    cls = load_plant_class(model, root)
    if not (isinstance(cls, type) and issubclass(cls, Engine)):
        return None
    units = cls.port_units(dict(settings))
    return {side: {name: str(units.get(name, "")) for name in names} for side, names in zip(("inputs", "outputs"), cls.port_names(dict(settings)))}


def python_adapter(timeout: float = 30.0, **kwargs: Any) -> Any:
    """The adapter for a `model: module:Class`: a Python part, or an engine, in a process of its own when it asks for one."""
    cls = load_plant_class(kwargs["model"], Path(kwargs["root"]) if kwargs.get("root") else None)
    if not (isinstance(cls, type) and issubclass(cls, Engine)):
        return PythonModelAdapter(**kwargs)
    adapter = EngineAdapter(**kwargs)                      # also checks its pins, before a process is started
    if not cls.own_process:
        return adapter
    from ..runtime.worker import AdapterWorkerSpec, ProcessAdapterProxy
    return ProcessAdapterProxy(AdapterWorkerSpec(__name__, "EngineAdapter", kwargs), timeout_seconds=timeout)
