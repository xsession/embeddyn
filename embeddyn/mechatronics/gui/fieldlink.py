"""From a run to a field study and back: the first circle, a CT scan and the heat in its X-ray tube's anode.

A load case (loadcase.py) of a scan says when the beam was on, with which power and energy. That becomes the exposures of
SolidCraft's anode study, which solves the anode's cross-section in time. Two studies are kept in one design:

- **Scan**: the scan as it ran, for the temperatures of the focal spot, the track and the anode;
- **Fit**: the same scan again and again, until the anode is as hot as in a day's work. One scan warms a large anode by a few
  dozen kelvin only, and there radiation and the bearing cannot be told apart.

From the second one come three numbers of the Lab's tube (machines.ct_tube): the anode's heat capacity, the area it glows with
and the resistance of its bearing. With them the Lab's equation follows the field study beside the running scan.

The Lab gives the anode the tube's whole electric power, so the numbers are fitted to that; the X-rays' one percent is in them.
"""
from __future__ import annotations

import copy
import json
import math
import threading
import time
from pathlib import Path
from typing import Any, Callable, Mapping

import numpy as np

from .. import loadcase
from .mechanical import Mechanical, _safe_name, data_dir
from .rffield import run_study

SIGMA, KELVIN = 5.670374419e-8, 273.15
EMISSIVITY = 0.8                     # that the Lab's tube has: the fit gives its area
SCALE = np.array([1000.0, 0.01, 0.2])                                 # J/K, m^2 (area times emissivity), W/K
# A CT tube of a common size, the example of SolidCraft's own study. Take the numbers of your tube's data sheet instead.
TUBE: dict[str, Any] = {
    "anode": {"diameter_m": 0.2, "bore_diameter_m": 0.03, "track_diameter_m": 0.17, "rotation_hz": 150.0, "angle_deg": 7.0,
              "layers": [{"material": "tungsten", "thickness_m": 0.0015}, {"material": "molybdenum", "thickness_m": 0.012}, {"material": "graphite", "thickness_m": 0.03}],
              "emissivity_top": 0.35, "emissivity_bottom": 0.85, "emissivity_rim": 0.7},
    "focal_spot_m": [0.001, 0.001],
    # the housing with its oil and cooler of machines.ct_tube, as one: 12000 + 6000 J/K, 4 m^2 at 45 W/(m^2 K), its bearing
    "housing": {"heat_capacity_j_per_k": 18000.0, "cooling_w_per_k": 180.0, "bearing_w_per_k": 0.2},
    "ambient_c": 24.0,
}


# -- there -------------------------------------------------------------------------------------------------------------------
def exposures(case: Mapping[str, Any], kilovolt: float) -> list[dict[str, Any]]:
    """The beam's times in a load case, as the study wants them: a name, kV, mA, seconds and the pause after it."""
    found = [load for load in case["loads"] if load["statistic"] == "pulses"]
    if len(found) != 1:
        raise ValueError("the load case needs one load with the statistic pulses: the tube's electric power")
    rows = found[0]["pulses"]
    if not rows:
        raise ValueError("the beam was never on in this run")
    if len(rows) > 32:
        raise ValueError(f"{len(rows)} exposures: a study takes 32 at most")
    if any(row["mean"] <= 0 for row in rows):
        raise ValueError("the tube's power is above 0 while the beam is on")
    out = []
    for number, (row, after) in enumerate(zip(rows, [*rows[1:], None]), 1):
        pause = max(after["start_s"] - row["start_s"] - row["seconds"], 0.0) if after else 0.0
        out.append({"name": f"Exposure {number}", "kv": float(kilovolt), "ma": row["mean"] / kilovolt, "seconds": row["seconds"], "pause_s": pause})
    return out


def scan_setup(case: Mapping[str, Any], kilovolt: float = 120.0, tube: Mapping[str, Any] | None = None, cooldown_s: float = 600.0) -> dict[str, Any]:
    """The study of the scan as it ran."""
    return {**copy.deepcopy(dict(tube or TUBE)), "exposures": exposures(case, kilovolt), "repeats": 1, "cooldown_s": float(cooldown_s), "rating_s": []}


def fit_setup(scan: Mapping[str, Any], pause_s: float = 20.0, repeats: int = 24, cooldown_s: float = 3600.0) -> dict[str, Any]:
    """The same scan again and again, then a long cooldown."""
    setup = copy.deepcopy(dict(scan))
    setup["exposures"][-1]["pause_s"] = float(pause_s)
    return {**setup, "repeats": int(repeats), "cooldown_s": float(cooldown_s)}


def electric_energy(setup: Mapping[str, Any]) -> float:
    """The electrons' energy of all exposures [J], before X-rays and scattered electrons leave with their part."""
    return setup.get("repeats", 1) * sum(e["kv"] * e["ma"] * e["seconds"] for e in setup["exposures"])


def solve(mechanical: Mechanical, design: str, setups: Mapping[str, Mapping[str, Any]], replace: bool = False,
          stopped: Callable[[], bool] = lambda: False, progress: Callable[[dict[str, Any]], None] = lambda row: None) -> dict[str, dict[str, Any]]:
    """Solve anode studies in one new design; {study: result}. The same settings are not solved twice: their results are kept
    beside the design."""
    target = data_dir() / _safe_name(design if design.endswith(".sc") else f"{design}.sc")
    key, beside = loadcase.digest([SOLVED, setups]), target.with_suffix(".anode.json")
    if target.is_file():
        try:
            kept = json.loads(beside.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kept = {}
        if kept.get("hash") == key:
            return kept["results"]
        if not replace:
            raise FileExistsError(f"there is already a design {target.name} with other loads: choose another name, or replace it")
    if mechanical.running() and mechanical.design == target.name:
        raise ValueError(f"{target.name} is open in the SolidCraft window: close it first")
    results = {}
    with mechanical.session() as s:
        for name, setup in setups.items():
            if stopped():
                raise RuntimeError("the study was stopped")
            progress({"study": name})
            study = s.call("multiphysics.xray_anode.create", {"name": name, "setup": setup})["study"]["id"]
            run_study(s, study, stopped, lambda row, name=name: progress({**row, "study": name}))
            results[name] = s.call("multiphysics.xray_anode.result", {"id": study})["result"]
        part = target.with_name(f".{target.stem}.part.sc")
        s.save(part)
    part.replace(target)
    beside.write_text(json.dumps({"hash": key, "results": results}), encoding="utf-8")
    return results


SOLVED = "xray_anode_heat/1"


# -- back --------------------------------------------------------------------------------------------------------------------
def _power(setup: Mapping[str, Any], t: np.ndarray) -> np.ndarray:
    """The mean electric power between two times: exact, wherever an exposure begins."""
    begins, now = [], 0.0
    for _ in range(int(setup.get("repeats", 1))):
        for e in setup["exposures"]:
            begins.append((now, now + e["seconds"], e["kv"] * e["ma"]))
            now += e["seconds"] + e.get("pause_s", 0.0)
    corners = np.array([x for a, b, _ in begins for x in (a, b)])
    energy = np.cumsum([x for a, b, p in begins for x in (0.0, p * (b - a))])
    return np.diff(np.interp(t, corners, energy)) / np.diff(t)


def follow(values: np.ndarray, setup: Mapping[str, Any], t: np.ndarray, housing: np.ndarray, start: float) -> np.ndarray:
    """The Lab's equation of the anode at the times ``t`` [K]: one temperature, that glows and leaks into the housing."""
    capacity, glow, leak = values
    power, out = _power(setup, t), np.empty(len(t))
    x = out[0] = start
    for k in range(len(t) - 1):
        dt, wall = t[k + 1] - t[k], (housing[k] + housing[k + 1]) / 2
        slope = lambda y: (power[k] - glow * SIGMA * (y ** 4 - wall ** 4) - leak * (y - wall)) / capacity                 # noqa: E731, B023
        parts = max(1, math.ceil(dt * (4 * glow * SIGMA * x ** 3 + leak) / capacity / 0.1))
        h = dt / parts
        for _ in range(parts):
            a = slope(x)
            b = slope(x + h / 2 * a)
            c = slope(x + h / 2 * b)
            x += h / 6 * (a + 2 * b + 2 * c + slope(x + h * c))
        out[k + 1] = x
    return out


def _times(result: Mapping[str, Any], setup: Mapping[str, Any], points: int = 600) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Even times and what the study found there: the anode's mean and the housing [K]."""
    t, anode, housing = (np.asarray(result[k], dtype=float) for k in ("times_s", "anode_c", "housing_c"))
    hot = float(setup["repeats"]) * sum(e["seconds"] + e.get("pause_s", 0.0) for e in setup["exposures"])
    at = np.unique(np.concatenate([np.linspace(t[0], min(hot, t[-1]), points * 2 // 3), np.linspace(min(hot, t[-1]), t[-1], points // 3)]))
    return at, np.interp(at, t, anode) + KELVIN, np.interp(at, t, housing) + KELVIN


def compare(values: Mapping[str, float], setup: Mapping[str, Any], result: Mapping[str, Any]) -> dict[str, float]:
    """How far the Lab's equation is from a study, as parts of the anode's rise in it."""
    t, anode, housing = _times(result, setup)
    x = follow(np.array([values["anode"], values["glow_area"] * EMISSIVITY, 1 / values["bearing"]]), setup, t, housing, anode[0])
    rise = float(np.max(anode) - anode[0])
    return {"rise_k": rise, "worst": float(np.max(np.abs(x - anode))) / rise, "rms": float(np.sqrt(np.mean((x - anode) ** 2))) / rise, "peak": float(np.max(x) - np.max(anode)) / rise}


def fit(setup: Mapping[str, Any], result: Mapping[str, Any]) -> dict[str, float]:
    """The values of the Lab's tube that follow a study: Gauss-Newton with damping, on the logarithms (they stay above 0)."""
    t, anode, housing = _times(result, setup)
    apart = lambda p: follow(np.exp(p) * SCALE, setup, t, housing, anode[0]) - anode                                        # noqa: E731
    capacity = float(result["heat_capacity_j_per_k"])
    p = np.log(np.array([capacity, 0.03, 0.2]) / SCALE)
    miss, damp = apart(p), 1e-2
    for _ in range(40):
        jacobian = np.column_stack([(apart(p + 1e-4 * unit) - miss) / 1e-4 for unit in np.eye(3)])
        normal = jacobian.T @ jacobian
        step = np.linalg.solve(normal + damp * np.diag(np.diag(normal) + 1e-9), -jacobian.T @ miss)
        step = np.clip(step, -1, 1)
        after = apart(p + step)
        if after @ after < miss @ miss:
            p, miss, damp = p + step, after, damp / 5
            if np.max(np.abs(step)) < 1e-5:
                break
        else:
            damp *= 5
            if damp > 1e8:
                break
    found = np.exp(p) * SCALE
    return {"anode": round(float(found[0]), 3), "glow_area": round(float(found[1]) / EMISSIVITY, 6), "bearing": round(1 / float(found[2]), 4)}


def anode_circle(mechanical: Mechanical, case: Mapping[str, Any], design: str, kilovolt: float = 120.0, tube: Mapping[str, Any] | None = None,
                 replace: bool = False, stopped: Callable[[], bool] = lambda: False, progress: Callable[[dict[str, Any]], None] = lambda row: None) -> dict[str, Any]:
    """The whole way: a scan's load case, both studies, and the values for the Lab's CT."""
    scan = scan_setup(case, kilovolt, tube)
    again = fit_setup(scan)
    results = solve(mechanical, design, {"Scan": scan, "Fit": again}, replace, stopped, progress)
    values = fit(again, results["Fit"])
    seen = results["Scan"]
    return {"values": values, "electric_energy_j": electric_energy(scan), "exposures": scan["exposures"],
            "scan": {k: seen[k] for k in ("hottest_focal_c", "hottest_anode_c", "hottest_housing_c", "stored_peak_j", "passed")},
            "error": {"Scan": compare(values, scan, seen), "Fit": compare(values, again, results["Fit"])}, "notes": seen["notes"]}


class TubeStudy:
    """The whole way as one job in the background, for the Runs page: one at a time, and it can be stopped.
    (Its error is a "problem": an answer with an "error" is a request that failed.)"""

    def __init__(self, mechanical: Mechanical) -> None:
        self.mechanical = mechanical
        self.lock, self.stop = threading.Lock(), threading.Event()
        self.state: dict[str, Any] = {"state": "idle"}

    def status(self) -> dict[str, Any]:
        with self.lock:
            row = dict(self.state)
        if row["state"] == "running":
            row["seconds"] = round(time.time() - row["started"], 1)
        return row

    def start(self, case: Mapping[str, Any], design: str, kilovolt: float, replace: bool = False) -> dict[str, Any]:
        if not (math.isfinite(kilovolt) and 10 <= kilovolt <= 500):
            raise ValueError("the tube's voltage is 10 to 500 kV")
        if not design.strip():
            raise ValueError("give the design a name")
        scan_setup(case, kilovolt)                                            # what is wrong with the run is said at once
        name = _safe_name(design if design.endswith(".sc") else f"{design}.sc")
        with self.lock:
            if self.state["state"] == "running":
                raise ValueError(f"the study {self.state['design']} is running")
            self.stop.clear()
            self.state = {"state": "running", "run": case["run"], "design": name, "kilovolt": kilovolt, "started": time.time()}
        threading.Thread(target=self._work, args=(case, name, kilovolt, replace), daemon=True).start()
        return self.status()

    def cancel(self) -> dict[str, Any]:
        self.stop.set()
        return self.status()

    def _progress(self, row: dict[str, Any]) -> None:
        with self.lock:
            self.state["progress"] = row

    def _work(self, case: Mapping[str, Any], design: str, kilovolt: float, replace: bool) -> None:
        began = time.time()
        try:
            end = {"state": "done", "found": anode_circle(self.mechanical, case, design, kilovolt, None, replace, self.stop.is_set, self._progress)}
        except FileExistsError as error:
            end = {"state": "failed", "exists": True, "problem": str(error)}
        except Exception as error:                                           # noqa: BLE001 - shown on the page
            end = {"state": "cancelled"} if self.stop.is_set() else {"state": "failed", "problem": str(error)}
        with self.lock:
            self.state = {**self.state, **end, "seconds": round(time.time() - began, 1)}


FITTED = ("anode", "glow_area", "bearing")


def tubes(graph: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The parts of a project that take the fitted values, and the document of each."""
    from .partkinds import SUFFIX
    from .builder import parts_dir
    found = []
    for node in graph.get("nodes") or []:
        spec = node.get("spec") or {}
        made, model = (spec.get("options") or {}).get("made"), str(spec.get("model") or "").rpartition(":")[0]
        if node.get("kind") != "instance" or not made or not model:
            continue
        beside = (Path(str(graph.get("root") or ".")) / Path(model).expanduser()).parent
        doc = next((folder / f"{made}{SUFFIX}" for folder in (beside, parts_dir()) if (folder / f"{made}{SUFFIX}").is_file()), None)
        if doc is None:
            continue
        own = {str(row.get("name")): row.get("value") for row in json.loads(doc.read_text(encoding="utf-8")).get("values") or []}
        if set(FITTED) <= set(own):
            found.append({"node": node, "doc": doc, "made": made, "own": own})
    return found


def use_values(graph: dict[str, Any], values: Mapping[str, float]) -> dict[str, Any]:
    """The project with the fitted values in its tubes; what else was set on them stays: {graph, changed: [names]}."""
    from .partkinds import variant
    given = {k: float(values[k]) for k in FITTED}
    if not all(math.isfinite(v) and v > 0 for v in given.values()):
        raise ValueError("the values are above 0")
    graph = copy.deepcopy(graph)
    found = tubes(graph)
    if not found:
        raise ValueError("the open project has no tube with the values anode, glow_area and bearing: place the CT scanner twin of the library")
    for row in found:
        spec = row["node"]["spec"]
        cls = str(spec["model"]).rpartition(":")[2]
        both = {**(spec["options"].get("values") or {}), **given}
        spec["model"] = variant({"template": {"model": f"{row['doc'].parent / (row['made'] + '_part.py')}:{cls}"}, "nodeBase": row["made"]}, both, Path(str(graph.get("root") or ".")))
        spec["options"]["values"] = both
    return {"graph": graph, "changed": [row["node"]["id"] for row in found]}


def read_tube(path: Path | None) -> dict[str, Any] | None:
    """The data of a tube from a YAML or JSON file; what it leaves out is that of :data:`TUBE`."""
    if path is None:
        return None
    import yaml
    given = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    unknown = set(given) - {*TUBE, "limits", "backscatter_part"}
    if unknown:
        raise ValueError(f"{Path(path).name}: a tube has no {', '.join(sorted(unknown))}")
    return {**copy.deepcopy(TUBE), **given}
