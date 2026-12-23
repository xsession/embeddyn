"""The link between the RF / EMC workspace and SolidCraft's Multiphysics workspace.

From here to the CAD model: a patch antenna or the copper of an RF design becomes a SolidCraft design with named bodies
(board, ground, copper) and an **antenna study** set up in it: materials, ports, band. Any other design, such as an
enclosure, gets a study with a port where its noise source sits.

Back again: the study runs without the window (the companion's ``antenna_fdtd3d``, Maxwell's equations in 3-D), its run is
kept in the design file, and its scattering parameters are laid over the circuit model's, its field strength over an
emission limit, and the heat it leaves in the bodies goes into an airflow study, whose temperature the RF design can take.
"""
from __future__ import annotations

import math
import re
import threading
import time
from typing import Any, Callable

import numpy as np

from ...rf import limits
from ...rf.analysis import RFAnalysisError
from ...rf.design import layout
from ...rf.design.circuit import Circuit, DesignError, measure
from ...rf.models import RectangularPatchSpec, resolved_patch_geometry
from .mechanical import Mechanical, Session, _safe_name, data_dir

SOLVER = "antenna_fdtd3d"
LINES = ("MLIN", "MLOC", "MLSC", "MCLIN", "VIA")
MAX_COPPER = 120                       # bodies a study's case may hold, less the board and the ground
COPPER = 0.035e-3
POLL = 0.5


def _mm(values: Any) -> list[float]:
    return [round(float(v) * 1e3, 6) for v in values]


# -- models ------------------------------------------------------------------------------------------------------------------------
def patch_model(spec: RectangularPatchSpec) -> dict[str, Any]:
    """A probe-fed rectangular patch on its board, resonant along x."""
    g = resolved_patch_geometry(spec)
    h, l, w = spec.substrate_thickness_m, g["patch_length_m"], g["patch_width_m"]
    sl, sw, feed = g["substrate_length_m"] / 2, g["substrate_width_m"] / 2, g["feed_offset_m"]
    return {"boxes": [("board", (-sl, -sw, 0), (sl, sw, h)), ("ground", (-sl, -sw, -COPPER), (sl, sw, 0)),
                      ("patch", (-l / 2, -w / 2, h), (l / 2, w / 2, h + COPPER))],
            "vias": [], "dielectric": {"board": {"er": spec.dielectric_constant, "tand": spec.loss_tangent}},
            "ports": [{"name": "feed", "from": (feed, 0, 0), "to": (feed, 0, h), "z": spec.reference_impedance_ohms}],
            "start": g["sweep_low_hz"], "stop": g["sweep_high_hz"], "field": [spec.target_frequency_hz], "notes": [], "margin": 0.0}


def layout_model(doc: dict[str, Any]) -> dict[str, Any]:
    """The copper of an RF design made of microstrip, on its board, with its ports at the strips' ends."""
    c = Circuit(doc)
    other = [p["id"] for p in c.parts if p["type"] not in LINES]
    if other:
        raise DesignError("the field study takes microstrip only; these parts have no field model: " + ", ".join(other[:8])
                          + ". Check the lines around them as designs of their own")
    shape = layout.build(c)
    if len(shape["shapes"]) + len(shape["vias"]) > MAX_COPPER:
        raise DesignError(f"the layout has more than {MAX_COPPER} pieces of copper")
    if not shape["ports"]:
        raise DesignError("no port of the design lies on its copper")
    h, t = shape["substrate"]["h"], max(shape["substrate"]["t"], 5e-6)
    x0, y0, x1, y1 = shape["box"]
    pad = 8 * h
    ends = {(round(math.cos(p["turn"])), round(math.sin(p["turn"]))) for p in shape["ports"]}
    sides = [math.isclose(p["y"], y, abs_tol=1e-9) and (abs(round(math.sin(p["turn"]))) == 1) for p in shape["ports"] for y in (y0, y1)]
    # the board ends where the strips end, so that a port sits at its edge; elsewhere the ground reaches further
    ys = (y0, y1) if any(sides) and not any(abs(dx) for dx, _ in ends) else (y0 - pad, y1 + pad)
    xs = (x0, x1) if any(abs(dx) for dx, _ in ends) else (x0 - pad, x1 + pad)
    boxes = [("board", (xs[0], ys[0], 0), (xs[1], ys[1], h)), ("ground", (xs[0], ys[0], -t), (xs[1], ys[1], 0))]
    seen: dict[str, int] = {}
    for s in shape["shapes"]:
        points = np.array(s["points"])
        name = re.sub(r"[^A-Za-z0-9_]", "_", str(s["part"]))
        seen[name] = seen.get(name, 0) + 1
        name = f"cu_{name}" + (f"_{seen[name]}" if seen[name] > 1 else "")
        boxes.append((name, (*points.min(0), h), (*points.max(0), h + t)))
    ports = []
    for p in shape["ports"]:
        along_x = abs(round(math.cos(p["turn"]))) == 1
        ports.append({"name": f"port{p['n']}", "from": (p["x"], p["y"], 0), "to": (p["x"], p["y"], h), "z": p["z"],
                      "across": (0, p["w"], 0) if along_x else (p["w"], 0, 0)})
    sweep = c.sweep()
    start, stop = float(sweep[0]), float(sweep[-1])
    if stop / max(start, 1.0) > 12:
        start = stop / 12
    return {"boxes": boxes, "vias": [(f"via_{i + 1}", v["x"], v["y"], v["d"]) for i, v in enumerate(shape["vias"])], "h": h,
            "dielectric": {"board": {"er": shape["substrate"]["er"], "tand": shape["substrate"]["tand"]}}, "ports": ports,
            "start": start, "stop": stop, "field": [], "notes": list(shape["notes"]), "margin": 0.0}


def _revision(reply: dict[str, Any]) -> tuple[str, int]:
    return reply["study"]["id"], int(reply["study"]["revision"])


def build(mechanical: Mechanical, model: dict[str, Any], name: str, study: str, replace: bool = False) -> dict[str, Any]:
    """Write ``model`` as a SolidCraft design with its antenna study."""
    target = data_dir() / _safe_name(f"{name}.sc")
    if target.exists() and not replace:
        return {"exists": target.name}
    with mechanical.session() as s:
        for body, low, high in model["boxes"]:
            size = _mm(b - a for a, b in zip(low, high))
            s.call("solid.box", {"length": size[0], "width": size[1], "height": size[2], "corner": _mm(low), "body_name": body, "operation": "new"})
        for body, x, y, d in model["vias"]:
            s.call("solid.cylinder", {"diameter": round(d * 1e3, 6), "height": round(model["h"] * 1e3, 6), "base": _mm((x, y, 0)), "body_name": body, "operation": "new"})
        key, revision = _revision(s.call("multiphysics.antenna.create", {"name": study, "start_hz": model["start"], "stop_hz": model["stop"], "margin_mm": 1e3 * model["margin"]}))
        for body, d in model["dielectric"].items():
            key, revision = _revision(s.call("multiphysics.antenna.material", {"id": key, "expected_revision": revision, "bodies": [body],
                                             "material": {"kind": "dielectric", "relative_permittivity": d["er"], "loss_tangent": d["tand"]}}))
        for p in model["ports"]:
            key, revision = _port(s, key, revision, p)
        reply = s.call("multiphysics.antenna.set", {"id": key, "expected_revision": revision, "field_hz": model["field"]})
        issues = list(reply.get("issues") or [])
        s.save(target)
    return {"design": target.name, "study": key, "notes": [*model["notes"], *issues]}


def _port(s: Session, key: str, revision: int, p: dict[str, Any]) -> tuple[str, int]:
    params = {"id": key, "expected_revision": revision, "name": p["name"], "from_mm": _mm(p["from"]), "to_mm": _mm(p["to"]), "resistance_ohm": p["z"]}
    if any(p.get("across") or ()):
        params["across_mm"] = _mm(p["across"])
    return _revision(s.call("multiphysics.antenna.port", params))


def add_source(mechanical: Mechanical, design: str, args: dict[str, Any]) -> dict[str, Any]:
    """An emission study in a design that is there already: a noise source between two points of it."""
    path = mechanical._path(design)
    if path.suffix.lower() != ".sc":
        raise ValueError("open a STEP file in SolidCraft and save it as a design (.sc) first")
    if mechanical.running() and mechanical.design == path.name:
        raise ValueError(f"{path.name} is open in the SolidCraft window: close it first, or set the study up there")
    start, stop = float(args["start"]), float(args["stop"])
    points = [[float(v) / 1e3 for v in args[k]] for k in ("from", "to")]
    materials = {str(k): float(v) for k, v in (args.get("dielectric") or {}).items()}
    with mechanical.session(path.name) as s:
        key, revision = _revision(s.call("multiphysics.antenna.create", {"name": str(args.get("name") or "Emission"), "start_hz": start, "stop_hz": stop}))
        for body, er in materials.items():
            key, revision = _revision(s.call("multiphysics.antenna.material", {"id": key, "expected_revision": revision, "bodies": [body],
                                             "material": {"kind": "dielectric", "relative_permittivity": er, "loss_tangent": float(args.get("tand") or 0.02)}}))
        key, revision = _port(s, key, revision, {"name": "noise", "from": points[0], "to": points[1], "z": float(args.get("z") or 50)})
        s.call("multiphysics.antenna.set", {"id": key, "expected_revision": revision, "emission_points": 61})
        s.save(path)
    return {"design": path.name, "study": key, "notes": []}


# -- running -------------------------------------------------------------------------------------------------------------------------
class Runner:
    """One study at a time, in the background; its run is kept in the design."""

    def __init__(self, mechanical: Mechanical) -> None:
        self.mechanical = mechanical
        self.lock = threading.Lock()
        self.state: dict[str, Any] = {"state": "idle"}
        self.stop = threading.Event()

    def status(self) -> dict[str, Any]:
        with self.lock:
            row = dict(self.state)
        if row.get("state") == "running":
            row["seconds"] = round(time.time() - row["started"], 1)
        return row

    def start(self, design: str, study: str) -> dict[str, Any]:
        path = self.mechanical._path(design)
        if self.mechanical.running() and self.mechanical.design == path.name:
            raise ValueError(f"{path.name} is open in the SolidCraft window: run the study there, or close the window first")
        with self.lock:
            if self.state.get("state") == "running":
                raise ValueError(f"a study of {self.state['design']} is running")
            self.stop.clear()
            self.state = {"state": "running", "design": path.name, "study": study, "started": time.time()}
        threading.Thread(target=self._work, args=(path.name, study), daemon=True).start()
        return self.status()

    def cancel(self) -> dict[str, Any]:
        self.stop.set()
        return self.status()

    def _progress(self, row: dict[str, Any]) -> None:
        with self.lock:
            self.state["progress"] = row

    def _work(self, design: str, study: str) -> None:
        began = time.time()
        try:
            with self.mechanical.session(design) as s:
                run_study(s, study, self.stop.is_set, self._progress)
                s.save(self.mechanical._path(design))
            end = {"state": "done"}
        except Exception as error:                                                       # noqa: BLE001 - shown on the page
            end = {"state": "cancelled"} if self.stop.is_set() else {"state": "failed", "error": str(error)}
        with self.lock:
            self.state = {**self.state, **end, "seconds": round(time.time() - began, 1)}


def run_study(s: Session, study: str, stopped: Callable[[], bool] = lambda: False, progress: Callable[[dict[str, Any]], None] = lambda row: None) -> None:
    job = s.call("multiphysics.run.start", {"id": study})
    key = job.get("job_id") or job.get("id")
    asked = False
    while True:
        rows = s.call("multiphysics.run.status").get("jobs") or []
        row = next((r for r in rows if (r.get("job_id") or r.get("id")) == key), None)
        if row is None:
            raise RuntimeError("SolidCraft lost the run")
        if row.get("progress"):
            progress(row["progress"])
        if row["state"] == "succeeded":
            s.call("multiphysics.run.keep", {"job_id": key})
            return
        if row["state"] in ("failed", "cancelled"):
            raise RuntimeError(str(row.get("error") or row.get("message") or f"the run was {row['state']}"))
        if stopped() and not asked:
            s.call("multiphysics.run.cancel", {"job_id": key})
            asked = True
        time.sleep(POLL)


# -- results --------------------------------------------------------------------------------------------------------------------------
def studies(mechanical: Mechanical) -> list[dict[str, Any]]:
    """The antenna studies of a design, for the page's list; designs without one are listed too."""
    rows = []
    for d in mechanical.designs():
        if not d["name"].lower().endswith(".sc"):
            continue
        rows.append({"design": d["name"], "modified": d["modified"]})
    return rows


def open_design(mechanical: Mechanical, design: str) -> dict[str, Any]:
    found = mechanical.inspect(design)
    return {"design": found["name"], "bodies": [b["name"] for b in found["bodies"]],
            "studies": [r for r in found["studies"] if r.get("solver") == SOLVER]}


def result(mechanical: Mechanical, design: str, study: str, doc: dict[str, Any] | None = None) -> dict[str, Any]:
    """A study's latest run, with the circuit model's answer beside it when ``doc`` is the design it was made from."""
    reply = mechanical.execute(design, "multiphysics.antenna.result", {"id": study})
    r = reply["result"]
    f = np.array(r["frequency_hz"])
    s = {k: np.array(v[0]) + 1j * np.array(v[1]) for k, v in r["s"].items()}
    db = lambda v: np.maximum(20 * np.log10(np.maximum(np.abs(v), 1e-9)), -120).round(3).tolist()                          # noqa: E731
    out = {"design": design, "study": study, "run": reply["run_id"], "f": f.tolist(), "db": {k: db(v) for k, v in s.items()},
           "s11": [s["s11"].real.round(6).tolist(), s["s11"].imag.round(6).tolist()] if "s11" in s else None,
           "z0": r["ports"][0]["resistance_ohm"], "best": r["best_match"], "fields": r["fields"], "emission": r["emission"], "power": r["power_w"],
           "grid": r["grid"], "notes": [*r["notes"], *_power_notes(r["fields"], r["power_w"])], "touchstone": reply.get("touchstone"), "file": f"{design.rsplit('.', 1)[0]}.s{len(r['ports'])}p"}
    if doc:
        c = Circuit(doc)
        if len(c.ports) == len(r["ports"]):
            answer = c.solve(f, noise=False)
            out["circuit"] = {k: measure(answer, f"{k}_db").round(3).tolist() for k in s}
    return out


def _power_notes(fields: list[dict[str, Any]], power: float) -> list[str]:
    """Where a power figure is the small difference of two large ones, it says little."""
    return [f"At {x['frequency_hz'] / 1e9:.4g} GHz only {100 * x['accepted_w'] / power:.2g} % of the power enters the design, and the heat and the radiated power "
            f"add up to {x['balance']:.2g} times that: gain and efficiency are not reliable there."
            for x in fields if abs(x["balance"] - 1) > 0.15]


def _limit_at(points: list[dict[str, Any]], f: np.ndarray) -> np.ndarray:
    x, y = np.log10([p["frequency_hz"] for p in points]), np.array([p["limit"] for p in points], dtype=float)
    out = np.full(f.shape, np.nan)
    for i in range(0, len(x) - 1):
        inside = (np.log10(f) >= x[i]) & (np.log10(f) <= x[i + 1]) & (x[i + 1] > x[i])
        value = y[i] + (y[i + 1] - y[i]) * (np.log10(f) - x[i]) / max(x[i + 1] - x[i], 1e-12)
        out = np.where(inside, np.fmin(out, value), out)
    return out


def emission(emitted: dict[str, Any], power: float, args: dict[str, Any], z0: float = 50.0) -> dict[str, Any]:
    """The field strength of a clock or a signal of a given level at the study's distance, against a limit line.

    The study gives the field for a source able to deliver ``power``; the field follows the square root of what the real
    source can deliver. A clock is a trapezoid: its harmonics fall with 1/n, and faster above 1/(pi x rise time)."""
    grid = np.array([p["frequency_hz"] for p in emitted["points"]], dtype=float)
    field = np.array([p["field_v_per_m"] for p in emitted["points"]], dtype=float)
    if len(grid) < 2:
        raise ValueError("the study was run without emission points")
    if args.get("kind") == "level":
        f = grid
        volts = np.full(f.shape, 10 ** (float(args["dbuv"]) / 20) * 1e-6 * 2)                          # rms into 50 ohm → open circuit
    else:
        clock, swing, rise, duty = float(args["clock"]), float(args["volts"]), float(args["rise"]), float(args.get("duty") or 0.5)
        if not (clock > 0 and swing > 0 and rise > 0 and 0 < duty < 1):
            raise ValueError("a clock needs its frequency, swing, rise time and a duty between 0 and 1")
        n = np.arange(max(1, math.ceil(grid[0] / clock)), math.floor(grid[-1] / clock) + 1)[:2000]
        if not len(n):
            raise ValueError("no harmonic of the clock lies in the study's band")
        f = n * clock
        edge = np.minimum(1.0, 1.0 / (np.pi * f * rise))                                                # the envelope: a real edge has no exact nulls
        peak = 2 * swing * duty * np.abs(np.sinc(n * duty)) * edge
        if abs(duty - 0.5) < 1e-6:                                                                     # a real clock is never exactly even
            peak = np.maximum(peak, 2 * swing * np.minimum(duty * 0.02, 1 / (np.pi * n)) * edge)
        volts = peak / math.sqrt(2)
    available = volts ** 2 / (4 * z0)
    level = 20 * np.log10(np.maximum(np.interp(f, grid, field) * np.sqrt(available / power), 1e-12) * 1e6) + float(args.get("reflection_db", 6.0))
    out: dict[str, Any] = {"f": f.tolist(), "level": level.round(2).tolist(), "distance": emitted["distance_m"]}
    line = limits.LIMITS.get(str(args.get("limit") or ""))
    if line:
        if line["points"][0]["unit"] != "dBuV/m":
            raise ValueError("a field strength is compared with a radiated limit")
        there = float(re.search(r"(\d+)m$", str(args["limit"])).group(1))                               # type: ignore[union-attr]
        at = _limit_at(line["points"], f) + 20 * math.log10(there / emitted["distance_m"])
        margin = at - level
        known = np.isfinite(margin)
        out |= {"limit": [None if not np.isfinite(v) else round(float(v), 2) for v in at], "title": line["title"]}
        if known.any():
            k = int(np.nanargmin(margin))
            out |= {"margin": round(float(margin[k]), 2), "worst_hz": float(f[k]), "pass": bool(margin[k] >= 0)}
        if known.any() and (~known).any():                 # the verdict speaks only for the frequencies the line covers
            rest = np.where(known, -np.inf, level)
            j = int(np.argmax(rest))
            out["unjudged"] = {"from_hz": float(f[known].min()), "to_hz": float(f[known].max()), "level": round(float(rest[j]), 2), "at_hz": float(f[j])}
    return out


def still_air(size_m: list[float], watts: float, ambient_c: float, emissivity: float = 0.9) -> float:
    """Mean surface temperature of a box in still air, lying flat: natural convection from its faces, and radiation."""
    x, y, z = (max(float(v), 1e-6) for v in size_m)
    top, side, ambient = x * y, 2 * (x + y) * z, ambient_c + 273.15
    long = top / (2 * (x + y)) * 4

    def lost(surface: float) -> float:
        rise = surface - ambient
        convected = rise * (1.32 * (rise / long) ** 0.25 * top + 0.59 * (rise / long) ** 0.25 * top + 1.42 * (rise / max(z, 1e-3)) ** 0.25 * side)
        return convected + emissivity * 5.670374e-8 * (2 * top + side) * (surface ** 4 - ambient ** 4)
    low, high = ambient, ambient + 5000.0
    for _ in range(80):
        middle = (low + high) / 2
        low, high = (middle, high) if lost(middle) < watts else (low, middle)
    return low - 273.15


def heat(mechanical: Mechanical, args: dict[str, Any]) -> dict[str, Any]:
    """The heat a study found in the bodies, for the power really sent in, and the mean temperature it gives in still air."""
    design, watts, ambient = str(args["design"]), float(args.get("power") or 1), float(args.get("ambient") if args.get("ambient") is not None else 25)
    if not (watts > 0 and -80 <= ambient <= 200):
        raise ValueError("a power above 0 and an air temperature from -80 to 200 degrees")
    r = result(mechanical, design, str(args["study"]))
    if not r["fields"]:
        raise ValueError("the study has no field frequency, so it holds no heat")
    worst = max(r["fields"], key=lambda x: sum(x["heat_w"].values()))
    rows = {k: v * watts / r["power"] for k, v in worst["heat_w"].items()}
    for name, extra in (args.get("extra") or {}).items():
        if not (math.isfinite(float(extra)) and float(extra) >= 0):
            raise ValueError(f"{name}: watts, 0 or more")
        rows[name] = rows.get(name, 0.0) + float(extra)
    total = sum(rows.values())
    boxes = [b["bbox"] for b in mechanical.execute(design, "inspect.measure", {})["bodies"]]
    low, high = np.min([b["min"] for b in boxes], axis=0), np.max([b["max"] for b in boxes], axis=0)
    board = still_air(((high - low) / 1e3).tolist(), total, ambient)
    return {"board": round(board, 2), "total": total, "bodies": [{"name": k, "heat_w": v} for k, v in rows.items()], "frequency_hz": worst["frequency_hz"],
            "title": f"{board:.0f} °C on average, {total:.3g} W of heat",
            "notes": ["An estimate for the whole design as one flat box in still air, with radiation. A small hot part runs hotter than this average."]}


def airflow(mechanical: Mechanical, design: str, study: str) -> dict[str, Any]:
    """An airflow study in the same design that takes this study's heat; its boundaries are set in SolidCraft."""
    path = mechanical._path(design)
    if mechanical.running() and mechanical.design == path.name:
        raise ValueError(f"{path.name} is open in the SolidCraft window: close it first, or link the heat there")
    with mechanical.session(path.name) as s:
        key, revision = _revision(s.call("multiphysics.model.create", {"name": "Heat of the radio losses", "analysis": "external", "margin_mm": 20}))
        key, revision = _revision(s.call("multiphysics.model.heat", {"id": key, "expected_revision": revision, "enabled": True, "buoyancy": True}))
        key, revision = _revision(s.call("multiphysics.model.surroundings", {"id": key, "expected_revision": revision, "breeze_m_per_s": 0}))
        reply = s.call("multiphysics.model.light_heat", {"id": key, "expected_revision": revision, "from": study})
        s.save(path)
    return {"design": path.name, "study": key, "notes": list(reply.get("issues") or [])}


__all__ = ["airflow", "heat", "still_air", "RFAnalysisError", "Runner", "add_source", "build", "emission", "layout_model", "open_design", "patch_model", "result", "run_study", "studies"]
