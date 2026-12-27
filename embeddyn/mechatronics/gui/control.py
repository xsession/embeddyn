"""The Lab's Control workspace (control.js): a plant and a controller designed for it (controlkit.py), kept as
``<id>.control.yaml`` in a ``controls/`` folder: your own (``$EMBEDDYN_CONTROLS_DIR``, else ``controls/`` in the Studio's
data folder), a private library's, or the examples (examples/mechatronics/controls). A saved design is two schematic
parts: the controller (``control_<id>``, a sampled DiscreteController) and its plant (``controlplant_<id>``)."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from .. import controlkit, encoders, libraries
from ..devboards import EXAMPLES

SUFFIX = ".control.yaml"
CONTROLLER_PART = "control_"
PLANT_PART = "controlplant_"
_ID = re.compile(r"^[a-z][a-z0-9_]*$")


def controls_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_CONTROLS_DIR")
    if configured:
        return Path(configured).expanduser()
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir / "controls"


def folders() -> list[Path]:
    out: list[Path] = []
    for place in [controls_dir(), *(x.folder("controls") for x in libraries.libraries()), EXAMPLES / "controls"]:
        if place not in out:
            out.append(place)
    return out


def files() -> list[Path]:
    out, seen = [], set()
    for place in folders():
        try:
            found = sorted(place.glob(f"*{SUFFIX}"))
        except OSError:
            continue
        for path in found:
            key = path.name[: -len(SUFFIX)]
            if key not in seen:
                seen.add(key)
                out.append(path)
    return out


def path_of(design_id: str) -> Path | None:
    return next((p for p in files() if p.name[: -len(SUFFIX)] == design_id), None)


def mine(path: Path) -> bool:
    place = Path(path).resolve().parent
    return place == controls_dir().resolve() or any(x.folder("controls").resolve() == place for x in libraries.libraries(plugins=False))


def read(path: Path) -> dict[str, Any]:
    try:
        doc = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as error:
        raise controlkit.ControlError(f"{path}: {error}") from error
    if not isinstance(doc, dict):
        raise controlkit.ControlError(f"{path}: not a design")
    doc.setdefault("id", Path(path).name[: -len(SUFFIX)])
    return doc


def status() -> dict[str, Any]:
    rows = []
    for path in files():
        row = {"id": path.name[: -len(SUFFIX)], "name": path.name, "file": str(path), "mine": mine(path)}
        try:
            doc = read(path)
            row.update(name=doc.get("name") or row["id"], controller=(doc.get("controller") or {}).get("kind", "pid"))
        except controlkit.ControlError as error:
            row["error"] = str(error)
        rows.append(row)
    from ..boardkit import actuators
    try:
        actuators.register()
        rotary = [{"id": r["id"], "name": r["name"]} for r in actuators.listing() if not r.get("error") and r.get("type") == "rotary"]
    except Exception:                                  # noqa: BLE001 - the actuators are a convenience here
        rotary = []
    from .. import motors
    return {"designs": rows, "folder": str(controls_dir()), "actuators": rotary,
            "motors": [{"id": k, "name": v[1], "kind": motors.KINDS[v[0]]["title"],
                        **({"operating": {"name": motors.OPERATING[v[0]][0], "unit": motors.OPERATING[v[0]][1],
                                          "default": motors.OPERATING[v[0]][3] if motors.OPERATING[v[0]][3] is not None else v[3].get("frequency", 50.0)}}
                           if v[0] in motors.OPERATING else {})} for k, v in motors.PRESETS.items()],
            "templates": [{"id": k, "title": t, "parameters": [{"name": n, "title": tt, "default": d, "unit": u} for n, tt, d, u in f], "unit": unit}
                          for k, (t, f, unit) in controlkit.TEMPLATES.items()],
            "imc": list(controlkit.IMC),
            "encoders": {"kinds": encoders.KINDS, "common": encoders.COMMON, "speeds": encoders.SPEEDS,
                         "presets": {k: {**v, **{"counts": encoders.counts_per_unit(encoders.normal({"preset": k}))}} for k, v in encoders.PRESETS.items()}}}


def open_design(design_id: str) -> dict[str, Any]:
    path = path_of(design_id)
    if path is None:
        raise ValueError(f"no control design {design_id!r}")
    return {"doc": read(path), "file": str(path), "mine": mine(path)}


def compute(body: dict[str, Any]) -> dict[str, Any]:
    doc = dict(body.get("doc") or {})
    result = controlkit.analyse(doc)
    ctrl = _controller(result)
    name, title = str(doc.get("id") or "controller"), str(doc.get("name") or "")
    result["code"] = {key: make(name, ctrl, _limits(doc), title) for key, (_, _, make) in controlkit.CODE.items()}
    sensor = doc.get("sensor") or {}
    if sensor and sensor.get("kind", sensor.get("preset")) not in (None, "", "none"):
        from .. import encodercode
        measured = "speed" if controlkit.measures(doc.get("plant") or {}) == "speed" else "position"
        Ts = float(result["controller"]["Ts"])
        glue = {"rust": f"// Every {Ts:g} s: feed the encoder (from_count, from_hall, ...), then\n"
                        f"// let y = enc.sample(now); let u = ctrl.step(reference, {'y' if measured == 'speed' else 'enc.position'});",
                "typescript": f"// Every {Ts:g} s: feed the encoder (fromCount, fromHall, ...), then\n"
                              f"// const y = enc.sample(now); const u = ctrl.step(reference, {'y' if measured == 'speed' else 'enc.position'});",
                "c": f"/* Every {Ts:g} s: feed the encoder (..._from_count, ..._from_hall, ...), then\n"
                     f" * float y = ..._sample(&enc, now); float u = ..._step(&ctrl, reference, {'y' if measured == 'speed' else 'enc.position'}); */"}
        for key, make in encodercode.CODE.items():
            result["code"][key] += "\n\n" + glue[key] + "\n" + make(f"{name} encoder", sensor, Ts)
    return result


def _controller(result: dict[str, Any]) -> controlkit.Controller:
    c = result["controller"]
    return controlkit.Controller(np.array(c["A"], dtype=float).reshape(len(c["A"]), -1) if c["A"] else np.zeros((0, 0)),
                                 np.array(c["B"], dtype=float).reshape(-1, 2) if c["B"] else np.zeros((0, 2)),
                                 np.array(c["C"], dtype=float).reshape(1, -1) if c["C"] and c["C"][0] else np.zeros((1, 0)),
                                 np.array(c["D"], dtype=float), list(c["integrators"]), list(c["states"]), float(c["Ts"]), c["kind"], c["gains"])


def _limits(doc: dict[str, Any]) -> list[float | None]:
    limits = list((doc.get("test") or {}).get("limits") or [])
    plant = doc.get("plant") or {}
    if not limits and (plant.get("actuator") or plant.get("motor")):
        try:
            limits = (controlkit.from_actuator(str(plant["actuator"])) if plant.get("actuator") else
                      controlkit.from_motor(str(plant["motor"]), None if plant.get("operating") in (None, "") else float(plant["operating"]),
                                            float(plant.get("load") or 0.0)))["limits"]
        except controlkit.ControlError:
            limits = []
    return [None if v in (None, "") else float(v) for v in (limits + [None, None])[:2]]


def save(body: dict[str, Any]) -> dict[str, Any]:
    doc = dict(body.get("doc") or {})
    design_id = str(doc.get("id") or "").strip()
    if not _ID.match(design_id):
        raise ValueError(f"the id {design_id!r}: small letters, digits and _, starting with a letter")
    if not str(doc.get("name") or "").strip():
        raise ValueError("give the design a name")
    controlkit.analyse(doc)                         # refuse what does not compute
    place = controls_dir()
    library = body.get("library")
    if library:
        found = libraries.find(str(library))
        if found is None:
            raise ValueError(f"no library {library!r}")
        place = found.folder("controls")
    place.mkdir(parents=True, exist_ok=True)
    path = place / f"{design_id}{SUFFIX}"
    keep = {k: doc[k] for k in ("id", "name", "text", "plant", "sample_time", "method", "controller", "sensor", "test") if k in doc}
    if not (keep.get("sensor") or {}).get("kind") and not (keep.get("sensor") or {}).get("preset"):
        keep.pop("sensor", None)
    path.write_text("# A control design of embeddyn's Control workspace.\n" + yaml.safe_dump(keep, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return {"saved": str(path), "id": design_id, **status()}


def delete(body: dict[str, Any]) -> dict[str, Any]:
    path = path_of(str(body.get("id") or ""))
    if path is None:
        raise ValueError("no such design")
    if not mine(path):
        raise ValueError("it comes with embeddyn: it is not deleted here")
    path.unlink()
    return {"deleted": str(path), **status()}


# --- on the schematic --------------------------------------------------------------------------------------------------

def _flat(m: Any) -> list[float]:
    return [float(v) for v in np.asarray(m, dtype=float).ravel()]


def parts() -> list[dict[str, Any]]:
    """Each saved design as two parts: its controller and its plant."""
    from .parts import _plant_part
    out = []
    for path in files():
        try:
            doc = read(path)
            result = controlkit.analyse(doc)
        except Exception:                              # noqa: BLE001 - a broken design is not a part
            continue
        c, p = result["controller"], result["plant"]["continuous"]
        n = len(c["A"])
        lo, hi = _limits(doc)
        name = str(doc.get("name") or doc["id"])
        ctrl = _plant_part("embeddyn.mechatronics.plants:DiscreteController", CONTROLLER_PART + doc["id"], f"{name}: controller", "Controllers", "firmware", "chip",
                           f"The {c['kind'].upper()} controller of the control design {name}, sampled every {c['Ts']:g} s: reference and measured in, command out.")
        ctrl["template"]["options"]["parameters"] = {"n": n, "a": _flat(c["A"]) if n else [], "b": _flat(c["B"]) if n else [], "c": _flat(c["C"]) if n else [],
                                                     "d": _flat(c["D"]), "period": c["Ts"], "minimum": -1e9 if lo is None else lo,
                                                     "maximum": 1e9 if hi is None else hi, "integrators": c["integrators"]}
        ctrl["template"]["options"]["control"] = ctrl["id"]
        unit = result["plant"]["unit"]
        for port in ctrl["ports"]:
            port["unit"] = {"reference": unit, "measured": unit, "error": unit}.get(port["name"], "")
        ctrl["parameters"] = dict(ctrl["template"]["options"]["parameters"])
        ctrl["control"] = doc["id"]
        ctrl["nodeBase"] = f"{doc['id']}_ctrl"
        m = len(p["A"])
        plant = _plant_part("embeddyn.mechatronics.plants:StateSpacePlant", PLANT_PART + doc["id"], f"{name}: plant", "Mechanical", "mechanical", "gear",
                            f"The plant of the control design {name} as a state space"
                            + (" (its dead time is left out here)" if result["plant"]["dead_time"] else "") + ".")
        plant["template"]["options"]["parameters"] = {"n": m, "a": _flat(p["A"]), "b": _flat(p["B"]), "c": _flat(p["C"]), "d": float(np.asarray(p["D"]).ravel()[0])}
        plant["template"]["options"]["control"] = plant["id"]
        plant["template"]["options"]["max_step"] = min(1e-4, c["Ts"] / 10)
        for port in plant["ports"]:
            port["unit"] = unit if port["name"] == "output" else ""
        plant["parameters"] = dict(plant["template"]["options"]["parameters"])
        plant["control"] = doc["id"]
        plant["nodeBase"] = f"{doc['id']}_plant"
        out += [ctrl, plant]
    return out
