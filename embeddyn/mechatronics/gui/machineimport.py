"""A whole machine from its CAD and the settings of its firmware: "Import a machine" of the Lab.

    python -m embeddyn.mechatronics.gui.machineimport <STEP, zip, GLB or a folder> [printer.cfg or a list of $$] [--name "My printer"] [--save]

:func:`opened` reads the CAD (SolidCraft makes a GLB of a STEP file), machinecad.py finds what moves, machinefirmware.py reads the firmware's
settings, and :func:`drafted` puts both together: a mechanism with weights, drives and cables, and a system in which an emulated controller
runs it. What was found, and what was only guessed, stands in ``notes``. :func:`saved` writes it: the models of the links to the machines
folder (openmachines.data_dir), the controller beside them, and the parts to the library, where the editors of the Lab can change everything.

    {"path", "settings", "name", "control": auto | klipper | grbl | sweep, "turn": 3 x 3, "flip": ["x", "y"], "links": {assembly: link},
     "programs": {board: what it runs} (machineprograms.py), "wires": [[pin, pin]],
     "joints": {link: {parent, joint, axis, low, high}}}                                  what a person can say (``given``)

What is **not** read off the CAD: what the heaters and fans do, how strong the motors are, what a light cuts. Those are usual values.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable

import numpy as np

from .. import works
from ..devboards import EXAMPLES
from . import machinecad, machinefirmware, machineprograms, openmachines
from .builder import BuilderError

CADS = (".step", ".stp", ".zip", ".glb")
SETTINGS = (".cfg", ".txt", ".settings", ".nc", ".gcode", ".conf")
CONTROLS = ("auto", "klipper", "grbl", "sweep")
ALONG = {"x": ("x", 1), "y": ("z", -1), "z": ("y", 1)}               # an axis of the machine: the axis here, and which way (y goes to the back)
DARK, STEEL = "#3a4049", "#c9ced6"
_LOCK = threading.Lock()
_OPEN: dict[str, dict[str, Any]] = {}                                # what is being imported, by its path; the last few


# -- files --------------------------------------------------------------------------------------------------------------------
def look(path: str | Path) -> dict[str, Any]:
    """The CAD and the settings in a file or a folder: {cad, settings, others}"""
    place = Path(str(path)).expanduser()
    if not place.exists():
        raise ValueError(f"there is no file or folder {place}")
    if place.is_file():
        if place.suffix.lower() not in CADS:
            raise ValueError(f"{place.name}: a machine comes as {', '.join(CADS)}, or as a folder with one in it")
        return {"cad": str(place.resolve()), "settings": "", "others": [], "programs": []}
    files = []
    for file in place.rglob("*"):
        if len(files) > 20_000:
            break
        if file.is_file() and not any(p.startswith(".") for p in file.relative_to(place).parts):
            files.append(file)
    cads = sorted((f for f in files if f.suffix.lower() in CADS and f.stat().st_size > 2000), key=lambda f: (_whole(f), f.stat().st_size), reverse=True)
    cads = [f for f in cads if f.suffix.lower() != ".zip" or _has_step(f)]
    if not cads:
        raise ValueError(f"there is no {', '.join(CADS)} in {place}")
    said = [f for f in files if f.suffix.lower() in SETTINGS and f.stat().st_size < 2_000_000 and machinefirmware.kind_of(f)]
    said.sort(key=lambda f: (f.name.lower() != "printer.cfg", len(f.parts), f.name))
    return {"cad": str(cads[0].resolve()), "settings": str(said[0].resolve()) if said else "", "others": [str(f.resolve()) for f in [*cads[1:9], *said[1:9]]], "programs": machineprograms.files(place, files)}


def _whole(file: Path) -> bool:
    return bool(re.search(r"assembl|complete|full|master|machine", file.stem, re.I))


def _has_step(file: Path) -> bool:
    import zipfile
    try:
        with zipfile.ZipFile(file) as archive:
            return any(n.lower().endswith((".step", ".stp")) for n in archive.namelist())
    except (zipfile.BadZipFile, OSError):
        return False


def _made_from(cad: Path) -> Path:
    """Where the GLB of a STEP file is kept: beside it, for it is large and takes minutes; else with the machines."""
    folder = cad.parent / ".embeddyn"
    try:
        folder.mkdir(exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            pass
    except OSError:
        folder = openmachines.data_dir() / ".cad"
        folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{cad.name}.glb"


def opened(cad: Path, say: Callable[[str], None] = lambda text: None) -> list[machinecad.Body]:
    """The bodies of a CAD file."""
    if cad.suffix.lower() == ".glb":
        ready = cad
    else:
        ready = _made_from(cad)
        if not ready.is_file() or ready.stat().st_mtime < cad.stat().st_mtime:
            if shutil.disk_usage(ready.parent).free < 2 * cad.stat().st_size + 200_000_000:
                raise ValueError(f"there is too little room beside {cad.name} for what is made of it")
            with tempfile.TemporaryDirectory(prefix="machine-", dir=ready.parent) as folder:
                openmachines.converted(cad, Path(folder), say).replace(ready)
    say("reading the bodies")
    try:
        bodies = [b for b in openmachines.parts(ready) if len(b[1]) and len(b[2])]
    except (KeyError, IndexError, ValueError, UnicodeDecodeError) as error:
        raise ValueError(f"{cad.name} is no GLB that can be read: {error}") from error
    if not bodies:
        raise ValueError(f"there is no body in {cad.name}")
    return bodies


# -- from what was found to a machine that runs ----------------------------------------------------------------------------------
def _slug(text: str, fallback: str = "machine") -> str:
    out = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40].strip("_")
    return out if out and out[0].isalpha() else f"{fallback}_{out}".strip("_")


def _place(draft: dict[str, Any], link: str) -> np.ndarray:
    return np.array(next(q for q in draft["links"] if q["name"] == link)["at"], dtype=float)


def _above(draft: dict[str, Any], link: str) -> list[str]:
    by, out = {q["name"]: q for q in draft["links"]}, []
    while link:
        out.append(link)
        link = by[link]["parent"]
    return out


def _range(link: dict[str, Any]) -> tuple[float, float]:
    return min(float(link["low"]), 0.0) if "guides" in link else float(link["low"]), max(float(link["high"]), 0.0) if "guides" in link else float(link["high"])


def machine_axes(draft: dict[str, Any], bodies: list[machinecad.Body]) -> dict[str, Any]:
    """Which joint is x, y and z, what has the tool and what it works on: {tool, table, tip, top, joints: {x: {link, way}}}"""
    slides = [q for q in draft["links"] if q["joint"] == "slide"]
    tip = draft["tip"]
    by_depth = sorted(slides, key=lambda q: -len(_above(draft, q["name"])))
    tool = tip["link"] if tip else by_depth[0]["name"] if by_depth else "frame"
    chain = _above(draft, tool)
    joints = {}
    for axis, (along, way) in ALONG.items():
        rows = [q for q in slides if q["axis"] == along]
        best = next((q for q in rows if q["name"] in chain), rows[0] if rows else None)
        if best is not None:
            joints[axis] = {"link": best["name"], "way": way if best["name"] in chain else -way, "tool": best["name"] in chain}
    carried = [q["link"] for q in joints.values() if not q["tool"]]
    table = max(carried, key=lambda n: len(_above(draft, n)), default="frame")
    return {"tool": tool, "table": table, "tip": tip["at"] if tip else None, "kind": tip["kind"] if tip else "", "top": machinecad.table_top(bodies, draft, table) if table != "frame" else None,
            "bed": _bed(bodies, draft, tip["at"]) if tip and table == "frame" else None, "joints": joints}


def _bed(bodies: list[machinecad.Body], draft: dict[str, Any], tip: list[float]) -> float | None:
    """How high the bed is on a machine whose table stands still: the upper side of the large plate below the tool."""
    top = machinecad.table_top(bodies, draft, "frame")
    return top["high"][1] if top and all(top["low"][k] < tip[k] < top["high"][k] for k in (0, 2)) and top["high"][1] < tip[1] else None


def _fitted(draft: dict[str, Any], axes: dict[str, Any], settings: dict[str, Any], flip: list[str], notes: list[str], told: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Where each joint stands at 0 of its axis: {axis: {link, zero, way, high}}; the joints get the room that the settings ask for.
    ``told``: what a person said of the joints; its travel lies in the middle of the limits they gave."""
    out = {}
    by = {q["name"]: q for q in draft["links"]}
    for axis, said in settings["axes"].items():
        row = axes["joints"].get(axis)
        if row is None:
            notes.append(f"Nothing in the CAD slides along {axis} of the machine: the controller moves it, but one does not see it.")
            continue
        link, way, high = by[row["link"]], row["way"] * (-1 if axis in flip else 1), float(said["high"])
        low_end, high_end = _range(link)
        k = "xyz".index(ALONG[axis][0])
        middle = None
        if axes["tip"] and axes["top"]:
            sign = 1 if row["tool"] else -1                         # moving the table the other way is the same as moving the tool
            if axis == "z":
                gap = axes["tip"][1] - axes["top"]["high"][1]
                zero = -gap if row["tool"] else gap
                middle = zero + way * high / 2
            else:
                middle = sign * ((axes["top"]["low"][k] + axes["top"]["high"][k]) / 2 - axes["tip"][k])
        reach = (float(link.get("guide_low", low_end)), float(link.get("guide_high", high_end)))
        if middle is None or not reach[0] - 0.15 * high <= middle <= reach[1] + 0.15 * high:
            middle = (low_end + high_end) / 2 if high_end - low_end >= 0.97 * high else sum(reach) / 2
        said_so = {"low", "high"} <= set((told or {}).get(link["name"]) or {}) and axis != "z"
        if said_so:
            middle, reach = (low_end + high_end) / 2, (low_end, high_end)
        zero = middle - way * high / 2
        ends = sorted((zero, zero + way * high))
        over = max(reach[0] - ends[0], ends[1] - reach[1])
        if over > 4:
            notes.append(f"{axis} is {high:g} mm long in the settings; on its guide {link['name']} has {reach[1] - reach[0]:.0f} mm, {over:.0f} mm too few on one side.")
        elif low_end - ends[0] > 2 or ends[1] - high_end > 2:
            which = "low" if low_end - ends[0] > ends[1] - high_end else "high"
            notes.append(f"{link['name']} meets {link.get(which + '_why') or 'something'} in the CAD before {axis} is at its end: look whether a cut-out or a cable is taken for a stop.")
        room = 14.0 if settings["kind"] == "grbl" else 3.0             # it runs past its end until the switch is heard
        keep = (low_end, high_end) if said_so else (0.0, 0.0)
        link["low"], link["high"] = round(min(ends[0] - room, keep[0]), 2), round(max(ends[1] + room, keep[1]), 2)
        out[axis] = {"link": link["name"], "zero": round(zero, 3), "way": way, "high": high, "tool": row["tool"]}
    return out


def _weight(draft: dict[str, Any], name: str) -> float:
    return sum(q["mass"] for q in draft["links"] if name in _above(draft, q["name"]))


def mechanics(name: str, ref: str, draft: dict[str, Any], axes: dict[str, Any], fitted: dict[str, dict[str, Any]], settings: dict[str, Any] | None, notes: list[str]) -> dict[str, Any]:
    """The mechanism (mechanism.py) of the machine."""
    links, inputs = [], {}
    drawn = set(draft["of"]) - {""}
    for q in draft["links"]:
        boxes = [{"shape": "box", "size": b["size"], "at": b["at"], "turn": [0, 0, 0], "mass": b["mass"], "color": STEEL if k % 2 else DARK} for k, b in enumerate(q["boxes"])]
        at = np.array(q["at"], dtype=float) - (_place(draft, q["parent"]) if q["parent"] else 0)      # a link stands on its parent
        row: dict[str, Any] = {"name": q["name"], "at": [round(float(v), 3) for v in at], "touches": "nothing", "parts": boxes, **({"parent": q["parent"]} if q["parent"] else {}), **({"model": f"{ref}/{q['name']}"} if q["name"] in drawn else {})}
        if q["joint"] != "fixed":
            low, high = round(float(q["low"]), 2), round(float(q["high"]), 2)
            if high - low < 1:
                notes.append(f"{q['name']} has no room to move in the CAD: it got 10 mm each way. Correct it.")
                low, high = -10.0, 10.0
            weight = max(_weight(draft, q["name"]), 0.05)
            axis = next((a for a, f in fitted.items() if f["link"] == q["name"]), "")
            quick = 5.0
            if settings and axis:
                quick = max(1.0, (settings["axes"][axis].get("accel") or settings["z_accel" if axis == "z" else "accel"]) / 1000)
            start = 0.0
            if axis:
                f = fitted[axis]
                start = f["zero"] + f["way"] * f["high"] / 2
            start = round(min(max(start, low), high), 2)
            row.update(joint=q["joint"], axis=q["axis"], low=low, high=high, start=start, drive="position")
            if q["joint"] == "slide":
                # six times what its acceleration and its weight ask for; as stiff as a belt axis that swings at 32 Hz
                force = 3 * weight * (quick + (9.81 if q["axis"] == "y" else 0))
                row.update(strength=round(max(40.0, 2 * force), 1), stiff=round(max(20.0, weight * 40), 1), damp=round(max(80.0, weight * 280), 1), speed=True)
                span = high - low
                row.update(work_low=round(low + 0.3 * span, 1), work_high=round(high - 0.3 * span, 1), pace=0.05 if q["axis"] == "y" else 40)
            else:
                far = max(max(abs(v) for v in b["at"]) + max(b["size"]) / 2 for b in q["boxes"]) / 1000
                row["strength"] = round(max(5.0, 3 * weight * 9.81 * far), 1)
            inputs[f"{q['name']}_target"] = round(start + (high - start) * 0.5, 1)
        links.append(row)
    doc: dict[str, Any] = {"kind": "mechanism", "name": f"{name} mechanics", "description": f"Made from its CAD by Import a machine: {len(links)} links, weights by volume and material.", "values": [{"name": "ageing", "value": 1, "unit": ""}], "wear": "ageing",
                           "links": links, "leads": [], "ties": [], "test": {"inputs": inputs, "duration": 1.5}}
    doc["leads"] = cables(draft, doc, notes)
    if settings and axes["tip"] and "x" in fitted and "y" in fitted:
        doc["works"] = _works(draft, doc, axes, fitted, settings, notes)
        inputs.update({f"plate_{works.PINS[doc['works'][0]['kind']][0]}": 20} if settings["kind"] == "grbl" and doc["works"] else {})
    return doc


def _spot(draft: dict[str, Any], axes: dict[str, Any], fitted: dict[str, dict[str, Any]], **at: float) -> np.ndarray:
    """Where the tip is, seen from the joint of the table, with the axes at these places."""
    tip = np.array(axes["tip"], dtype=float) - _place(draft, axes["table"])
    for axis, f in fitted.items():
        stands = f["zero"] + f["way"] * at.get(axis, 0.0)
        tip["xyz".index(ALONG[axis][0])] += stands if f["tool"] else -stands
    return tip


def _works(draft: dict[str, Any], doc: dict[str, Any], axes: dict[str, Any], fitted: dict[str, dict[str, Any]], settings: dict[str, Any], notes: list[str]) -> list[dict[str, Any]]:
    tip = [round(float(v), 2) for v in np.array(axes["tip"]) - _place(draft, axes["tool"])]
    wide, deep = fitted["x"]["high"], fitted["y"]["high"]
    if settings["kind"] == "grbl":
        if not settings["laser"]:
            if not machinefirmware.mills(settings) or "z" not in fitted:
                return []
            b = machinefirmware.block_of(settings)
            corners = np.array([_spot(draft, axes, fitted, x=x, y=y) for x in (b["x"], b["x"] + b["wide"]) for y in (b["y"], b["y"] + b["deep"])])
            at = [round(float(v), 2) for v in (corners[:, 0].min(), corners[0][1], corners[:, 2].min())]
            doc["links"].append({"name": "block", "parent": axes["table"], "touches": "nothing", "at": at,
                                 "parts": [{"shape": "box", "size": [round(b["wide"], 1), round(b["thick"], 2), round(b["deep"], 1)], "at": [round(b["wide"] / 2, 1), round(b["thick"] / 2, 2), round(b["deep"] / 2, 1)], "turn": [0, 0, 0], "mass": 0.1, "color": "#c9a878"}]})
            gap = at[1] - axes["bed"] if axes.get("bed") is not None else 0.0
            if 0.5 < gap < 0.6 * settings["axes"]["z"]["high"]:      # the CAD's tool is short: a board brings the block up to it
                doc["links"][-1]["parts"].append({"shape": "box", "size": [round(1.3 * b["wide"], 1), round(gap, 2), round(1.3 * b["deep"], 1)], "at": [round(b["wide"] / 2, 1), round(-gap / 2, 2), round(b["deep"] / 2, 1)], "turn": [0, 0, 0], "mass": 0.2, "color": "#8b9199"})
                notes.append(f"With z at its lowest the tool of the CAD ends {gap:.0f} mm above the bed: a board of that thickness lies below the block.")
            return [{"name": "plate", "kind": "mill", "tool": axes["tool"], "tip": tip, "table": "block", "at": [0, 0, 0], "wide": round(b["wide"], 1), "deep": round(b["deep"], 1), "thick": round(b["thick"], 2), "spot": b["tool"], "need": 0.05, "rate": 5}]
        wide, deep = min(wide, 300.0), min(deep, 200.0)
    corners = np.array([_spot(draft, axes, fitted, x=x, y=y) for x in (0.0, wide) for y in (0.0, deep)])
    corner = [round(float(corners[:, 0].min()), 2), round(float(corners[0][1]), 2), round(float(corners[:, 2].min()), 2)]
    if settings["kind"] == "klipper":
        return [{"name": "part", "kind": "bead", "tool": axes["tool"], "tip": tip, "table": axes["table"], "at": corner, "wide": round(wide, 1), "deep": round(deep, 1), "spot": settings["extruder"]["nozzle"], "filament": settings["extruder"]["filament"], "rate": 5}]
    # a sheet at the zero of the machine, 5 mm below the lens
    doc["links"].append({"name": "sheet", "parent": axes["table"], "touches": "nothing", "at": [corner[0], corner[1] - 8, corner[2]],
                         "parts": [{"shape": "box", "size": [round(wide, 1), 3, round(deep, 1)], "at": [round(wide / 2, 1), 1.5, round(deep / 2, 1)], "turn": [0, 0, 0], "mass": 0.1, "color": "#debe8e"}]})
    return [{"name": "plate", "kind": "burn", "tool": axes["tool"], "tip": tip, "table": "sheet", "at": [0, 3, 0], "wide": round(wide, 1), "deep": round(deep, 1), "spot": 0.3, "need": 0.8, "rate": 5}]


# what a cable to a device is: (wire, cores) on a machine of up to half a metre, on a larger one
LEADS = {"motor": (("silicone-26", 4), ("sheathed-05", 4)), "heater": (("silicone-18", 2), ("sheathed-1", 2)), "hotend": (("silicone-24", 4), ("silicone-24", 4)), "fan": (("silicone-26", 2), ("sheathed-025", 2)),
         "switch": (("silicone-26", 3), ("sheathed-025", 3)), "sensor": (("silicone-26", 2), ("sheathed-025", 2)), "driver": (("silicone-26", 4), ("sheathed-05", 4)), "supply": (("silicone-18", 2), ("sheathed-1", 2)), "laser_supply": (("silicone-26", 3), ("sheathed-025", 3)),
         "display": (("silicone-26", 4), ("sheathed-025", 4)), "computer": (("silicone-26", 4), ("sheathed-025", 4)), "stop": (("sheathed-15", 2), ("sheathed-15", 2)), "spindle": (("sheathed-1", 4), ("sheathed-1", 4)), "mains": (("sheathed-1", 3), ("sheathed-15", 3))}


def cables(draft: dict[str, Any], doc: dict[str, Any], notes: list[str]) -> list[dict[str, Any]]:
    """A cable from the board to every motor, switch, heater … that was found. Over a slide it goes in a half circle that rolls along,
    as in a drag chain; the places are a first proposal, and the 3-D cable editor moves them."""
    from .. import flexlife, mechanism
    devices = draft["devices"]
    boards = sorted((q for q in devices if q["kind"] == "board"), key=lambda q: -float(np.prod(np.sort(q["size"])[1:])))
    if not boards:
        if devices:
            notes.append("No controller board was found in the CAD: no cables were laid.")
        return []
    board, large, by = boards[0], max(draft["size"]) > 500, {q["name"]: q for q in draft["links"]}
    count: dict[str, int] = {}
    lanes: dict[str, int] = {}
    rows = []
    placed = {q["name"]: q for q in doc["links"]}

    def seen(link: str, at: np.ndarray, way: Any, **more: Any) -> dict[str, Any]:
        return {"link": link, "at": [round(float(v), 1) for v in at - _place(draft, link)], "way": [round(float(v), 3) for v in way], **more}

    def straight(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        d = b - a
        return d / (np.linalg.norm(d) or 1.0)
    for q in sorted((d for d in devices if d is not board and d["kind"] in LEADS), key=lambda d: (list(LEADS).index(d["kind"]), d["name"])):
        count[q["kind"]] = count.get(q["kind"], 0) + 1
        wire, cores = LEADS[q["kind"]][large]
        name = q["kind"] + (f"_{count[q['kind']]}" if sum(d["kind"] == q["kind"] for d in devices) > 1 else "")
        way_up = list(reversed(_above(draft, q["link"])))              # from the frame to the link of the device
        if board["link"] != "frame":
            continue
        thick = flexlife.WIRES[wire].get("jacket", flexlife.WIRES[wire]["outer"])
        at, path = np.array(board["middle"], dtype=float), []
        path.append(("frame", at.copy()))
        for link in way_up[1:]:
            joint = by[link]
            if joint["joint"] == "fixed":
                continue
            lane = lanes[link] = lanes.get(link, 0) + 1
            origin, k = _place(draft, link), "xyz".index(joint["axis"])
            low, high = float(placed[link]["low"]), float(placed[link]["high"])
            along, side, off = np.eye(3)[k], np.eye(3)[2 if k == 1 else 1], np.eye(3)[(k + 1) % 3 if (k + 1) % 3 != (2 if k == 1 else 1) else (k + 2) % 3]
            if joint["joint"] == "hinge":
                near = origin + along * lane * 3 * thick
                path += [(joint["parent"], near + side * -25, side), (link, near + side * 25, side)]
                continue
            bend = max(20.0, (14 if thick < 3 else 10) * thick)      # its radius
            lift = side * (float(max(b["size"][1] for b in joint["boxes"])) / 2 + 5 if k != 1 else -40) + off * lane * (thick + 1.5)
            path += [(joint["parent"], origin + lift + side * 2 * bend + along * (low + high) / 2, along, round(1.5 * thick + 6)), (link, origin + lift, -along)]
        path.append((q["link"], np.array(q["middle"], dtype=float)))
        spots = []
        for n, (link, spot, *more) in enumerate(path):
            other = path[n + 1][1] if n + 1 < len(path) else path[n - 1][1]
            way = more[0] if more else straight(spot, other) if n + 1 < len(path) else straight(other, spot)
            spots.append(seen(link, spot, way, **({"chain": more[1]} if len(more) > 1 else {})))
        if len(path) == 2 and np.linalg.norm(path[1][1] - path[0][1]) < 5:
            continue
        rows.append({"name": name, "wire": wire, "cores": cores, "start": board["name"], "end": f"{q['name']}{' on ' + q['link'] if q['link'] != 'frame' else ''}"[:60], "path": spots})
    # which drive goes limp when its cable breaks: only where one motor drives one joint
    for j in (q for q in draft["links"] if q["joint"] == "slide"):
        motors = [r for r, q in ((r, next((d for d in devices if d["kind"] == "motor" and r["end"].startswith(d["name"]) and r["path"][-1]["link"] == d["link"]), None)) for r in rows if r["name"].startswith("motor")) if q and q["link"] == j["parent"]]
        if len(motors) == 1 and j["parent"] != "frame" and not motors[0].get("feeds"):
            motors[0]["feeds"] = j["name"]
    good: list[dict[str, Any]] = []
    for row in rows:                                               # one that cannot be laid is left out, not all of them
        try:
            mechanism.written_out({**doc, "leads": [row]})
            good.append(row)
        except (BuilderError, ValueError) as error:
            notes.append(f"The cable {row['name']} was not laid: {error}")
    return good


# -- the controller -------------------------------------------------------------------------------------------------------------
def _v(*rows: tuple[str, Any, str]) -> list[dict[str, Any]]:
    return [{"name": n, "value": v, "unit": u} for n, v, u in rows]


def _program(settings: dict[str, Any]) -> Path:
    """What the controller runs. A machine that mills has its own build of grblHAL, whose z switch is not on the pin of the spindle."""
    return (EXAMPLES / ("milling" if machinefirmware.mills(settings) else "firmware") / ("klipper-f407.elf" if settings["kind"] == "klipper" else "grblhal-f446.elf")).resolve()


def controller_files(ref: str, name: str, settings: dict[str, Any], folder: Path) -> tuple[dict[str, str], dict[str, Any]]:
    """(the files of the emulated controller, its emulation as boardkit/emulations.py keeps it)"""
    import yaml
    kind = settings["kind"]
    stem = "klipper-f407" if kind == "klipper" else "grblhal-f446"
    doc = yaml.safe_load((EXAMPLES / "emulations" / f"{stem.replace('-', '_')}.emulation.yaml").read_text(encoding="utf-8"))
    script = (EXAMPLES / "renode" / f"{stem}.resc").read_text(encoding="utf-8")
    script = re.sub(r"\$ORIGIN/((?:\.\./)+|)", lambda m: f"@{((EXAMPLES / 'renode') / m.group(1)).resolve().as_posix()}/", script)
    files: dict[str, str] = {}
    if any(ch in str(folder) for ch in " \t\"'"):
        raise ValueError(f"the folder of the machines has a space in its path, which Renode's scripts cannot take: {folder}")
    each = machinefirmware.scales(settings)
    if kind == "klipper":
        axes = settings["axes"]
        job = (EXAMPLES / "jobs" / "printer-tag.gcode").read_text(encoding="utf-8")
        size = min(1.0, axes["x"]["high"] / 60, axes["y"]["high"] / 60)
        job = machinefirmware.moved_job(job, (axes["x"]["high"] / 2 - 60 * size, axes["y"]["high"] / 2 - 60 * size), size)
        files = {"printer.cfg": machinefirmware.klipper_config(settings, name), "test.gcode": job}
        script = re.sub(r"\$config\?=.*", f"$config?=@{(folder / 'printer.cfg').as_posix()}", script)
        script = re.sub(r"\$jobs\?=.*", f"$jobs?=@{folder.as_posix()}", script)
        script = script.replace('$job?="printer-tag.gcode"', '$job?="test.gcode"')
        scale = {"a": each["x"], "b": each["y"], "z": each["z"], "feed": each["e"]}
        others = machinefirmware.boards_of(settings)
        if others:                                                   # the same chip once more for each, without the host program
            plan = (EXAMPLES / "renode" / f"{stem}.repl").read_text(encoding="utf-8")
            files["board.repl"] = plan.replace("klippy: Miscellaneous.KlipperHost @", "line: Miscellaneous.KlipperBoard @")
            lines = []
            for k, board in enumerate(others):
                lines += [f'mach create "board{k + 1}"', f"machine LoadPlatformDescription @{(folder / 'board.repl').as_posix()}", "sysbus LoadELF $bin", "cpu VectorTableOffset 0x08000000",
                          *(f"gpioPortE OnGPIO {pin} false" for pin in range(3)), f'sysbus.line Open "{board}"']
            script = script.replace("$script?=", "\n".join([*lines, 'mach set "f407"', "logLevel 3", "$script?="]), 1)
            for signal in doc["signals"]:
                board = settings["places"].get(signal["name"])
                if board:
                    signal["machine"] = f"board{others.index(board) + 1}"
    else:
        axes = settings["axes"]
        if machinefirmware.mills(settings):
            job = machinefirmware.milling_job(settings)
            doc["signals"].append({"name": "z_free", "what": "digital_in", "pin": "gpioPortA.6", "initial": 1})
            for signal in doc["signals"]:
                if signal["name"] == "laser":
                    signal["name"] = "spindle"                       # the same output: how much of its full speed it is told to turn
        else:
            job = (EXAMPLES / "jobs" / "laser-coaster.gcode").read_text(encoding="utf-8")
            _, far = machinefirmware.reach_of(job)
            job = machinefirmware.moved_job(job, (0, 0), min(1.0, 0.95 * min(axes["x"]["high"], 300) / far[0], 0.95 * min(axes["y"]["high"], 200) / far[1]))
        files = {"test.gcode": "\n".join(machinefirmware.grbl_lines(settings)) + "\n" + job}
        plan = (EXAMPLES / "renode" / f"{stem}.repl").read_text(encoding="utf-8")
        if "z" in axes:                                              # its z driver, which the laser cutter does not have
            plan = plan.replace("    9 -> steps@16\n", "    9 -> steps@16\n    8 -> steps@5\n").replace("    4 -> steps@1\n", "    4 -> steps@1\n    5 -> steps@4\n")
            doc["signals"].append({"name": "z", "what": "variable_out", "address": 0x5F100008, "format": "int32", "scale": -each["z"], "unit": "mm"})
        files["controller.repl"] = plan
        script = re.sub(r"(machine LoadPlatformDescription )\S*grblhal-f446\.repl", rf"\1@{(folder / 'controller.repl').as_posix()}", script)
        script = re.sub(r"\$job\?=.*", f"$job?=@{(folder / 'test.gcode').as_posix()}", script)
        scale = {"x": -each["x"], "y": -each["y"]}
    files["controller.resc"] = script
    for signal in doc["signals"]:
        if signal["name"] in scale:
            signal["scale"] = scale[signal["name"]]
    doc.update(id=f"{ref}_controller", name=f"{name}: controller", platform=str(folder / "controller.resc"), firmware=str(_program(settings)),
               text=f"{'Klipper on an emulated STM32F407, with its host program' if kind == 'klipper' else 'grblHAL on an emulated STM32F446'}, with the settings of {settings['file'] or 'a usual machine'}. Its files are in {folder}.")
    return files, doc


def _formulas(name: str, text: str, values: list[dict[str, Any]], inputs: dict[str, str], signals: dict[str, tuple[str, str]]) -> dict[str, Any]:
    return {"kind": "environment", "name": name, "description": text, "values": values, "inputs": [{"name": n, "unit": u} for n, u in inputs.items()],
            "signals": [{"name": n, "shape": "formula", "formula": f, "unit": u} for n, (f, u) in signals.items()], "test": {"inputs": {}, "duration": 1}}


def _joined(name: str, text: str, members: list[dict[str, Any]], wires: list[tuple[str, str]], machine: dict[str, Any], values: list[dict[str, Any]]) -> dict[str, Any]:
    """The system, with the longest-suffering cables on a scope."""
    crossing = [r["name"] for r in machine["leads"] if len(r["path"]) > 2][:4]
    if crossing:
        members = [*members, {"name": "cables", "part": "oscilloscope"}]
        wires = [*wires, *((f"machine.{lead}_left", f"cables.{'ABCD'[k]}") for k, lead in enumerate(crossing))]
    return {"kind": "system", "name": name, "description": text, "step": 0.002, "values": values, "members": members, "wires": [{"a": a, "b": b} for a, b in wires], "pins": []}


def system(ref: str, name: str, machine: dict[str, Any], fitted: dict[str, dict[str, Any]], settings: dict[str, Any] | None, programs: list[dict[str, Any]] = [], extra: Any = ()) -> dict[str, Any]:      # noqa: B006
    """The machine, its controllers and what lies between them (gui/systemparts.py). ``programs``: the boards that run something of their own."""
    boards, lines = machineprograms.members(programs, ref, extra)
    whole = _system(ref, name, machine, fitted, settings)
    whole["members"] += boards
    whole["wires"] += [{"a": a, "b": b} for a, b in lines]
    if programs:
        whole["description"] += f" {len(programs)} more board{'s run programs' if len(programs) > 1 else ' runs a program'} of {'their' if len(programs) > 1 else 'its'} own."
    return whole


def _system(ref: str, name: str, machine: dict[str, Any], fitted: dict[str, dict[str, Any]], settings: dict[str, Any] | None) -> dict[str, Any]:
    from .machinetools import printer_heat
    by = {q["name"]: q for q in machine["links"]}
    moving = [q for q in machine["links"] if q.get("joint", "fixed") != "fixed"]
    pin = lambda q: f"{q['name']}_{'angle' if q['joint'] == 'hinge' else 'position'}"            # noqa: E731
    others = [q for q in moving if q["name"] not in {f["link"] for f in fitted.values()}]
    member = {"name": "machine", "doc": machine, "set": {"ageing": "ageing"}}
    if settings is None:
        signals = {}
        for k, q in enumerate(moving):
            middle, half = (q["low"] + q["high"]) / 2, 0.4 * (q["high"] - q["low"])
            # from where it stands into the swing, within the first two seconds
            signals[f"{q['name']}_target"] = (f"{q['start']} + ({middle:.3f} + {half:.3f}*sin(2*pi*t/8 + {k}) - {q['start']})*clamp(t/2, 0, 1)", "deg" if q["joint"] == "hinge" else "mm")
        if not signals:
            return _joined(name, "Made from its CAD. Nothing moves yet: say in the mechanism which parts do.", [member], [], machine, _v(("ageing", 1, "")))
        tour = _formulas("Tour of the joints", "Every joint goes to and fro over most of its way.", [], {}, signals)
        wires = [(f"tour.{n}", f"machine.{n}") for n in signals] + [(f"machine.{pin(q)}", f"motion.{'ABCD'[k]}") for k, q in enumerate(moving[:4])]
        return _joined(name, "Made from its CAD. No controller is known for it: a tour moves every joint over most of its way.", [{"name": "tour", "doc": tour}, member, {"name": "motion", "part": "oscilloscope"}], wires, machine, _v(("ageing", 1, "")))

    def place(axis: str) -> str:
        """Where the axis is, in the machine's own mm; one that the CAD does not have is where its motor is."""
        f = fitted.get(axis)
        return f"({f['link']} - ({f['zero']}))*{f['way']}" if f else f"({settings['axes'][axis]['high'] / 2} + {turned[axis]})"
    klipper = settings["kind"] == "klipper"
    if klipper:
        turned = {"x": "(a + b)/2", "y": "(a - b)/2", "z": "z"} if settings["kinematics"] == "corexy" else {"x": "a", "y": "b", "z": "z"}
    else:
        turned = {"x": "x", "y": "y", "z": "z"}
    signals: dict[str, tuple[str, str]] = {f"{f['link']}_target": (f"{by[f['link']]['start']} + ({f['way']})*({turned[axis]})", "mm") for axis, f in fitted.items()}
    signals.update({f"place_{axis}": (place(axis), "mm") for axis in settings["axes"]})
    signals.update({f"{q['name']}_target": (f"({q['low'] if abs(q['low']) > abs(q['high']) else q['high']}*0.9 if opened > 0.5 else 0)" if q["joint"] == "hinge" else f"{q['start']}", "deg" if q["joint"] == "hinge" else "mm") for q in others})
    inputs = {f["link"]: "mm" for f in fitted.values()}
    wires = [(f"machine.{f['link']}_position", f"wiring.{f['link']}") for f in fitted.values()] + [(f"wiring.{n}", f"machine.{n}") for n in signals if n.endswith("_target")]
    wires += [(f"wiring.place_{axis}", f"motion.{'ABC'[k]}") for k, axis in enumerate(settings["axes"])]
    doors = [q for q in others if q["joint"] == "hinge"]
    members: list[dict[str, Any]] = [{"name": "run", "part": "slider", "set": {"minimum": 0, "maximum": 1, "value": 1}}, {"name": "controller", "part": f"emulation_{ref}_controller"}]
    if doors:
        members.append({"name": "door", "part": "slider", "set": {"minimum": 0, "maximum": 1, "value": 0}})
        inputs["opened"] = ""
        wires.append(("door.value", "wiring.opened"))
        inputs.update({q["name"]: "deg" for q in doors})
        wires += [(f"machine.{pin(q)}", f"wiring.{q['name']}") for q in doors]
    values = _v(("ageing", 1, ""))
    if klipper:
        level = lambda t: f"4095/(1 + 4700/(100000*exp(3950*(1/({t} + 273.15) - 1/298.15))))"       # noqa: E731  a thermistor of 100 kOhm below 4.7 kOhm
        inputs.update({"a": "mm", "b": "mm", "z": "mm", "hotend": "degC", "plate": "degC", "hotend_on": "", "plate_on": ""})
        if "z" in {f["link"] for f in fitted.values()}:
            raise ValueError("a link cannot be called z here: rename it")
        for axis, q in settings["axes"].items():
            signals[f"{axis}_end"] = (f"1 if {place(axis)} {'>=' if q['up'] else '<='} {q['end']} else 0", "")
            wires.append((f"wiring.{axis}_end", f"controller.{axis}_end"))
        signals.update(hotend_level=(level("hotend"), ""), bed_level=(level("plate"), ""), hotend_heat=("40*hotend_on", "W"), plate_heat=("60*plate_on", "W"))
        members += [{"name": "heat", "doc": printer_heat(), "set": {"quick": "quick", "bed_quick": "bed_quick"}}]
        values += _v(("quick", 8, ""), ("bed_quick", 25, ""))
        wires += [("run.value", "controller.print"), ("controller.a", "wiring.a"), ("controller.b", "wiring.b"), ("controller.z", "wiring.z"), ("controller.hotend_heater", "wiring.hotend_on"), ("controller.bed_heater", "wiring.plate_on"),
                  ("heat.hotend_temp", "wiring.hotend"), ("heat.plate_temp", "wiring.plate"), ("wiring.hotend_level", "controller.hotend_level"), ("wiring.bed_level", "controller.bed_level"), ("wiring.hotend_heat", "heat.hotend_heat"),
                  ("wiring.plate_heat", "heat.plate_heat"), ("controller.part_fan", "heat.part_fan"), ("controller.hotend_fan", "heat.hotend_fan"), ("heat.hotend_temp", "warm.A"), ("heat.plate_temp", "warm.B"), ("controller.feed", "motion.D")]
        work = "part"
        text = "run by Klipper: its firmware on an emulated STM32F407 and its host program beside it. It homes, warms up (quick and bed_quick times as fast as the real one) and prints a small tag."
    else:
        for axis in settings["axes"]:
            inputs[axis] = "mm"
            wires.append((f"controller.{axis}", f"wiring.{axis}"))
        inputs.update({"duty": "", "stopped": ""})
        shut = " or ".join(["stopped > 0.5", *(f"abs({q['name']}) > 2" for q in doors)])
        mills = machinefirmware.mills(settings)
        signals.update(x_free=(f"0 if {place('x')} < -5 else 1", ""), y_free=(f"0 if {place('y')} < -5 else 1", ""), run_ok=("0 if stopped > 0.5 else 1", ""))
        signals.update({"spin": (f"0 if {shut} else fastest*duty", "rpm"), "z_free": (f"0 if {place('z')} > {settings['axes']['z']['high'] + 5} else 1", "")} if mills else {"light": (f"0 if {shut} else tube*duty", "W")})
        members.append({"name": "stop", "part": "slider", "set": {"minimum": 0, "maximum": 1, "value": 0}})
        wires += [("run.value", "controller.send"), ("stop.value", "wiring.stopped"), ("controller.spindle" if mills else "controller.laser", "wiring.duty"), ("wiring.x_free", "controller.x_free"), ("wiring.y_free", "controller.y_free"), ("wiring.run_ok", "controller.run_ok"), ("wiring.spin" if mills else "wiring.light", "motion.D"), *([("wiring.z_free", "controller.z_free")] if mills else [])]
        work = "plate"
        text = f"run by grblHAL on an emulated STM32F446. It looks for its zero with its end switches and then {'mills a round plate from a block' if mills else 'runs a test job'}."
    if klipper:
        members.append({"name": "warm", "part": "oscilloscope"})
    if machine.get("works"):
        members.append({"name": work, "part": "camera_view"})
        wires += [(f"machine.uart:{work}", f"{work}.A"), ("controller.feed", "machine.part_feed") if klipper else ("wiring.spin", "machine.plate_spin") if mills else ("wiring.light", "machine.plate_power")]
        if not klipper and mills:
            members.append({"name": "cutting", "part": "oscilloscope"})
            wires += [("machine.plate_load", "cutting.A"), ("machine.plate_removed", "cutting.B"), ("machine.plate_crash", "cutting.C")]
    wires.append(("controller.uart:console", "says.A"))
    wiring = _formulas(f"{name}: switches and drives", "What lies between the controller and the machine: where the motors want the axes, and what the end switches say.", [] if klipper else _v(("fastest", settings["power"], "rpm")) if mills else _v(("tube", 40, "W")), inputs, signals)
    return _joined(name, f"Made from its CAD by Import a machine, {text}", [*members, {"name": "wiring", "doc": wiring}, member, {"name": "says", "part": "serial_monitor"}, {"name": "motion", "part": "oscilloscope"}], wires, machine, values)


# -- together --------------------------------------------------------------------------------------------------------------------
def drafted(bodies: list[machinecad.Body], given: dict[str, Any], say: Callable[[str], None] = lambda text: None, kept: dict[str, Any] | None = None) -> dict[str, Any]:
    """{draft, axes, settings, control, mechanism, system, notes} of a machine."""
    name = str(given.get("name") or "").strip() or "My machine"
    ref = _slug(name)
    if ref in openmachines.MACHINES:
        ref += "_import"
    draft = machinecad.understood(bodies, say, given.get("turn") or None, {"links": given.get("links") or {}, "joints": given.get("joints") or {}}, kept)
    notes = list(draft["notes"])
    axes = machine_axes(draft, bodies)
    control = str(given.get("control") or "auto")
    if control not in CONTROLS:
        raise ValueError(f"control is one of {', '.join(CONTROLS)}")
    settings = machinefirmware.read(Path(given["settings"]), axes["kind"] == "spindle") if given.get("settings") else None
    kinds = {q["kind"] for q in draft["devices"]}
    if control == "auto":
        control = settings["kind"] if settings else "klipper" if kinds & {"hotend", "nozzle"} else "grbl" if kinds & {"tube", "lens", "spindle"} else "sweep"
    if settings and settings["kind"] != control:
        if control != "sweep":
            raise ValueError(f"{settings['file']} is for {settings['kind']}, not for {control}")
        settings = None
    if control != "sweep" and settings is None:
        by = {q["name"]: q for q in draft["links"]}
        travel = {}
        for axis, row in axes["joints"].items():
            low, high = _range(by[row["link"]])
            far = high - low
            if axes["top"] and axis != "z":
                k = "xyz".index(ALONG[axis][0])
                far = min(far, axes["top"]["high"][k] - axes["top"]["low"][k])
            travel[axis] = max(10.0, float(int(far / 10) * 10))
        if {"x", "y"} <= set(travel) and (control == "grbl" or "z" in travel):
            settings = machinefirmware.usual(control, travel, draft["crossed"], bool(axes["joints"].get("z")) and not axes["joints"]["z"]["tool"], axes["kind"] == "spindle")
        else:
            notes.append(f"A controller needs x and y{' and z' if control == 'klipper' else ''}, and the CAD shows {', '.join(travel) or 'no axis'}: every joint is taken on a tour instead.")
            control = "sweep"
    if control != "sweep" and not _program(settings).is_file():
        notes.append(f"The controller's program is not built here (make -C {(_program(settings).parent / ('klipper-f407' if control == 'klipper' else 'grblhal' if machinefirmware.mills(settings) else 'grblhal-f446')).relative_to(EXAMPLES.resolve().parent.parent)}): every joint is taken on a tour instead.")
        control, settings = "sweep", None
    if settings:
        notes += settings["notes"]
        if settings["kind"] == "klipper" and not settings["file"] and settings["kinematics"] == "corexy":
            notes.append("Two belts go round the whole machine: it was taken for a CoreXY.")
        if settings["kind"] == "grbl" and not settings["laser"] and not {"z"} <= set(settings["axes"]) & set(axes["joints"]):
            notes.append("Nothing lifts the cutter along z: the axes move, and it cuts nothing.")
    fitted = _fitted(draft, axes, settings, list(given.get("flip") or []), notes, given.get("joints")) if settings else {}
    say("weighing it and laying its cables")
    machine = mechanics(name, ref, draft, axes, fitted, settings, notes)
    boards = machineprograms.matched(machineprograms.found(bodies, draft), given.get("found_programs") or [], given.get("programs") or {}, control, settings, notes)
    programs = machineprograms.emulations_of(ref, name, boards, openmachines.data_dir() / ref / "controller", notes)
    whole = system(ref, name, machine, fitted, settings, programs, given.get("wires"))
    return {"name": name, "boards": boards, "programs": programs, "ref": ref, "draft": draft, "axes": axes, "fitted": fitted, "settings": settings, "control": control, "mechanism": machine, "system": whole, "notes": list(dict.fromkeys(notes))}


def _models(bodies: list[machinecad.Body], made: dict[str, Any]) -> dict[str, bytes]:
    draft = made["draft"]
    links = {q["name"]: q for q in draft["links"]}
    many = sum(1 for link in draft["of"] if link)
    return openmachines.sorted_out({"turn": draft["turn"], "zero": [0, 0, 0], "floor": draft["zero"], "of": draft["of"], "links": {n: q["at"] for n, q in links.items()}, "budget": 130_000 if many > 400 else 90_000, "cell": max(0.6, max(draft["size"]) / 420),
                                    "shut": {n: q["shut"] for n, q in links.items() if q.get("shut")}, "about": {n: q["axis"] for n, q in links.items() if q.get("shut")}, "glass": {"covers": 0.16},
                                    "paint": [(r"(?i)acryl|plexi|polycarb|\bglass", (0.75, 0.82, 0.88, 0.25))]}, bodies)


def _write_models(bodies: list[machinecad.Body], made: dict[str, Any], home: Path) -> None:
    home.mkdir(parents=True, exist_ok=True)
    models = _models(bodies, made)
    need = sum(map(len, models.values()))
    if shutil.disk_usage(home).free < need + 20_000_000:
        raise ValueError(f"the disk of {home} is full: the models need {need / 1e6:.0f} MB")
    for link, data in models.items():
        (home / f"{link}.glb.new").write_bytes(data)
        (home / f"{link}.glb.new").replace(home / f"{link}.glb")
    for old in home.glob("*.glb"):                                 # of a link that is no more
        if old.stem not in models:
            old.unlink()


def saved(work: dict[str, Any], say: Callable[[str], None] = lambda text: None) -> dict[str, Any]:
    """Write the machine: its models, its controller and its parts. Returns {part, folder, files}."""
    from ..boardkit import emulations
    from . import partkinds
    made, bodies = work["made"], work["bodies"]
    home = openmachines.data_dir() / made["ref"]
    told = home / "machine.json"
    if home.exists() and any(home.iterdir()) and (not told.is_file() or json.loads(told.read_text(encoding="utf-8")).get("cad") != work["cad"]):
        raise ValueError(f"there is another machine called {made['name']!r} already: give this one another name")
    say("writing the models of its links")
    _write_models(bodies, made, home)
    emulation = None
    if made["settings"]:
        folder = home / "controller"
        folder.mkdir(exist_ok=True)
        files, emulation = controller_files(made["ref"], made["name"], made["settings"], folder)
        for file, text in files.items():
            (folder / file).write_text(text, encoding="utf-8")
        emulations.save({**emulation, "_folder": str(folder)})
    for q in made["programs"]:
        folder = home / "controller"
        folder.mkdir(exist_ok=True)
        for file, text in q["files"].items():
            (folder / file).write_text(text, encoding="utf-8")
        doc = q["doc"]
        if q["serial"] and not doc["uarts"]:                       # nobody said where it talks
            port = machineprograms.listened(doc, q["serial"], say)
            doc["uarts"] = [{"name": "console", "peripheral": port}] if port else []
        emulations.save({**doc, "_folder": str(folder)})
    if made["programs"]:                                           # with the monitors of the ports that were found
        made["system"] = system(made["ref"], made["name"], made["mechanism"], made["fitted"], made["settings"], made["programs"], work["given"].get("wires"))
    say("saving its parts")
    part = partkinds.save({**made["system"], "id": made["ref"], "members": _own_parts(made, told.is_file())})
    (home / "SOURCE.txt").write_text(f"{made['name']}\nFrom {work['cad']}.\nSorted into the links that move by embeddyn, small parts left out, fewer triangles. The licence of the CAD holds for these models too.\n", encoding="utf-8")
    told.write_text(json.dumps({"cad": work["cad"], "given": work["given"], "part": part["part"], "notes": made["notes"]}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"part": part["part"], "id": part["doc"]["id"], "folder": str(home), "emulation": emulation["id"] if emulation else ""}


def _own_parts(made: dict[str, Any], again: bool) -> list[dict[str, Any]]:
    """The members of the system. A machine that is saved ``again`` replaces the parts it brought the last time; anyone else's stay
    (systemparts.keep_members finds another name beside them)."""
    from . import builder, partkinds
    folder, rows = builder.parts_dir(), []
    before = folder / f"{made['ref']}{partkinds.SUFFIX}"
    ours = {str(m.get("part")) for m in json.loads(before.read_text(encoding="utf-8")).get("members") or []} if again and before.is_file() else set()
    for row in made["system"]["members"]:
        name = f"{made['ref']}_{row['name']}"
        if row.get("doc") and partkinds.PREFIX + name in ours:
            done = partkinds.save({"description": f"Part of {made['name']}", **row["doc"], "id": name, "name": row["doc"].get("name") or f"{made['name']}: {row['name']}"})
            row = {**{k: v for k, v in row.items() if k != "doc"}, "part": done["part"]}
        rows.append(row)
    return rows


# -- for the Lab and the assistant -------------------------------------------------------------------------------------------------
def start(given: dict[str, Any], save: bool = False) -> dict[str, Any]:
    """Begin, or do it again with other words, in the background; :func:`state` tells how far it is."""
    path = str(given.get("path") or "").strip()
    if not path:
        raise ValueError("which file or folder?")
    found = look(path)
    given = {k: v for k, v in given.items() if k in ("path", "settings", "name", "control", "turn", "flip", "links", "joints", "programs", "wires")}
    given["found_programs"] = found["programs"]
    if given.get("settings") is None:
        given["settings"] = found["settings"]
    if given["settings"] and not Path(str(given["settings"])).expanduser().is_file():
        raise ValueError(f"there is no file {given['settings']}")
    given["settings"] = str(Path(str(given["settings"])).expanduser()) if given["settings"] else ""
    if not str(given.get("name") or "").strip():
        source = Path(path).expanduser()
        given["name"] = re.sub(r"[_\-]+", " ", source.name if source.is_dir() else re.sub(r"(\.step|\.stp|\.zip|\.glb)+$", "", source.name, flags=re.I)).strip()[:40] or "My machine"
    key = found["cad"]
    with _LOCK:
        work = _OPEN.setdefault(key, {"cad": key, "kept": {}, "state": ""})
        if work["state"] == "working":
            raise ValueError("it is still at work on this machine: wait until it is ready")
        work.update(state="working", said="begins", given=given, others=found["others"], result=None)
        for old in [k for k, w in _OPEN.items() if w is not work and w["state"] != "working"][:-1]:     # the bodies of a machine are large: this one and one more
            del _OPEN[old]

    def go() -> None:
        say = lambda text: work.update(said=text)                      # noqa: E731
        try:
            stamp = Path(key).stat().st_mtime_ns
            if work.get("stamp") != stamp:
                work.update(bodies=opened(Path(key), say), kept={}, stamp=stamp)
            work["made"] = drafted(work["bodies"], given, say, work["kept"])
            if old := work.pop("draft", ""):
                shutil.rmtree(openmachines.data_dir() / old, ignore_errors=True)
            if save:
                work["result"] = saved(work, say)
            else:
                say("drawing it")
                work["count"] = work.get("count", 0) + 1                # a folder of its own each time: the page keeps the models it has read
                work["draft"] = f"draft_{work['made']['ref']}_{os.getpid()}_{work['count']}"
                _write_models(work["bodies"], work["made"], openmachines.data_dir() / work["draft"])
            work.update(state="ready", said="saved" if save else "ready")
        except Exception as error:      # noqa: BLE001  told to the user
            work.update(state="failed", said=str(error) or type(error).__name__)
    threading.Thread(target=go, name="machine-import", daemon=True).start()
    return state(key)


def state(cad: str) -> dict[str, Any]:
    work = _OPEN.get(cad)
    if work is None:
        raise ValueError("this machine is not open: begin again")
    out = {"cad": cad, "state": work["state"], "said": work["said"], "given": work["given"], "others": work.get("others", []), "result": work.get("result")}
    if work["state"] == "ready":
        out["found"] = told(work)
    return out


def told(work: dict[str, Any]) -> dict[str, Any]:
    """What the page and the assistant show of a draft."""
    from .. import mechanism
    made, draft = work["made"], work["made"]["draft"]
    doc = json.loads(json.dumps(made["mechanism"]))
    if work.get("draft"):
        for link in doc["links"]:
            if link.get("model"):
                link["model"] = f"{work['draft']}/{link['model'].split('/')[-1]}"
    checked = mechanism.check(doc)
    axis_of = {f["link"]: a for a, f in made["fitted"].items()}
    by = {q["name"]: q for q in made["mechanism"]["links"]}
    return {"name": made["name"], "ref": made["ref"], "control": made["control"], "settings": (made["settings"] or {}).get("file", ""), "size": draft["size"], "bodies": len(draft["of"]), "notes": made["notes"], "warnings": checked["warnings"], "body": checked["body"],
            "links": [{**{k: q.get(k) for k in ("name", "parent", "joint", "axis", "why", "bodies", "mass", "low_why", "high_why")}, "low": by[q["name"]].get("low"), "high": by[q["name"]].get("high"), "start": by[q["name"]].get("start"), "of_machine": axis_of.get(q["name"], "")} for q in draft["links"]],
            "axes": {a: {**{k: f[k] for k in ("link", "zero", "way", "high")}} for a, f in made["fitted"].items()}, "tip": draft["tip"],
            "devices": [{k: q[k] for k in ("kind", "name", "of", "link", "middle")} for q in draft["devices"]], "cables": [{"name": r["name"], "to": r["end"], "over": len(r["path"]) > 2} for r in made["mechanism"]["leads"]],
            "boards": [{k: q.get(k) for k in ("id", "name", "link", "kind", "chip", "runs", "file", "why", "says", "beside", "spi", "select", "console")} for q in made["boards"]],
            "tree": machinecad.tree(work["bodies"], draft["all"])}


def main() -> int:
    ask = argparse.ArgumentParser(description="A machine from its CAD and the settings of its firmware")
    ask.add_argument("path")
    ask.add_argument("settings", nargs="?", default=None)
    ask.add_argument("--name", default="")
    ask.add_argument("--control", choices=CONTROLS, default="auto")
    ask.add_argument("--save", action="store_true", help="write it as a part of the library")
    given = vars(ask.parse_args())
    found = look(given["path"])
    if given["settings"] is None:
        given["settings"] = found["settings"]
    say = lambda text: print(f"… {text}", flush=True)              # noqa: E731
    bodies = opened(Path(found["cad"]), say)
    given["name"] = given["name"] or Path(given["path"]).stem
    given["found_programs"] = found["programs"]
    work = {"cad": found["cad"], "bodies": bodies, "given": {k: given[k] for k in ("path", "settings", "name", "control")}}
    made = work["made"] = drafted(bodies, given, say)
    for q in made["mechanism"]["links"]:
        print(f"{q['name']:10} on {q.get('parent') or '-':8} {q.get('joint', 'fixed'):6} {q.get('axis', ''):2} {q.get('low', '')} … {q.get('high', '')}")
    print(f"controller: {made['control']}; {len(made['mechanism']['leads'])} cables; {len(made['draft']['devices'])} devices")
    for q in made["boards"]:
        print(f"{q['kind']:8} {q['name']} ({q['chip'] or 'chip unknown'}): {q['says']}")
    for note in made["notes"]:
        print(f"- {note}")
    if given["save"]:
        print(json.dumps(saved(work, say), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
