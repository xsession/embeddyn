"""Many copies of a linear plant in one simulator instance, advanced on a GPU.

An ensemble is `count` instances of the state-space model dx/dt = A x + B u, y = C x + D u, each with its own
parameter spread (Monte-Carlo tolerances, a fleet of identical drives, a sensor array). All instances see the same
input signals; the outputs reach the project as statistics over the instances.

```yaml
instances:
  drives:
    domain: mechanical
    options:
      backend: gpu-ensemble
      count: 50000
      A: [[0, 1], [-400, -12]]
      B: [[0], [400]]
      C: [[1, 0]]
      spread: {A: 0.05}              # relative standard deviation of every non-zero entry (seeded)
      seed: 1
      substep: 1.0e-4                # integration step; the macro step must be a multiple
      device: auto                   # auto (the GPU the node assigned, else the first), cuda, numpy, or a GPU index
      inputs: [motor.command]        # one project signal per input column of B
      outputs:                       # project signal: output row (y[k]) and statistic
        drives.position_mean: {output: 0, stat: mean}
        drives.position_max: {output: 0, stat: max}
        drives.position_p99: {output: 0, stat: p99}
        drives.position_0: {output: 0, stat: instance, instance: 0}
```
Statistics: mean, std, min, max, p50/p90/p95/p99 (any pNN), instance.
"""
from __future__ import annotations

import math
import os
from typing import Any, Mapping

import numpy as np

from .base import SimulatorAdapter, StepResult


class GpuEnsembleAdapter(SimulatorAdapter):
    name = "gpu-ensemble"

    def __init__(self, A, B, C=None, D=None, count: int = 1, spread: Mapping[str, float] | None = None,
                 seed: int = 0, substep: float | None = None, device: Any = "auto", x0=None,
                 inputs: list[str] | Mapping[str, str] | None = None,
                 outputs: Mapping[str, Mapping[str, Any]] | None = None, instance_name: str = "") -> None:
        self.A = np.atleast_2d(np.asarray(A, dtype=np.float64))
        n = self.A.shape[0]
        self.B = np.asarray(B, dtype=np.float64).reshape(n, -1)
        m = self.B.shape[1]
        self.C = np.eye(n) if C is None else np.atleast_2d(np.asarray(C, dtype=np.float64))
        p = self.C.shape[0]
        self.D = np.zeros((p, m)) if D is None else np.asarray(D, dtype=np.float64).reshape(p, m)
        self.count = int(count)
        if self.count < 1:
            raise ValueError("gpu-ensemble: count must be at least 1")
        self.spread = {str(k): float(v) for k, v in (spread or {}).items()}
        self.seed = int(seed)
        self.substep = float(substep) if substep else None
        self.device = device
        self.x0 = None if x0 is None else np.asarray(x0, dtype=np.float64)
        if isinstance(inputs, Mapping):                # {column index: signal}
            self.inputs = [str(inputs[k]) for k in sorted(inputs, key=lambda key: int(key))]
        else:
            self.inputs = [str(item) for item in (inputs or [])]
        if self.inputs and len(self.inputs) != m:
            raise ValueError(f"gpu-ensemble: {len(self.inputs)} inputs for a B with {m} columns")
        self.outputs = {str(name): dict(spec) for name, spec in (outputs or {}).items()}
        for name, spec in self.outputs.items():
            if not 0 <= int(spec.get("output", 0)) < p:
                raise ValueError(f"gpu-ensemble: output {name} refers to row {spec.get('output')} of a C with {p} rows")
        if instance_name:
            self.name = f"gpu-ensemble:{instance_name}"
        self._engine = None
        self._step_cache: dict[float, tuple[np.ndarray, np.ndarray]] = {}
        self._matrices: tuple[np.ndarray, np.ndarray] | None = None
        self.last_y: np.ndarray | None = None

    # -- construction -------------------------------------------------------------------------------------------------
    def _spread_matrices(self) -> tuple[np.ndarray, np.ndarray]:
        """Continuous A and B per instance (or shared when there is no spread)."""
        if not self.spread:
            return self.A, self.B
        rng = np.random.default_rng(self.seed)
        A = np.broadcast_to(self.A, (self.count, *self.A.shape)).copy()
        B = np.broadcast_to(self.B, (self.count, *self.B.shape)).copy()
        for key, sigma in self.spread.items():
            target = {"A": A, "B": B}.get(key)
            if target is None:
                raise ValueError(f"gpu-ensemble: spread applies to A or B, not {key}")
            target *= 1.0 + sigma * rng.standard_normal(target.shape)
        return A, B

    def _discretized(self, h: float) -> tuple[np.ndarray, np.ndarray]:
        from ..cluster.gpu import discretize
        key = round(h, 15)
        if key not in self._step_cache:
            A, B = self._matrices
            self._step_cache[key] = discretize(A, B, h)
        return self._step_cache[key]

    def _backend_and_device(self) -> tuple[str, int | None]:
        device = self.device
        if isinstance(device, str) and device.isdigit():
            device = int(device)
        if isinstance(device, int):
            from ..cluster.gpu import physical_to_visible
            return "cuda", physical_to_visible(device)
        if device in ("numpy", "cpu"):
            return "numpy", None
        assigned = os.environ.get("EMBEDDYN_GPU")      # set by a cluster node for the GPU it gave this adapter
        if assigned not in (None, "", "-1"):
            from ..cluster.gpu import physical_to_visible
            return ("cuda" if device == "cuda" else "auto"), physical_to_visible(int(assigned))
        return ("cuda" if device == "cuda" else "auto"), None

    def _build(self, h: float) -> None:
        from ..cluster.gpu import make_batch_lti
        self._matrices = self._spread_matrices()
        Ad, Bd = self._discretized(h)
        x0 = np.zeros((self.count, self.A.shape[0])) if self.x0 is None else \
            np.broadcast_to(self.x0, (self.count, self.A.shape[0])).copy()
        backend, device = self._backend_and_device()
        self._engine = make_batch_lti(Ad, Bd, self.C, self.D, x0, backend=backend, device=device)
        self._h = h

    # -- adapter ------------------------------------------------------------------------------------------------------
    def start(self, initial_signals: Mapping[str, float]) -> None:
        self._started = True

    def step(self, time_seconds: float, step_seconds: float, inputs: Mapping[str, Any]) -> StepResult:
        h = self.substep or step_seconds
        steps = max(1, int(round(step_seconds / h)))
        if not math.isclose(steps * h, step_seconds, rel_tol=1e-9, abs_tol=1e-15):
            raise ValueError(f"gpu-ensemble: step {step_seconds} s is not a multiple of substep {h} s")
        if self._engine is None:
            self._build(h)
        u = np.array([[float(inputs.get(name, 0.0) or 0.0) for name in self.inputs]] if self.inputs
                     else [[0.0] * self.B.shape[1]])
        y = self._engine.step(np.broadcast_to(u, (self.count, u.shape[1])), steps)
        self.last_y = y
        return StepResult(self._statistics(y), {"backend": self._engine.backend, "instances": self.count})

    def _statistics(self, y: np.ndarray) -> dict[str, float]:
        result: dict[str, float] = {}
        for name, spec in self.outputs.items():
            column = y[:, int(spec.get("output", 0))]
            stat = str(spec.get("stat", "mean")).lower()
            if stat == "mean":
                value = column.mean()
            elif stat == "std":
                value = column.std()
            elif stat == "min":
                value = column.min()
            elif stat == "max":
                value = column.max()
            elif stat == "instance":
                value = column[int(spec.get("instance", 0))]
            elif stat.startswith("p") and stat[1:].replace(".", "", 1).isdigit():
                value = np.percentile(column, float(stat[1:]))
            else:
                raise ValueError(f"gpu-ensemble: unknown statistic {stat}")
            result[name] = float(value)
        return result

    def stop(self) -> None:
        if self._engine is not None:
            self._engine.close()
            self._engine = None

    def checkpoint(self) -> object:
        if self._engine is None:
            return None
        return {"h": self._h, "x": self._engine.state().tolist()}

    def restore(self, checkpoint: object) -> None:
        if not checkpoint:
            return
        state = dict(checkpoint)
        if self._engine is None:
            self._build(float(state["h"]))
        self._engine.set_state(np.asarray(state["x"]))

    def capabilities(self) -> dict[str, bool]:
        return {"deterministic_step": True, "variable_step": True, "checkpoint": True, "real_time": True,
                "events": False}

    def health(self) -> dict[str, object]:
        return {"name": self.name, "healthy": True, "capabilities": self.capabilities(),
                "backend": self._engine.backend if self._engine else None, "instances": self.count}


def gpu_ensemble_kwargs(project, cfg) -> dict:
    options = dict(cfg.options)
    if "A" not in options or "B" not in options:
        raise ValueError(f"{cfg.name}: gpu-ensemble needs options A and B")
    return {
        "A": options["A"], "B": options["B"], "C": options.get("C"), "D": options.get("D"),
        "count": int(options.get("count", 1)), "spread": dict(options.get("spread") or {}),
        "seed": int(options.get("seed", 0)), "substep": options.get("substep"),
        "device": options.get("device", "auto"), "x0": options.get("x0"),
        "inputs": options.get("inputs"), "outputs": dict(options.get("outputs") or {}),
        "instance_name": cfg.name or "",
    }
