"""KiCad and the RF workspace: the plugin's installation, the layout on its way to a board, and a board's copper as a field study.

The plugin itself is :file:`kicad_plugin`; it runs in KiCad's Python and talks to the Lab over HTTP (KiCad 9 and 10, IPC API)."""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from .design import layout as rf_layout
from .design.circuit import GROUND, Circuit, DesignError
from .design.units import value

PLUGIN = Path(__file__).parent / "kicad_plugin"
NAME = "embeddyn_rf"
MAX_BODIES = 110
_lock = threading.Lock()


def _file() -> Path:
    """The layout that waits for KiCad, and where it was placed: a file, so that it outlives the Lab and every Lab knows it."""
    from ..mechatronics.gui import rfdesign
    return rfdesign.folder() / ".kicad.json"


def _read() -> dict[str, Any]:
    try:
        slot = json.loads(_file().read_text(encoding="utf-8"))
        return slot if isinstance(slot, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(slot: dict[str, Any]) -> None:
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(f".{os.getpid()}.tmp")
    fresh.write_text(json.dumps(slot), encoding="utf-8")
    fresh.replace(path)


# -- the plugin --------------------------------------------------------------------------------------------------------------------
def documents() -> Path:
    """KiCad's documents folder; each version keeps its plugins in a folder of its own there."""
    given = os.environ.get("KICAD_DOCUMENTS_HOME")
    if given:
        return Path(given)
    if sys.platform.startswith("linux"):
        return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "kicad"
    return Path.home() / "Documents" / "KiCad"


def versions() -> list[str]:
    """The KiCad versions with a folder here that know this kind of plugin, newest first; 10.0 when there is none."""
    try:
        found = [p.name for p in documents().iterdir() if p.is_dir() and re.fullmatch(r"\d+\.\d+", p.name) and float(p.name) >= 9]
    except OSError:
        found = []
    return sorted({*found, "10.0"}, key=float, reverse=True)


def _same(folder: Path) -> bool:
    return all((folder / p.name).is_file() and (folder / p.name).read_bytes() == p.read_bytes() for p in PLUGIN.iterdir() if p.is_file())


def status() -> dict[str, Any]:
    rows = []
    for v in versions():
        folder = documents() / v / "plugins" / NAME
        there = (folder / "plugin.json").is_file()
        rows.append({"version": v, "folder": str(folder), "installed": there, "current": there and _same(folder)})
    slot = _read()
    return {"versions": rows, "sent": slot.get("name"), "stamp": slot.get("stamp"), "placed": sorted(slot.get("placed") or {})}


def install(version: str = "") -> dict[str, Any]:
    """Copies the plugin into KiCad's plugin folder; KiCad finds it at its next start."""
    from ..mechatronics.gui import instances
    version = version or versions()[0]
    if version not in versions():
        raise ValueError(f"no KiCad {version} here")
    folder = documents() / version / "plugins" / NAME
    folder.mkdir(parents=True, exist_ok=True)
    for p in PLUGIN.iterdir():
        if p.is_file():
            shutil.copyfile(p, folder / p.name)
    start = [sys.executable, "-m", "embeddyn", "lab"]
    (folder / "settings.json").write_text(json.dumps({"instances": str(instances.folder()), "start": start}, indent=1), encoding="utf-8")
    return status()


# -- a layout on its way to a board ----------------------------------------------------------------------------------------------------
def send(doc: dict[str, Any]) -> dict[str, Any]:
    """Keeps the design's copper for the plugin's next “Place”."""
    c = Circuit(doc)
    shape = rf_layout.build(c)
    mm = lambda points: [[round(x * 1e3, 6), round(y * 1e3, 6)] for x, y in points]                      # noqa: E731
    name = str(doc.get("name") or doc.get("id") or "RF layout")
    shapes = [{"part": s["part"], "net": "GND" if s["net"] in GROUND else s["net"], "pad": "pin" in s, "points": mm(s["points"])} for s in shape["shapes"]]
    shapes.sort(key=lambda s: s["pad"])
    with _lock:
        boards = _read().get("boards") or {}                                                      # every design remembers its boards
        kept = boards.get(str(doc.get("id"))) or {}
        _write({"boards": boards, "id": doc.get("id"), "name": name, "stamp": time.time(), "placed": kept, "shapes": shapes,
                      "vias": [{"x": v["x"] * 1e3, "y": v["y"] * 1e3, "d": v["d"] * 1e3} for v in shape["vias"]],
                      "ports": [{"x": p["x"] * 1e3, "y": p["y"] * 1e3, "n": p["n"]} for p in shape["ports"]],
                      "notes": [q["text"] for q in shape["checks"]]})
    return {"name": name, "shapes": len(shapes), "vias": len(shape["vias"]), "notes": shape["notes"], **status()}


def layout() -> dict[str, Any] | None:
    slot = _read()
    slot.pop("boards", None)
    return slot if slot.get("shapes") else None


def placed(body: dict[str, Any]) -> dict[str, Any]:
    """What the plugin made of it, so that the next “Place” replaces that and finds where it was moved to."""
    with _lock:
        slot = _read()
        if slot and body.get("stamp") == slot.get("stamp"):
            slot.setdefault("placed", {})[str(body.get("board") or "")] = {"ids": [str(i) for i in body.get("ids") or []], "local": body.get("local")}
            slot.setdefault("boards", {})[str(slot.get("id"))] = slot["placed"]
            _write(slot)
    return {"ok": True}


# -- a board's copper as a study --------------------------------------------------------------------------------------------------------
def study_name(body: dict[str, Any]) -> str:
    return (re.sub(r"[^a-z0-9]+", "_", Path(str(body.get("name") or "board")).stem.lower()).strip("_") or "board") + "_copper"


def free_name(name: str, folder: Path) -> str:
    """The name, or the next one that is free: an earlier study and its runs stay."""
    n, out = 1, name
    while (folder / f"{out}.sc").exists():
        n += 1
        out = f"{name}_{n}"
    return out


def _board(rows: list[dict[str, Any]], layer: str) -> dict[str, float]:
    """What lies between a copper layer and the next one, seen from the outside; the plastics in between count by their share."""
    order = [i for i, r in enumerate(rows) if "copper" in r]
    here = next((i for i in order if rows[i]["copper"] == layer), None)
    if here is None or len(order) < 2:
        return {"h": 1.51, "er": 4.4, "tand": 0.02, "t": 0.035, "known": 0.0}
    k = order.index(here)
    other = order[k + 1] if k + 1 < len(order) else order[k - 1]
    between = [r for r in rows[min(here, other) + 1:max(here, other)] if r.get("h")]
    h = sum(r["h"] for r in between)
    if h <= 0:
        return {"h": 1.51, "er": 4.4, "tand": 0.02, "t": 0.035, "known": 0.0}
    er = h / sum(r["h"] / max(r.get("er") or 4.4, 1.0) for r in between)
    return {"h": h, "er": er, "tand": sum(r["h"] * (r.get("tand") or 0.0) for r in between) / h, "t": max(rows[here].get("t") or 0.035, 0.005), "known": 1.0}


def _chains(tracks: list[dict[str, Any]]) -> list[tuple[list[tuple[float, float]], float]]:
    """Track pieces that follow each other as one line, up to where three meet or the width changes."""
    key = lambda p, w: (round(p[0] * 2e3), round(p[1] * 2e3), round(w * 1e4))                             # noqa: E731
    ends: dict[Any, list[int]] = {}
    for i, t in enumerate(tracks):
        for p in (t["points"][0], t["points"][-1]):
            ends.setdefault(key(p, t["w"]), []).append(i)
    left, out = set(range(len(tracks))), []
    while left:
        i = left.pop()
        line, w = [tuple(p) for p in tracks[i]["points"]], tracks[i]["w"]
        for _ in range(2):
            while True:
                near = [j for j in ends[key(line[-1], w)] if j in left]
                if len(near) != 1 or len(ends[key(line[-1], w)]) != 2:
                    break
                more = [tuple(p) for p in tracks[near[0]]["points"]]
                left.discard(near[0])
                line += (more if key(more[0], w) == key(line[-1], w) else more[::-1])[1:]
            line.reverse()
        out.append((line, w))
    return out


def _thin(points: list[tuple[float, float]], slack: float) -> list[tuple[float, float]]:
    """Leaves out corners that lie within ``slack`` of the line between their neighbours."""
    if len(points) < 3:
        return points
    (ax, ay), (bx, by) = points[0], points[-1]
    l = math.hypot(bx - ax, by - ay)
    far = [abs((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / l if l > 1e-9 else math.hypot(x - ax, y - ay) for x, y in points[1:-1]]
    k = int(np.argmax(far))
    if far[k] <= slack:
        return [points[0], points[-1]]
    return [*_thin(points[:k + 2], slack)[:-1], *_thin(points[k + 1:], slack)]


def _clip(points: list[tuple[float, float]], box: tuple[float, float, float, float]) -> list[tuple[float, float]]:
    for axis, edge, sign in ((0, box[0], 1), (0, box[2], -1), (1, box[1], 1), (1, box[3], -1)):
        out: list[tuple[float, float]] = []
        for i, b in enumerate(points):
            a = points[i - 1]
            da, db = sign * (a[axis] - edge), sign * (b[axis] - edge)
            if (da < 0) != (db < 0):
                k = da / (da - db)
                out.append((a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k))
            if db >= 0:
                out.append(b)
        points = out
        if len(points) < 3:
            return []
    return points


_PART = re.compile(r"^([RLC])\d", re.I)
_LETTER = re.compile(r"^(\d+)([RrKkMmUuNnPp])(\d*)$")


def _part(ref: str, text: str) -> dict[str, float] | None:
    """The value of a two-pin part as KiCad's designers write it: 4k7, 0R, 100n, 1.5pF, 3n3."""
    kind = _PART.match(ref)
    if not kind:
        return None
    text = re.split(r"[\s/,;]", text.strip().replace("Ω", "").replace("µ", "u"))[0]
    short = _LETTER.match(text)
    if short:
        letter = short[2]
        text = f"{short[1]}.{short[3] or 0}{'' if letter in 'Rr' else 'k' if letter in 'Kk' else letter.lower() if letter not in 'M' else 'M'}"
    name = {"R": "resistance_ohm", "L": "inductance_h", "C": "capacitance_f"}[kind[1].upper()]
    try:
        v = float(value(re.sub(r"(?<=[\dpnumkMG])(ohm|[FHR])$", "", text, flags=re.I)))
    except (ValueError, TypeError):
        return None
    if name == "resistance_ohm":
        v = max(v, 1e-3)
    return {name: v} if v > 0 else None


def board_model(body: dict[str, Any]) -> dict[str, Any]:
    """The model of a field study (see ``rffield.build``) from what the plugin read; one copper layer over a full ground plane."""
    tracks, pads, areas, vias = (list(body.get(k) or []) for k in ("tracks", "pads", "areas", "vias"))
    use: dict[str, float] = {}
    for t in tracks:
        use[t["layer"]] = use.get(t["layer"], 0) + sum(math.dist(a, b) for a, b in zip(t["points"], t["points"][1:]))
    for a in areas:
        use.setdefault(a["layer"], 0.0)
    use = {k: v for k, v in use.items() if k}
    if not use:
        raise DesignError("the selection holds no copper: select the tracks, and the pads at their ends")
    layer = max(use, key=lambda k: use[k])
    stack, notes = _board(list(body.get("stackup") or []), layer), []
    if not stack["known"]:
        notes.append("The board has no stackup: 1.5 mm of FR-4 is taken. Fill it in under Board Setup > Physical Stackup.")
    if len(use) > 1:
        notes.append(f"Only the copper on {layer} is studied, over a full ground plane on the next copper layer.")
    h, t = stack["h"], stack["t"]
    grounds = {n for x in (*tracks, *pads, *areas, *vias) for n in [str(x.get("net") or "")] if re.search(r"(^|[/_])(A|D|P|RF)?GND", n, re.I)}
    mine = [q for q in pads if q["layer"] == layer and len(q["points"]) > 2]
    lines = _chains([q for q in tracks if q["layer"] == layer and len(q["points"]) > 1 and q["w"] > 0])
    xs = [p[0] for line, _ in lines for p in line] + [p[0] for q in mine for p in q["points"]]
    ys = [p[1] for line, _ in lines for p in line] + [p[1] for q in mine for p in q["points"]]
    if not xs:
        xs, ys = [p[0] for a in areas for p in a["points"]], [p[1] for a in areas for p in a["points"]]
    room = max(8 * h, 2.0)
    box = (min(xs) - room, min(ys) - room, max(xs) + room, max(ys) + room)
    ox, oy = min(xs), min(ys)
    move = lambda points: [((x - ox) / 1e3, (y - oy) / 1e3) for x, y in points]                             # noqa: E731
    prisms: list[tuple[Any, ...]] = []
    boxes: list[tuple[Any, ...]] = []

    def body_of(name: str, points: list[tuple[float, float]], holes: list[Any] = ()) -> None:
        q = np.array(move(points))
        if not holes and len(q) == 4 and np.all(np.minimum(np.abs(q - q.min(0)), np.abs(q - q.max(0))) < 1e-8):
            boxes.append((name, (*map(float, q.min(0)), h / 1e3), (*map(float, q.max(0)), (h + t) / 1e3)))
        else:
            prisms.append((name, [tuple(map(float, p)) for p in q], h / 1e3, (h + t) / 1e3, [move(o) for o in holes]))
    for i, (line, w) in enumerate(lines):
        line = [p for k, p in enumerate(line) if not k or math.dist(p, line[k - 1]) > 1e-3]
        if len(line) < 2:
            continue
        shape = rf_layout.strip(line, w, h, 0.15)
        whole = abs(sum((a[0] * b[1] - b[0] * a[1]) / 2 for a, b in zip(shape, [*shape[1:], shape[0]])))
        cells = sum(abs(sum((a[0] * b[1] - b[0] * a[1]) / 2 for a, b in zip(c, [*c[1:], c[0]]))) for c in rf_layout.triangles(shape))
        if whole and abs(cells / whole - 1) < 1e-3:
            body_of(f"cu_track_{i + 1}", shape)
        else:                                                                                             # bent tighter than it is wide: piece by piece
            for k, (a, b) in enumerate(zip(line, line[1:])):
                body_of(f"cu_track_{i + 1}_{k + 1}", rf_layout.strip([a, b], w, h))
    for i, q in enumerate(mine):
        body_of(f"cu_pad_{i + 1}", _thin([*map(tuple, q["points"]), tuple(q["points"][0])], 0.01)[:-1])
    for i, a in enumerate(q for q in areas if q["layer"] == layer):
        around = _thin(_clip([tuple(p) for p in a["points"]], box), 0.02)
        if len(around) > 2:
            holes = [_thin([tuple(p) for p in o], 0.02) for o in a.get("holes") or [] if len(o) > 2 and all(box[0] < x < box[2] and box[1] < y < box[3] for x, y in o)]
            body_of(f"cu_area_{i + 1}", around, [o for o in holes if len(o) > 2])
    if len(boxes) + len(prisms) > MAX_BODIES:
        raise DesignError(f"the selection has more than {MAX_BODIES} pieces of copper: select less of the board")

    middle = lambda q: ((min(p[0] for p in q["points"]) + max(p[0] for p in q["points"])) / 2, (min(p[1] for p in q["points"]) + max(p[1] for p in q["points"])) / 2)       # noqa: E731
    extent = lambda q, k: max(p[k] for p in q["points"]) - min(p[k] for p in q["points"])                   # noqa: E731
    by: dict[str, list[dict[str, Any]]] = {}
    for q in mine:
        by.setdefault(q.get("ref") or "", []).append(q)
    lumped, taken = [], []
    for ref, two in by.items():
        part = _part(ref, str(two[0].get("value") or "")) if len(two) == 2 and ref and not any(q.get("alone") for q in two) else None
        if not part:
            continue
        a, b = middle(two[0]), middle(two[1])
        k = int(abs(b[1] - a[1]) > abs(b[0] - a[0]))
        if abs(b[1 - k] - a[1 - k]) > 1e-3 * abs(b[k] - a[k]):
            notes.append(f"{ref} stands at an angle and is left out")
            continue
        side = math.copysign(1, b[k] - a[k])
        start, stop, across = [*a, h], [*a, h], [0.0, 0.0, 0.0]
        start[k], stop[k] = a[k] + side * extent(two[0], k) / 2, b[k] - side * extent(two[1], k) / 2
        if (stop[k] - start[k]) * side <= 0:
            continue
        across[1 - k] = min(extent(q, 1 - k) for q in two) / 1e3
        lumped.append({"name": ref, "from": ((start[0] - ox) / 1e3, (start[1] - oy) / 1e3, h / 1e3), "to": ((stop[0] - ox) / 1e3, (stop[1] - oy) / 1e3, h / 1e3), "across": tuple(across), **part})
        taken += [id(q) for q in two]
    spots = [(middle(q), min(extent(q, 0), extent(q, 1)), q) for q in mine if id(q) not in taken and q.get("net") not in grounds]
    if not spots:                                                                                         # the loose ends of the tracks
        for line, w in lines:
            for p in (line[0], line[-1]):
                touch = sum(1 for other, _ in lines for q in (other[0], other[-1]) if math.dist(p, q) < 0.02)
                if touch == 1 and not any(min(a[0] for a in q["points"]) <= p[0] <= max(a[0] for a in q["points"]) and min(a[1] for a in q["points"]) <= p[1] <= max(a[1] for a in q["points"]) for q in mine):
                    spots.append((p, w, None))
        if spots:
            notes.append("No pads were selected: the loose ends of the tracks are the ports.")
    if not spots:
        raise DesignError("no port: select the pads where the signal enters and leaves, or a track with a loose end")
    if len(spots) > 8:
        notes.append(f"{len(spots)} pads were selected; the first 8 are ports.")
    ports = []
    for i, ((x, y), w, _) in enumerate(spots[:8]):
        ports.append({"name": f"port{i + 1}", "from": ((x - ox) / 1e3, (y - oy) / 1e3, 0.0), "to": ((x - ox) / 1e3, (y - oy) / 1e3, h / 1e3), "z": 50.0, "across": (0.0, w / 1e3, 0.0)})
    down = [v for v in vias if v.get("net") in grounds and box[0] < v["x"] < box[2] and box[1] < v["y"] < box[3]]
    if len(down) < len(vias):
        notes.append("Vias of nets that are not ground are left out.")
    # a grounded pad in the study goes to the plane, as its own via would
    plated = [(f"via_{i + 1}", (v["x"] - ox) / 1e3, (v["y"] - oy) / 1e3, max(v["drill"], 0.1) / 1e3) for i, v in enumerate(down)]
    for i, q in enumerate(mine):
        if q.get("net") in grounds and not any(math.dist(middle(q), (v["x"], v["y"])) < 1.5 for v in down):
            x, y = middle(q)
            plated.append((f"via_pad_{i + 1}", (x - ox) / 1e3, (y - oy) / 1e3, max(0.1, min(0.3, extent(q, 0) / 2, extent(q, 1) / 2)) / 1e3))
    low, high = (box[0] - ox) / 1e3, (box[1] - oy) / 1e3
    far, top = (box[2] - ox) / 1e3, (box[3] - oy) / 1e3
    plate = [("board", (low, high, 0.0), (far, top, h / 1e3)), ("ground", (low, high, -t / 1e3), (far, top, 0.0))]
    start, stop = float(body.get("start") or 0.5e9), float(body.get("stop") or 6e9)
    return {"boxes": [*plate, *boxes], "prisms": prisms, "lumped": lumped, "vias": plated, "h": h / 1e3, "dielectric": {"board": {"er": stack["er"], "tand": stack["tand"]}},
            "ports": ports, "start": start, "stop": stop, "field": [], "notes": notes, "margin": 0.0}


__all__ = ["board_model", "documents", "free_name", "install", "layout", "placed", "send", "status", "study_name", "versions"]
