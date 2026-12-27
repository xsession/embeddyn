"""A 3-D body of one's own on the server: is its model whole, which pins has it, and the model files it shows.

The model is described in static/bodymodel.js, which works out sizes, constraints and motion where it is drawn. Here only
what a project or a library part must not get wrong is checked: names, references and the kinds of things."""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

PART = "scene_model"
SHAPES = ("box", "cylinder", "tube", "cone", "ball", "wedge", "prism", "file", "gear", "rack")
AXES, FACES = ("x", "y", "z"), ("low", "mid", "high")
MOST = 400                                               # shapes in one body
_NAME = re.compile(r"^[A-Za-z_]\w*$")
STARTER: dict[str, Any] = {                              # what the library's "Own 3-D body" is before it is edited
    "params": [{"name": "length", "value": 120, "unit": "mm", "min": 20, "max": 400}],
    "solids": [
        {"id": "base", "shape": "box", "size": [50, 40, 40], "at": [0, 20, 0], "turn": [0, 0, 0], "color": "#3d434c", "fixed": True},
        {"id": "arm", "shape": "box", "size": ["length", 8, 16], "at": [60, 44, 0], "turn": [0, 0, 0], "color": "#2f6fdf", "rides": "angle"}],
    "rules": [{"axis": "y", "a": "arm", "af": "low", "b": "base", "bf": "high", "gap": 0},
              {"axis": "x", "a": "arm", "af": "low", "b": "base", "bf": "mid", "gap": 0}],
    "joints": [{"id": "angle", "type": "turn", "axis": "y", "of": "base", "at": [0, 0, 0], "rides": "", "min": "", "max": "", "reverse": False, "drive": "pin"}]}


def pins(model: dict[str, Any]) -> list[dict[str, Any]]:
    """One for each joint that a signal moves; the others follow a formula."""
    return [{"name": str(j["id"]), "direction": "in", "unit": "rad" if j.get("type") == "turn" else "m"}
            for j in model.get("joints") or [] if j.get("drive") in (None, "", "pin")]


def check(model: Any) -> list[str]:
    """What is wrong with it, in words; nothing: it can be drawn."""
    if not isinstance(model, dict) or not all(isinstance(model.get(k) or [], list) for k in ("params", "solids", "rules", "joints")):
        return ["the body has no model"]
    params, solids, rules, joints = (list(model.get(k) or []) for k in ("params", "solids", "rules", "joints"))
    if not all(isinstance(item, dict) for item in [*params, *solids, *rules, *joints]):
        return ["the body's model is damaged"]
    out = []
    if not solids:
        out.append("the body has no shape yet: add one")
    if len(solids) > MOST:
        out.append(f"the body has {len(solids)} shapes; {MOST} are the most")
    seen: set[str] = set()
    for name in [*(p.get("name") for p in params), *(s.get("id") for s in solids), *(j.get("id") for j in joints)]:
        name = str(name or "")
        if not _NAME.match(name):
            out.append(f"{name or 'a name that is empty'}: a name begins with a letter and has letters, digits and _ only")
        elif name in seen:
            out.append(f"there are two things called {name}")
        seen.add(name)
    shapes, moves = {str(s.get("id")) for s in solids}, {str(j.get("id")) for j in joints}
    for s in solids:
        if s.get("shape") not in SHAPES:
            out.append(f"{s.get('id')}: there is no shape {s.get('shape')!r}")
        if s.get("shape") == "file" and not s.get("file"):
            out.append(f"{s.get('id')}: choose its model file")
        if s.get("rides") and s["rides"] not in moves:
            out.append(f"{s.get('id')}: it moves with {s['rides']}, which is not there")
    for r in rules:
        if r.get("axis") not in AXES or not {r.get("af", "mid"), r.get("bf", "mid")} <= set(FACES):
            out.append("a constraint has no direction")
        for end in filter(None, (r.get("a"), r.get("b"))):
            if end not in shapes:
                out.append(f"a constraint names {end}, which is not there")
    for j in joints:
        if j.get("type") not in ("turn", "slide") or j.get("axis") not in AXES:
            out.append(f"{j.get('id')}: does it turn or slide, and along which axis?")
        if j.get("of") and j["of"] not in shapes:
            out.append(f"{j.get('id')}: it is placed on {j['of']}, which is not there")
        if j.get("rides") and j["rides"] not in moves:
            out.append(f"{j.get('id')}: it is carried by {j['rides']}, which is not there")
    return out


FORMATS = (".stl", ".obj", ".glb", ".wrl", ".vrml", ".zip")
CAD = (".step", ".stp", ".sc", ".solidcraft")            # read through SolidCraft
UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4}


def _where(file: str, root: Path) -> Path:
    path = Path(file).expanduser()
    return path if path.is_absolute() else root / path


def stamp(file: str, root: Path) -> str:
    """Another one when the file has changed."""
    try:
        info = _where(file, root).stat()
    except OSError:
        return ""
    return f"{info.st_mtime_ns:x}-{info.st_size:x}"


def _middle(positions: Any, scale: float) -> list[float]:
    """The middle of a part in its file, in the viewers' frame, mm: a part that was moved in the CAD program is told by it."""
    m = (positions.min(axis=0) + positions.max(axis=0)) / 2 * scale
    return [round(float(v), 3) + 0.0 for v in (m[0], m[2], -m[1])]


def _read(file: str, root: Path, unit: str) -> tuple[list[dict[str, Any]], float]:
    """(its triangles, millimetres in one of its units). ``unit`` is what the file does not say: its unit, and ``y`` when y is
    up in it instead of z ("cm", "y", "cm y")."""
    said = unit.split()
    meshes, scale = _triangles(file, root, next((u for u in said if u in UNITS), ""))
    if "y" in said and Path(file).suffix.lower() != ".glb":          # a GLB has y up always, and is read so
        meshes = [{**m, "positions": m["positions"][:, [0, 2, 1]] * [1, -1, 1]} for m in meshes]
    return meshes, scale


def _triangles(file: str, root: Path, unit: str) -> tuple[list[dict[str, Any]], float]:
    from ..boardkit import displays
    path = _where(file, root)
    if path.suffix.lower() not in FORMATS + CAD:
        raise ValueError(f"{path.name}: choose a STEP, STL, OBJ, GLB or VRML file, or a SolidCraft design")
    if not path.is_file():
        raise ValueError(f"there is no file {path}")
    if path.suffix.lower() in CAD:                       # exact geometry, in the units it names itself
        return displays.read_model("cad.glb", _from_step(path)), displays.default_scale("cad.glb")
    return displays.read_model(path.name, path.read_bytes()), UNITS.get(unit) or displays.default_scale(path.name)


_STEP: dict[tuple[str, int, int], bytes] = {}            # the last STEP files, as GLB: converting takes seconds


def _from_step(path: Path) -> bytes:
    from . import mechanical
    stat = path.stat()
    key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    if key in _STEP:
        return _STEP[key]
    program = mechanical.cli()
    if program is None:
        raise ValueError(f"{path.name}: STEP is read by SolidCraft, which is not built here yet: open the Mechanical workspace once, or export GLB, OBJ or STL")
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "cad.glb"
        try:
            done = subprocess.run([program, "run", "--in", str(path.resolve()), "--out", str(out), "--quiet", "--allow-errors"], capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, timeout=300, cwd=folder)
        except subprocess.TimeoutExpired:
            raise ValueError(f"{path.name}: SolidCraft needs more than 5 minutes to read it: export fewer parts, or GLB") from None
        if not out.is_file():
            said = (done.stderr or done.stdout).strip().splitlines()
            raise ValueError(f"{path.name}: SolidCraft could not read it{': ' + said[-1][:200] if said else ''}")
        data = out.read_bytes()
    while len(_STEP) >= 3:
        _STEP.pop(next(iter(_STEP)), None)
    _STEP[key] = data
    return data


def mesh(file: str, root: Path, unit: str = "") -> dict[str, Any]:
    """A model file for the 3-D views: centred, its foot at 0, in millimetres, with its box."""
    from ..boardkit import displays
    import numpy as np
    meshes, scale = _read(file, root, unit)
    return {**displays.mesh_scene(meshes, scale, [0, 0, 0], [0, 0, 0]), "place": _middle(np.concatenate([m["positions"] for m in meshes]), scale)}


def _pieces(positions: Any) -> list[Any]:
    """Triangles that share corners stay together: the separate pieces of a file that names none, the largest first."""
    import numpy as np
    size = float(np.ptp(positions, axis=0).max()) or 1.0
    corner = np.unique(np.round(positions / (size * 1e-6)).astype(np.int64), axis=0, return_inverse=True)[1].reshape(-1, 3)
    label = np.arange(corner.max() + 1)
    while True:                                          # each corner takes the least label of its triangles, until nothing changes
        least = label[corner].min(axis=1)
        new = label.copy()
        for k in range(3):
            np.minimum.at(new, corner[:, k], least)
        new = new[new]                                   # and that of its label's own corner: long chains end soon
        if (new == label).all():
            break
        label = new
    of = label[corner[:, 0]]
    names, counts = np.unique(of, return_counts=True)
    rows = positions.reshape(-1, 3, 3)
    return [rows[of == names[k]].reshape(-1, 3) for k in np.argsort(-counts, kind="stable")]


def assembly(file: str, root: Path, unit: str = "") -> dict[str, Any]:
    """The parts of an assembly, each a model of its own with the place of its middle: {parts: [{name, at, box, meshes}], triangles}.

    A part is a named object of the file (a body of a STEP or GLB, an ``o`` or ``g`` of an OBJ, a solid of a text STL). Where
    there is only one, the pieces that do not touch each other are the parts."""
    import numpy as np
    from ..boardkit import displays
    meshes, scale = _read(file, root, unit)
    meshes = [m for m in meshes if len(m["positions"])]
    if sum(len(m["positions"]) // 3 for m in meshes) > displays.MAX_TRIANGLES:
        raise ValueError(f"{Path(file).name} has more than {displays.MAX_TRIANGLES} triangles: export it coarser, or without its small parts")
    groups: dict[Any, list[dict[str, Any]]] = {}
    for k, m in enumerate(meshes):
        groups.setdefault(m["node"] if "node" in m else m["part"] if "part" in m else k, []).append(m)
    if len(groups) == 1 and len(meshes) == 1:
        found = _pieces(meshes[0]["positions"])
        groups = {k: [{**meshes[0], "positions": p, "part": meshes[0].get("part") if len(found) == 1 else ""}] for k, p in enumerate(found[: MOST + 1])}
    if len(groups) > MOST:
        raise ValueError(f"{Path(file).name} has more than {MOST} parts, the most in one body: export it without screws and other small parts, or take it as one shape")
    every = np.concatenate([m["positions"] for m in meshes]) * scale
    low, high = every.min(axis=0), every.max(axis=0)
    out, taken = [], set()
    for rows in groups.values():
        first = re.sub(r"\W+", "_", rows[0].get("part") or "").strip("_").lower() or "part"
        first = first if first[0].isalpha() else f"part_{first}"
        name, n = first, 1
        while name in taken:
            n += 1
            name = f"{first}_{n}"
        taken.add(name)
        here = np.concatenate([m["positions"] for m in rows]) * scale
        middle = (here.min(axis=0) + here.max(axis=0)) / 2
        scene = displays.mesh_scene(rows, scale, [0, 0, 0], [0, 0, 0])
        # the viewers' frame: y up, z to the front; the whole stands in the middle, its foot at 0
        at = [middle[0] - (low[0] + high[0]) / 2, middle[2] - low[2], (low[1] + high[1]) / 2 - middle[1]]
        out.append({"name": name, "at": [round(float(v), 3) + 0.0 for v in at], "place": _middle(here, 1.0), "box": scene["box"], "meshes": scene["meshes"]})
    return {"parts": out, "triangles": len(every) // 3}


def design(mechanical: Any, file: str, root: Path, shape: dict[str, Any] | None = None, name: str = "") -> dict[str, Any]:
    """A SolidCraft design to edit: {name, file}. A design in the designs folder is itself; a STEP file or a design elsewhere
    becomes a new one there, the file stays as it is; ``shape`` {shape, size, wall, color} is drawn as a new one."""
    from . import mechanical as cad
    if not cad.cli():
        raise ValueError("SolidCraft is not built here yet: open the Mechanical workspace once, the Lab then builds it")
    folder = cad.data_dir()
    path = _where(file, root) if file else None
    if path is not None:
        if path.suffix.lower() not in CAD:
            raise ValueError(f"{path.name} is a mesh, only triangles: SolidCraft edits exact shapes. Use the STEP file of it")
        if not path.is_file():
            raise ValueError(f"there is no file {path}")
        if path.resolve().parent == folder.resolve() and path.suffix.lower() == ".sc":
            return {"name": path.name, "file": str(path)}
    stem = re.sub(r"[^\w-]+", "_", (path.stem if path else name) or "part").strip("_") or "part"
    target, n = folder / f"{stem}.sc", 1
    while target.exists():
        n += 1
        target = folder / f"{stem}_{n}.sc"
    folder.mkdir(parents=True, exist_ok=True)
    if path is not None:
        mechanical._cli(["run", "--in", str(path.resolve()), "--save", str(target), "--quiet", "--allow-errors"])
        return {"name": target.name, "file": str(target)}
    with tempfile.TemporaryDirectory() as work:
        script = Path(work) / "shape.json"
        script.write_text(json.dumps({"commands": _drawn(shape or {}, stem)}), encoding="utf-8")
        return mechanical.create(target.name, script)


def _drawn(shape: dict[str, Any], name: str) -> list[dict[str, Any]]:
    """The commands that draw one of the editor's shapes; its foot is at 0, z is up there."""
    x, y, z = (float(v) for v in shape["size"])
    if not all(0 < v < 1e5 for v in (x, y, z)):
        raise ValueError("the shape has no size")
    kind = shape.get("shape")
    if kind == "box":
        made = [{"command": "solid.box", "params": {"length": x, "width": z, "height": y, "center": [0, 0, y / 2], "body_name": name}}]
    elif kind in ("cylinder", "tube"):
        made = [{"command": "solid.cylinder", "params": {"diameter": x, "height": y, "body_name": name}}]
        if kind == "tube":
            made.append({"command": "solid.cylinder", "params": {"diameter": x - 2 * float(shape["wall"]), "height": y, "operation": "cut", "targets": [name]}})
    else:
        raise ValueError("a box, a cylinder or a tube can go to SolidCraft: draw the others there from one of these")
    if re.fullmatch(r"#[0-9a-fA-F]{6}", str(shape.get("color") or "")):
        made.append({"command": "appearance.assign", "params": {"bodies": [name], "color": shape["color"]}})
    return made
