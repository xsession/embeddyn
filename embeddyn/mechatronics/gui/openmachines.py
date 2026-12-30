"""Open-source machines from their published CAD: fetched from where their makers publish them, sorted into the links that
move, thinned out so that a browser can draw them, and kept in the data folder, not in this repository: they have licences
of their own, which are kept beside them.

A link of a mechanism (mechanism.py) names its model: ``model: "olsk_small_laser/gantry"``. As long as that file is not here
the link is drawn as its plain shapes; those are what the physics has in either case.

    python -m embeddyn.mechatronics.gui.openmachines olsk_small_laser      # or voron_0

``$EMBEDDYN_MACHINES_DIR``, else ``~/.local/share/embeddyn/machines``. Files that are in ``$EMBEDDYN_VENDOR/open_machines`` already
are not fetched again. A STEP file is read by SolidCraft; for the printer that takes ten minutes or more and 6 GB of memory, for
the router half an hour and 7 GB.

The models: metres, y up, z to the front, about the place where the link stands (:data:`MACHINES`, ``links``: in the machine's mm).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable, Iterable

import numpy as np

from embeddyn.services import web_trust

Rule = tuple[str, str]                                           # what the path of a part in the CAD says, and its link ("" leaves it out)

MACHINES: dict[str, dict[str, Any]] = {
    "olsk_small_laser": {
        "name": "OLSK Small Laser V2", "about": "40 W CO2 laser cutter, 600 x 400 mm, by InMachines Ingrassia GmbH / Open Lab Starter Kit",
        "source": "https://github.com/Open-Lab-Starter-Kit/OLSK-Small-Laser", "license": "CERN-OHL-W-2.0", "folder": "olsk-small-laser",
        "files": {"OLSK_Small_Laser_V2.step": ("https://raw.githubusercontent.com/Open-Lab-Starter-Kit/OLSK-Small-Laser/main/cad/OLSK_Small_Laser_V2.step", 64_872_477),
                  "LICENSE_CERN_OHL_W_V2.txt": ("https://raw.githubusercontent.com/Open-Lab-Starter-Kit/OLSK-Small-Laser/main/LICENSE_CERN_OHL_W_V2.txt", 14_540)},
        "cad": "OLSK_Small_Laser_V2.step", "made": "olsk.glb",
        # the CAD has z down and its front at high y: x stays, up is -z, the front is y; the middle of the machine on the floor is 0
        "turn": [[1, 0, 0], [0, 0, -1], [0, 1, 0]], "zero": [-4678.8, -1235.5, 382.6], "budget": 90_000, "cell": 2.5,
        "links": {"frame": [0, 0, 0], "covers": [0, 0, 0], "gantry": [0, 238, 121], "head": [182, 270, 119], "lid": [-53.5, 376.5, -209.5]},
        "shut": {"lid": 55},                                      # the CAD shows the window open: degrees about x that close it
        "rules": [(r"DIN|ISO \d|Nut \d|Laser Beam:|Beam (Head|First|Second)|Cable Chain|Cable Duct .*\(1\)|Fasteners", ""),
                  (r"/Piston 100N", ""), (r"/Piston Support|/Window Connector|A-SW:1/Hinge GN 237-ZD-60-60-A-SW \(1\)$|A-SW \(2\):1/Hinge GN 237-ZD-60-60-A-SW \(3\)$", "frame"), (r"/Window:|/Window Magnet", "lid"), (r"/Head:|Laser Head|X Carriage|X Chain Spacer", "head"),
                  (r"/X Axis:|Second Mirror|X Endstop|LJ12A3-4-Z/AY \(1\)|Y Cable Organizer", "gantry"),
                  (r"(Top|Front|Left|Right|Back|Cover) Panel", "covers"), (r"", "frame")],
        "paint": [(r"Laser Window", (0.95, 0.45, 0.10, 0.32)), (r"(Top|Front|Left|Right|Back|Cover) Panel", (0.80, 0.83, 0.87, 0.16)), (r"Laser Tube CO2", (0.75, 0.88, 0.95, 0.55)),
                  (r"Controller PCB", (0.04, 0.32, 0.16, 1)), (r"3D Printed", (0.93, 0.42, 0.05, 1))],
    },
    "voron_0": {
        "name": "Voron 0.2", "about": "enclosed CoreXY 3-D printer, 120 x 120 x 120 mm, by Voron Design",
        "source": "https://github.com/VoronDesign/Voron-0", "license": "GPL-3.0", "folder": "voron-0",
        "files": {"V0.2R1_Master_Assembly_STEP.zip": ("https://raw.githubusercontent.com/VoronDesign/Voron-0/Voron0.2r1/CAD/V0.2R1_Master_Assembly_STEP.zip", 32_088_462),
                  "LICENSE": ("https://raw.githubusercontent.com/VoronDesign/Voron-0/Voron0.2r1/LICENSE", 35_149)},
        "archive": "V0.2R1_Master_Assembly_STEP.zip", "cad": "V0.2R1_Master_Assembly_STEP.zip", "made": "voron.glb",
        "turn": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "zero": [0, 0, -2], "budget": 130_000, "cell": 1.0, "small": 7.0,        # y is up in it already
        "links": {"frame": [0, 0, 0], "covers": [0, 0, 0], "bridge": [0, 266, 0], "head": [0, 0, 0], "bed": [0, 195, 0]},
        "rules": [(r"/Banana|/Tools|Drag Chain|Filament Path Tube|/Nuts|Threaded Insert|Washers|Heatset", ""), (r"Mini Stealthburner|/X Axis.*MGN7H", "head"), (r"/X Axis|/Y Axis.*MGN7H", "bridge"),
                  (r"Bed Assembly|/Z Axis.*MGN7H", "bed"), (r"Extrusion Tophat|Side Panels|Door Assembly", "covers"), (r"", "frame")],
        "paint": [(r"Tophat (Side|Top) Panel|Door Panel|/Side Panel", (0.75, 0.82, 0.88, 0.14)), (r"/(Lower|Upper) Rear Panel$", (0.2, 0.22, 0.26, 0.3)),      # black in the original: seen through here, for the cabling is behind it
                  (r"Build Plate", (0.16, 0.14, 0.10, 1))],
    },
    "olsk_small_cnc": {
        "name": "OLSK Small CNC V3", "about": "CNC router with a tool changer, 400 x 600 x 150 mm, by InMachines Ingrassia GmbH / Open Lab Starter Kit",
        "source": "https://github.com/Open-Lab-Starter-Kit/OLSK-Small-CNC", "license": "CERN-OHL-W-2.0", "folder": "olsk-small-cnc",
        "files": {"Small CNC V3 ATC Update.step.zip": ("https://raw.githubusercontent.com/Open-Lab-Starter-Kit/OLSK-Small-CNC/main/cad/step/Small%20CNC%20V3%20ATC%20Update.step.zip", 62_625_520)},
        "archive": "Small CNC V3 ATC Update.step.zip", "cad": "Small CNC V3 ATC Update.step.zip", "made": ".embeddyn/Small CNC V3 ATC Update.step.glb",
        # sorted by the import (machineimport.py) and not by rules of its own: what a person corrects in it
        "given": {"links": {"/cad/Small CNC V3 ATC Update:1/X Axis:1/SFU1605 600mm GTech:1": "gantry", "/cad/Small CNC V3 ATC Update:1/Housing:1": "covers"},
                  # between the front window and the back plate the head has its 600 mm; the end of the x screw leaves 400
                  "joints": {"gantry": {"low": -316, "high": 284}, "slide": {"low": -200, "high": 200}}},
        "links": {"frame": [0, 0, 0], "covers": [0, 0, 0], "gantry": [0, 0, 0], "slide": [0, 0, 0], "head": [0, 0, 0]},
    },
}
_LOCK, _JOBS = threading.Lock(), {}                              # id -> {"state", "said"}


def data_dir() -> Path:
    given = os.environ.get("EMBEDDYN_MACHINES_DIR")
    return Path(given).expanduser() if given else Path.home() / ".local/share/embeddyn/machines"


def model(ref: str) -> Path | None:
    """The file of a link's model, if it is here."""
    if not re.fullmatch(r"[a-z][a-z0-9_]*/[a-z][a-z0-9_]*", ref):
        return None
    path = data_dir() / f"{ref}.glb"
    return path if path.is_file() else None


_BOXES: dict[tuple[str, int], tuple[list[float], list[float]]] = {}


def box(path: Path) -> tuple[list[float], list[float]]:
    """(size, middle) of a model in mm, from its table of contents."""
    key = (str(path), path.stat().st_mtime_ns)
    if key not in _BOXES:
        with path.open("rb") as file:
            head = file.read(20)
            said = json.loads(file.read(struct.unpack("<I", head[12:16])[0]))
        rows = [said["accessors"][p["attributes"]["POSITION"]] for m in said["meshes"] for p in m["primitives"]]
        low, high = np.min([r["min"] for r in rows], axis=0) * 1000, np.max([r["max"] for r in rows], axis=0) * 1000
        _BOXES[key] = [round(float(v), 4) for v in high - low], [round(float(v), 4) for v in (high + low) / 2]
    return _BOXES[key]


def missing(refs: Iterable[str]) -> list[str]:
    """The machines whose models these links name and that are not here."""
    return sorted({ref.split("/")[0] for ref in refs if ref and ref.split("/")[0] in MACHINES and model(ref) is None})


# -- the CAD ------------------------------------------------------------------------------------------------------------------
def parts(path: Path) -> list[tuple[str, np.ndarray, np.ndarray, tuple[float, ...]]]:
    """(path of names, corners in mm in the CAD's axes, triangles, colour) of every body of a GLB that SolidCraft wrote."""
    data = path.read_bytes()
    count = struct.unpack("<I", data[12:16])[0]
    said, blob = json.loads(data[20:20 + count]), memoryview(data)[28 + count:]

    def read(k: int) -> np.ndarray:
        a = said["accessors"][k]
        view = said["bufferViews"][a["bufferView"]]
        wide = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        return np.frombuffer(blob, {5126: "<f4", 5125: "<u4", 5123: "<u2"}[a["componentType"]], a["count"] * wide, view.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, wide)

    def pose(node: dict[str, Any]) -> np.ndarray:
        if "matrix" in node:
            return np.array(node["matrix"], dtype=float).reshape(4, 4).T
        out, (x, y, z, w) = np.eye(4), node.get("rotation", [0, 0, 0, 1])
        out[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * np.array(node.get("scale", [1, 1, 1]))
        out[:3, 3] = node.get("translation", [0, 0, 0])
        return out
    out: list[tuple[str, np.ndarray, np.ndarray, tuple[float, ...]]] = []
    todo = [(k, np.eye(4), "") for k in said["scenes"][said.get("scene", 0)]["nodes"]]
    while todo:
        k, above, names = todo.pop()
        node = said["nodes"][k]
        here, names = above @ pose(node), f"{names}/{node.get('name', '')}"
        for one in said["meshes"][node["mesh"]]["primitives"] if "mesh" in node else ():
            corners = (read(one["attributes"]["POSITION"]) @ here[:3, :3].T + here[:3, 3]) * 1000
            paint = said["materials"][one["material"]].get("pbrMetallicRoughness", {}).get("baseColorFactor") if "material" in one else None
            out.append((names, corners, read(one["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in one else np.arange(len(corners)).reshape(-1, 3), tuple(paint or (0.35, 0.35, 0.35, 1))))
        todo += [(c, here, names) for c in node.get("children", [])]
    return out


def thinned(corners: np.ndarray, faces: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray]:
    """Fewer triangles: the corners in one cell of a grid become one, where it is nearest to all the faces that met there."""
    if not len(faces):
        return corners, faces
    grid = np.floor((corners - corners.min(axis=0)) / cell + 0.5).astype(np.int64)
    wide = grid.max(axis=0) + 1
    _, of = np.unique((grid[:, 0] * wide[1] + grid[:, 1]) * wide[2] + grid[:, 2], return_inverse=True)
    of = of.reshape(-1)
    many = int(of.max()) + 1
    a, b, c = (corners[faces[:, k]] for k in range(3))
    across = np.cross(b - a, c - a)
    area = np.linalg.norm(across, axis=1)
    good = area > 1e-9
    n = across[good] / area[good, None]
    # what a corner would stray from the planes of its faces, by area (Lindstrom's clusters of quadrics)
    at, heavy, reach = of[faces[good]].T.reshape(-1), area[good], (n * a[good]).sum(axis=1) * area[good]
    gather = lambda what: np.bincount(at, np.tile(what, 3), many)                                                        # noqa: E731
    square, line = np.zeros((many, 3, 3)), np.stack([gather(n[:, i] * reach) for i in range(3)], 1)
    for i in range(3):
        for j in range(i, 3):
            square[:, i, j] = square[:, j, i] = gather(n[:, i] * n[:, j] * heavy)
    middle = np.stack([np.bincount(of, corners[:, k], many) for k in range(3)], 1) / np.bincount(of, minlength=many)[:, None]
    values, axes = np.linalg.eigh(square)
    keep = values > 1e-3 * np.maximum(values[:, -1:], 1e-12)      # where the faces say nothing the middle of the cell decides
    pull = np.einsum("nij,ni->nj", axes, line - np.einsum("nij,nj->ni", square, middle))
    move = np.einsum("nij,nj->ni", axes, np.where(keep, pull / np.where(keep, values, 1), 0))
    move *= np.minimum(1, cell / np.maximum(np.linalg.norm(move, axis=1), 1e-9))[:, None]
    out = of[faces]
    out = out[(out[:, 0] != out[:, 1]) & (out[:, 1] != out[:, 2]) & (out[:, 0] != out[:, 2])]
    if len(out):
        low = np.sort(out, axis=1)
        out = out[np.unique((low[:, 0] * many + low[:, 1]) * many + low[:, 2], return_index=True)[1]]
    used, back = np.unique(out, return_inverse=True)
    return (middle + move)[used], back.reshape(-1, 3)


def _glb(groups: dict[tuple[float, ...], list[tuple[np.ndarray, np.ndarray]]]) -> bytes:
    blobs, views, accessors, materials, primitives, size = [], [], [], [], [], 0
    for paint, rows in groups.items():
        offset, corners, faces = 0, [], []
        for v, f in rows:
            corners.append(v)
            faces.append(f + offset)
            offset += len(v)
        v, f = np.concatenate(corners).astype("<f4"), np.concatenate(faces).astype("<u4")
        for data, kind, wide, more in ((v, 5126, "VEC3", {"min": [float(q) for q in v.min(axis=0)], "max": [float(q) for q in v.max(axis=0)]}), (f.reshape(-1), 5125, "SCALAR", {})):
            raw = data.tobytes()
            views.append({"buffer": 0, "byteOffset": size, "byteLength": len(raw)})
            accessors.append({"bufferView": len(views) - 1, "componentType": kind, "count": len(data), "type": wide, **more})
            blobs.append(raw)
            size += len(raw)
        materials.append({"pbrMetallicRoughness": {"baseColorFactor": list(paint), "metallicFactor": 0, "roughnessFactor": 0.6}, **({"alphaMode": "BLEND"} if paint[3] < 1 else {})})
        primitives.append({"attributes": {"POSITION": len(accessors) - 2}, "indices": len(accessors) - 1, "material": len(materials) - 1})
    said = json.dumps({"asset": {"version": "2.0", "generator": "embeddyn"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}], "meshes": [{"primitives": primitives}],
                       "materials": materials, "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": size}]}).encode()
    said += b" " * (-len(said) % 4)
    return b"glTF" + struct.pack("<II", 2, 28 + len(said) + size) + struct.pack("<I", len(said)) + b"JSON" + said + struct.pack("<I", size) + b"BIN\0" + b"".join(blobs)


def link_of(machine: dict[str, Any], name: str) -> str:
    return next(link for rule, link in machine["rules"] if re.search(rule, name))


def sorted_out(machine: dict[str, Any], bodies: list[tuple[str, np.ndarray, np.ndarray, tuple[float, ...]]]) -> dict[str, bytes]:
    """The GLB of every link."""
    turn, zero = np.array(machine["turn"], dtype=float), np.array(machine["zero"], dtype=float)
    chosen = []
    for k, (name, corners, faces, paint) in enumerate(bodies):
        link = machine["of"][k] if "of" in machine else link_of(machine, name) if float(np.ptp(corners, axis=0).max()) >= machine.get("small", 0) else ""
        if link:
            paint = next((p for rule, p in machine["paint"] if re.search(rule, name)), paint)
            paint = (*paint[:3], min(paint[3], machine.get("glass", {}).get(link, 1)))
            at = corners @ turn.T
            at = at - (np.array(machine["floor"], dtype=float) if "floor" in machine else _zero(machine, turn, zero)) - np.array(machine["links"][link], dtype=float)
            if link in machine.get("shut", {}):
                c, s = (f(np.radians(machine["shut"][link])) for f in (np.cos, np.sin))
                about = "xyz".index(machine.get("about", {}).get(link, "x"))
                a, b = (about + 1) % 3, (about + 2) % 3
                at[:, a], at[:, b] = at[:, a] * c - at[:, b] * s, at[:, a] * s + at[:, b] * c
            chosen.append((link, at, faces, tuple(round(float(v), 3) for v in paint)))
    cell = float(machine["cell"])
    thin = chosen
    while True:                                                    # each time from what is left: the first round has nearly all the work
        thin = [(link, *thinned(v, f, min(cell, max(0.3, float(np.ptp(v, axis=0).max()) / 6))), paint) for link, v, f, paint in thin if len(f)]
        if sum(len(f) for _, _, f, _ in thin) <= machine["budget"] or cell > 60:
            break
        cell *= 1.3
    out: dict[str, dict[Any, list[Any]]] = {}
    for link, v, f, paint in thin:
        if len(f):
            out.setdefault(link, {}).setdefault(paint, []).append((v / 1000, f))
    return {link: _glb(groups) for link, groups in out.items()}


def _zero(machine: dict[str, Any], turn: np.ndarray, zero: np.ndarray) -> np.ndarray:
    """``zero`` is told in the CAD's axes: x, z (up or down), y."""
    return turn @ np.array([zero[0], zero[2], zero[1]])


# -- fetch and make --------------------------------------------------------------------------------------------------------------
def _here(machine: dict[str, Any], name: str) -> Path | None:
    above, given = Path(__file__).resolve().parents, os.environ.get("EMBEDDYN_VENDOR")
    for folder in ([Path(given)] if given else []) + [above[k] / "vendor" for k in (4, 5) if k < len(above)]:
        path = folder / "open_machines" / machine["folder"] / name
        if path.is_file():
            return path
    return None


def _fetched(machine: dict[str, Any], name: str, work: Path, say: Callable[[str], None]) -> Path:
    found = _here(machine, name)
    if found is not None:
        return found
    url, size = machine["files"][name]
    target = work / name
    say(f"fetching {name}, {size / 1e6:.0f} MB, from {machine['source']}")
    request = urllib.request.Request(url, headers={"User-Agent": "embeddyn"})
    with urllib.request.urlopen(request, timeout=60, context=web_trust()) as answer, target.open("wb") as out:
        shutil.copyfileobj(answer, out)
    if target.stat().st_size != size:
        raise ValueError(f"{name}: {target.stat().st_size} bytes came, {size} were expected: it has changed at its source, or the way was cut")
    return target


def make(which: str, say: Callable[[str], None] = lambda text: None) -> list[str]:
    """Fetch a machine and write the models of its links. Returns their names."""
    machine = MACHINES[which]
    home = data_dir() / which
    home.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="machine-", dir=home.parent) as folder:
        work = Path(folder)
        ready = _here(machine, machine["made"])
        if ready is None:
            ready = _converted(machine, work, say)
        say("sorting its parts into links")
        if "given" in machine:
            from . import machinecad, machineimport
            bodies = [b for b in parts(ready) if len(b[1]) and len(b[2])]
            models = machineimport._models(bodies, {"draft": machinecad.understood(bodies, say, None, machine["given"])})
        else:
            models = sorted_out(machine, parts(ready))
        for link, data in models.items():
            (work / f"{link}.glb.new").write_bytes(data)
            (work / f"{link}.glb.new").replace(home / f"{link}.glb")
        for name in machine["files"]:
            if name.upper().startswith("LICEN"):
                shutil.copyfile(_fetched(machine, name, work, say), home / name)
        (home / "SOURCE.txt").write_text(f"{machine['name']}: {machine['about']}\nFrom {machine['source']}, licence {machine['license']}.\n"
                                         "Changed by embeddyn: sorted into the links that move, small parts left out, fewer triangles, some colours.\n", encoding="utf-8")
    say("ready")
    return sorted(models)


def _converted(machine: dict[str, Any], work: Path, say: Callable[[str], None]) -> Path:
    return converted(_fetched(machine, machine.get("archive") or machine["cad"], work, say), work, say)


def converted(cad: Path, work: Path, say: Callable[[str], None]) -> Path:
    """The GLB that SolidCraft makes of a STEP file, or of the one in a zip."""
    from . import mechanical
    program = mechanical.cli()
    if program is None:
        raise ValueError("SolidCraft reads the CAD, and is not built here yet: open the Mechanical workspace once")
    if cad.suffix == ".zip":
        with zipfile.ZipFile(cad) as archive:                     # one STEP file is taken from it, under a name of ours
            inside = max((n for n in archive.infolist() if n.filename.lower().endswith((".step", ".stp"))), key=lambda n: n.file_size, default=None)
            if inside is None:
                raise ValueError(f"there is no STEP file in {cad.name}")
            with archive.open(inside) as src, (work / "cad.step").open("wb") as out:
                shutil.copyfileobj(src, out)
        cad = work / "cad.step"
    say("SolidCraft reads the CAD; this takes minutes")
    out = work / "cad.glb"
    done = subprocess.run([program, "run", "--in", str(cad), "--out", str(out), "--quiet", "--allow-errors"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=3600, cwd=work)
    if not out.is_file():
        raise ValueError(f"SolidCraft could not read it: {(done.stderr or done.stdout).strip()[-200:]}")
    return out


def start(which: str) -> dict[str, Any]:
    """Make it in the background, once; :func:`state` tells how far it is."""
    if which not in MACHINES:
        raise ValueError(f"there is no machine {which!r}; there are {', '.join(MACHINES)}")
    with _LOCK:
        if _JOBS.get(which, {}).get("state") == "working":
            return state(which)
        job = _JOBS[which] = {"state": "working", "said": "begins"}

    def work() -> None:
        try:
            make(which, lambda text: job.update(said=text))
            job.update(state="ready")
        except Exception as error:      # noqa: BLE001  told to the user
            job.update(state="failed", said=str(error))
    threading.Thread(target=work, name=f"machine-{which}", daemon=True).start()
    return state(which)


def state(which: str) -> dict[str, Any]:
    machine = MACHINES[which]
    size = sum(size for name, (_, size) in machine["files"].items() if _here(machine, name) is None)
    here = all((data_dir() / which / f"{link}.glb").is_file() for link in machine["links"])
    return {"id": which, "name": machine["name"], "about": machine["about"], "license": machine["license"], "source": machine["source"], "megabytes": round(size / 1e6), "here": here, **_JOBS.get(which, {"state": "ready" if here else "", "said": ""})}


if __name__ == "__main__":
    print("\n".join(make(sys.argv[1], lambda text: print(text, flush=True))))
