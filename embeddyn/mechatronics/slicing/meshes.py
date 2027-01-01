"""Models to print: STL, OBJ, 3MF and AMF read into triangles; simple bodies made here; STEP by SolidCraft.

A model is a numpy array (triangles, 3 corners, 3) in mm, with its middle at x = y = 0 and its foot at z = 0. It is kept in a file named
after its content, so a plate refers to a model by that name."""
from __future__ import annotations

import hashlib
import io
import math
import os
import re
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import numpy as np

ENDINGS = (".stl", ".obj", ".3mf", ".amf", ".step", ".stp", ".sc")
MOST = 12_000_000                                          # triangles
UNITS = {"micron": 0.001, "millimeter": 1.0, "centimeter": 10.0, "inch": 25.4, "foot": 304.8, "meter": 1000.0}


def _stl(data: bytes) -> np.ndarray:
    if len(data) >= 84:
        count = int.from_bytes(data[80:84], "little")
        if len(data) >= 84 + 50 * count and count and not (data[:5].lower() == b"solid" and len(data) != 84 + 50 * count and b"facet" in data[:600]):
            kind = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
            return np.frombuffer(data, kind, count, 84)["v"].astype(np.float32)
    numbers = re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data)
    if not numbers or len(numbers) % 3:
        raise ValueError("this is no STL file, or it is cut off")
    return np.array(numbers, dtype=np.float64).astype(np.float32).reshape(-1, 3, 3)


def _obj(data: bytes) -> np.ndarray:
    points: list[list[float]] = []
    faces: list[tuple[int, int, int]] = []
    for line in data.decode("utf-8", "replace").splitlines():
        words = line.split()
        if not words:
            continue
        if words[0] == "v":
            points.append([float(w) for w in words[1:4]])
        elif words[0] == "f":
            at = [int(w.split("/")[0]) for w in words[1:]]
            at = [k - 1 if k > 0 else len(points) + k for k in at]
            faces += [(at[0], at[k], at[k + 1]) for k in range(1, len(at) - 1)]
    if not faces:
        raise ValueError("there are no faces in this OBJ file")
    return np.array(points, dtype=np.float32)[np.array(faces)]


def _matrix(text: str | None) -> np.ndarray:
    m = np.eye(4)
    if text:
        m[:, :3] = np.array([float(v) for v in text.split()]).reshape(4, 3)
    return m


def _3mf(data: bytes) -> list[tuple[str, np.ndarray]]:
    """The bodies of a 3MF file where they stand, those that are only printed around (modifiers) left out."""
    with zipfile.ZipFile(io.BytesIO(data)) as held:
        files = {"/" + n.lstrip("/"): n for n in held.namelist()}
        trees: dict[str, ElementTree.Element] = {}

        def tree(path: str) -> ElementTree.Element:
            if path not in trees:
                text = held.read(files[path])
                if b"<!DOCTYPE" in text or b"<!ENTITY" in text:
                    raise ValueError("this 3MF file has definitions that are not allowed in it")
                trees[path] = ElementTree.fromstring(text)
            return trees[path]
        main = next((p for p in files if p.lower() == "/3d/3dmodel.model"), next((p for p in files if p.lower().endswith(".model")), None))
        if main is None:
            raise ValueError("there is no model in this 3MF file")
        names, left = {}, set()
        if "/Metadata/model_settings.config" in files:
            for thing in tree("/Metadata/model_settings.config").iter("object"):
                names[thing.get("id")] = next((m.get("value") for m in thing.findall("metadata") if m.get("key") == "name"), "")
                left |= {(thing.get("id"), p.get("id")) for p in thing.findall("part") if p.get("subtype", "normal_part") != "normal_part"}

        def bare(name: str) -> str:
            return name.rsplit("}", 1)[-1]

        def body(path: str, which: str, at: np.ndarray, top: str, depth: int = 0) -> list[np.ndarray]:
            if depth > 12:
                raise ValueError("this 3MF file refers to itself")
            thing = next((o for o in tree(path).iter() if bare(o.tag) == "object" and o.get("id") == which), None)
            if thing is None:
                return []
            made: list[np.ndarray] = []
            for child in thing:
                if bare(child.tag) == "mesh":
                    rows = {bare(c.tag): c for c in child}
                    points = np.array([[float(v.get(k, 0)) for k in "xyz"] for v in rows["vertices"]], dtype=np.float64).reshape(-1, 3)
                    faces = np.array([[int(t.get(k, 0)) for k in ("v1", "v2", "v3")] for t in rows["triangles"]], dtype=np.int64).reshape(-1, 3)
                    made.append((np.c_[points, np.ones(len(points))] @ at)[:, :3][faces])
                elif bare(child.tag) == "components":
                    for part in child:
                        if (top, part.get("objectid")) in left:
                            continue
                        other = next((v for k, v in part.attrib.items() if bare(k) == "path"), None)
                        made += body(other or path, part.get("objectid", ""), _matrix(part.get("transform")) @ at, top, depth + 1)
            return made
        unit = np.diag([UNITS.get(tree(main).get("unit", "millimeter"), 1.0)] * 3 + [1.0])
        found = []
        for item in (i for b in tree(main) if bare(b.tag) == "build" for i in b):
            which = item.get("objectid", "")
            if item.get("printable") != "0" and (made := body(main, which, _matrix(item.get("transform")) @ unit, which)):
                called = names.get(which) or next((o.get("name") for o in tree(main).iter() if bare(o.tag) == "object" and o.get("id") == which), None)
                found.append((called or f"body {len(found) + 1}", np.concatenate(made).astype(np.float32)))
    if not found:
        raise ValueError("there is no body to print in this 3MF file")
    return found


def _amf(data: bytes) -> list[tuple[str, np.ndarray]]:
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as held:
            data = held.read(held.namelist()[0])
    if b"<!ENTITY" in data:
        raise ValueError("this AMF file has definitions that are not allowed in it")
    tree = ElementTree.fromstring(data)
    scale, found = UNITS.get(tree.get("unit", "millimeter"), 1.0), []
    for thing in tree.iter("object"):
        points = np.array([[float(c.findtext(k, "0")) for k in "xyz"] for c in thing.iter("coordinates")], dtype=np.float32).reshape(-1, 3) * scale
        faces = np.array([[int(t.findtext(k, "0")) for k in ("v1", "v2", "v3")] for t in thing.iter("triangle")], dtype=np.int64).reshape(-1, 3)
        if len(faces):
            found.append((f"body {len(found) + 1}", points[faces].astype(np.float32)))
    if not found:
        raise ValueError("there is no body in this AMF file")
    return found


def _solid(path: Path, data: bytes) -> list[tuple[str, np.ndarray]]:
    """Exact bodies as triangles, by SolidCraft, 0.01 mm beside them at most."""
    import subprocess

    from ..gui import mechanical
    program = mechanical.cli()
    if not program:
        raise ValueError("STEP files are turned into triangles by SolidCraft, which is not here yet: add it with the module “3-D CAD and physics” in the settings, or save the model as STL or 3MF")
    with tempfile.TemporaryDirectory(prefix="embeddyn-step-") as held:
        file, out = Path(held) / f"model{path.suffix.lower()}", Path(held) / "model.3mf"
        file.write_bytes(data)
        try:
            done = subprocess.run([program, "run", "--in", str(file), "--out", str(out), "--chord", "0.01", "--quiet"], cwd=held, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=600)
        except subprocess.TimeoutExpired:
            raise ValueError(f"{path.name}: turning it into triangles took over ten minutes") from None
        if done.returncode or not out.is_file():
            raise ValueError(f"{path.name}: {(done.stderr or done.stdout).strip()[-300:] or 'SolidCraft could not read it'}")
        found = _3mf(out.read_bytes())
    return [(path.stem if len(found) == 1 else called, body) for called, body in found]


def read(name: str, data: bytes) -> list[tuple[str, np.ndarray]]:
    """[(name, triangles)] of a file. 3MF and AMF may hold several bodies; they keep their places to each other."""
    path = Path(name)
    ending = path.suffix.lower()
    if ending == ".stl":
        found = [(path.stem, _stl(data))]
    elif ending == ".obj":
        found = [(path.stem, _obj(data))]
    elif ending == ".3mf":
        found = _3mf(data)
    elif ending == ".amf":
        found = _amf(data)
    elif ending in (".step", ".stp", ".sc"):
        found = _solid(path, data)
    else:
        raise ValueError(f"{path.name}: models can be {', '.join(e[1:].upper() for e in ENDINGS if e not in ('.stp', '.sc'))}")
    for called, body in found:
        if not np.isfinite(body).all():
            raise ValueError(f"{called} has corners that are no numbers")
        if len(body) > MOST:
            raise ValueError(f"{called} has {len(body):,} triangles; {MOST:,} are the most")
    return found


def centred(body: np.ndarray) -> tuple[np.ndarray, list[float]]:
    """The body with its middle at 0, 0 and its foot at 0, and where that point was."""
    low, high = body.reshape(-1, 3).min(0), body.reshape(-1, 3).max(0)
    at = np.array([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]])
    return (body - at).astype(np.float32), [float(v) for v in at]


def welded(body: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(points, faces): corners that are at the same place are one."""
    flat = np.ascontiguousarray(body.reshape(-1, 3) + np.float32(0))             # -0.0 is 0.0
    _, first, back = np.unique(flat.view([("", flat.dtype)] * 3).ravel(), return_index=True, return_inverse=True)
    return flat[first], back.reshape(-1, 3)


def facts(body: np.ndarray) -> dict[str, Any]:
    """Size, volume and whether the surface is closed."""
    points, faces = welded(body)
    whole = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]
    a, b = whole[:, [0, 1, 2]].ravel(), whole[:, [1, 2, 0]].ravel()
    one_way, back = a.astype(np.int64) * len(points) + b, b.astype(np.int64) * len(points) + a
    edges, counts = np.unique(np.minimum(one_way, back), return_counts=True)
    c = body.astype(np.float64)
    volume = float(np.einsum("ij,ij->i", c[:, 0], np.cross(c[:, 1], c[:, 2])).sum() / 6)
    low, high = points.min(0), points.max(0)
    return {"triangles": len(body), "size": [float(v) for v in high - low], "volume": abs(volume) / 1000, "inside_out": volume < 0,
            "open_edges": int((counts == 1).sum()), "odd_edges": int((counts > 2).sum())}


def stl(body: np.ndarray) -> bytes:
    kind = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rows = np.zeros(len(body), kind)
    rows["v"] = body
    normal = np.cross(body[:, 1] - body[:, 0], body[:, 2] - body[:, 0])
    length = np.linalg.norm(normal, axis=1, keepdims=True)
    rows["n"] = np.divide(normal, length, out=np.zeros_like(normal), where=length > 0)
    return b"made by embeddyn".ljust(80, b" ") + len(body).to_bytes(4, "little") + rows.tobytes()


def simple(kind: str, size: list[float]) -> np.ndarray:
    """A box, cylinder, cone, ball or ring of a size [x, y, z] in mm."""
    x, y, z = (float(v) for v in size)
    if min(x, y, z) <= 0 or max(x, y, z) > 5000:
        raise ValueError("a body needs a size between 0 and 5000 mm")
    if kind == "box":
        p = np.array([[i & 1, i >> 1 & 1, i >> 2 & 1] for i in range(8)], dtype=np.float64) * [x, y, z]
        f = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4), (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]
        return centred(p[np.array(f)])[0]
    turn = 96
    if kind in ("cylinder", "cone"):
        profile = [(0.0, 0.0), (0.5, 0.0), (0.5 if kind == "cylinder" else 0.0, 1.0), (0.0, 1.0)]
    elif kind == "ball":
        profile = [(0.5 * math.sin(a), 0.5 - 0.5 * math.cos(a)) for a in np.linspace(0, math.pi, turn // 2 + 1)]
        profile[0], profile[-1] = (0.0, 0.0), (0.0, 1.0)
    elif kind == "ring":                                     # a tube with a wall of a quarter of its size
        profile = [(0.25, 0.0), (0.5, 0.0), (0.5, 1.0), (0.25, 1.0), (0.25, 0.0)]
    else:
        raise ValueError(f"unknown body {kind!r}")
    angle = np.arange(turn + 1) % turn * 2 * math.pi / turn
    rings = [np.c_[r * np.cos(angle) * x, r * np.sin(angle) * y, np.full(turn + 1, h * z)] for r, h in profile]
    made = []
    for a, b in zip(rings, rings[1:]):
        for k in range(turn):
            for t in ((a[k], a[k + 1], b[k + 1]), (a[k], b[k + 1], b[k])):
                if not (np.allclose(t[0], t[1]) or np.allclose(t[1], t[2]) or np.allclose(t[0], t[2])):
                    made.append(t)
    return centred(np.array(made))[0]


def pieces(body: np.ndarray) -> list[np.ndarray]:
    """The bodies that do not touch each other, the largest first."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    points, faces = welded(body)
    a, b = np.r_[faces[:, 0], faces[:, 1]], np.r_[faces[:, 1], faces[:, 2]]
    count, which = connected_components(coo_matrix((np.ones(len(a), dtype=np.int8), (a, b)), shape=(len(points),) * 2), directed=False)
    if count > 500:
        raise ValueError(f"this model falls into {count} pieces")
    own = which[faces[:, 0]]
    return sorted((body[own == n] for n in range(count) if (own == n).any()), key=len, reverse=True)


def cut(body: np.ndarray, normal: Any, far: float) -> tuple[np.ndarray, np.ndarray]:
    """(above, below) the plane of the points p with normal · p = far, the cut closed by flat faces."""
    import shapely
    n = np.array(normal, dtype=np.float64)
    n /= np.linalg.norm(n)
    u = np.cross(n, [1, 0, 0] if abs(n[0]) < 0.8 else [0, 1, 0])
    u /= np.linalg.norm(u)
    frame = np.array([u, np.cross(n, u), n])
    p = body.astype(np.float64) @ frame.T
    p[..., 2] -= far
    size = float(np.ptp(p.reshape(-1, 3), axis=0).max())
    p[np.abs(p[..., 2]) < 1e-6 * size, 2] = 1e-6 * size                       # no corner lies in the plane itself
    up = p[..., 2] > 0
    count = up.sum(1)
    sides, edges = {True: [p[count == 3]], False: [p[count == 0]]}, []
    for lone_up in (True, False):
        rows = p[count == (1 if lone_up else 2)]
        if not len(rows):
            continue
        lone = np.argmax((rows[..., 2] > 0) == lone_up, axis=1)
        k = np.arange(len(rows))
        a, b, c = rows[k, lone], rows[k, (lone + 1) % 3], rows[k, (lone + 2) % 3]
        ab, ac = (a + (q - a) * (a[:, 2] / (a[:, 2] - q[:, 2]))[:, None] for q in (b, c))
        ab, ac = ab.round(5), ac.round(5)                             # the faces that close the cut share these corners exactly
        ab[:, 2] = ac[:, 2] = 0
        sides[lone_up].append(np.stack([a, ab, ac], 1))
        sides[not lone_up] += [np.stack([ab, b, c], 1), np.stack([ab, c, ac], 1)]
        edges.append(np.stack([ab, ac], 1)[..., :2])
    if not edges or not len(sides[True][0]) + sum(map(len, sides[True][1:])) or not sum(map(len, sides[False])):
        raise ValueError("the plane does not cut this model")
    lines = shapely.linestrings(np.concatenate(edges))
    faces = shapely.get_parts(shapely.polygonize(shapely.get_parts(shapely.union_all(lines[shapely.length(lines) > 0]))))
    # a face of the cut is inside when an odd number of outlines goes around it
    cap = []
    flat = np.concatenate(edges)
    for face in faces:
        q = np.array(face.representative_point().coords[0]) + [0, 1e-7 * size]
        hit = (flat[:, 0, 1] > q[1]) != (flat[:, 1, 1] > q[1])
        e = flat[hit]
        x = e[:, 0, 0] + (q[1] - e[:, 0, 1]) * (e[:, 1, 0] - e[:, 0, 0]) / (e[:, 1, 1] - e[:, 0, 1])
        if (x > q[0]).sum() % 2:
            for t in shapely.get_parts(shapely.constrained_delaunay_triangles(face)):
                r = np.array(t.exterior.coords)[:3]
                cap.append(r if np.cross([*(r[1] - r[0]), 0], [*(r[2] - r[0]), 0])[2] > 0 else r[::-1])
    made = []
    flat_cap = np.dstack([np.array(cap).reshape(-1, 3, 2), np.zeros((len(cap), 3))]) if cap else np.zeros((0, 3, 3))
    for above in (True, False):
        whole = np.concatenate([*sides[above], flat_cap[:, ::-1] if above else flat_cap])
        whole[..., 2] += far
        made.append((whole @ frame).astype(np.float32))
    return made[0], made[1]


def finer(body: np.ndarray, most: float, count: int = 600_000) -> np.ndarray:
    """The same surface in triangles whose edges are at most this long, for painting. Each long edge is halved on both of its sides, so nothing opens."""
    for _ in range(14):
        ends = np.roll(body, -1, axis=1)
        # the length of an edge must not depend on its direction, or its two sides would differ by rounding
        long = ((np.maximum(body, ends) - np.minimum(body, ends)) ** 2).sum(2) > most * most
        if not long.any() or len(body) + int(long.sum()) > count:
            break
        # first all triangles get turned so that their long edges come first
        number = long.sum(1)
        first = np.where(number == 2, (np.argmin(long, axis=1) + 1) % 3, np.argmax(long, axis=1))
        turned = body[np.arange(len(body))[:, None], (first[:, None] + np.arange(3)) % 3]
        a, b, c = turned[:, 0], turned[:, 1], turned[:, 2]
        ab, bc, ca = ((np.minimum(p, q) + np.maximum(p, q)) / 2 for p, q in ((a, b), (b, c), (c, a)))

        def some(which: int, *corners: np.ndarray) -> np.ndarray:
            return np.stack([q[number == which] for q in corners], axis=1)
        body = np.concatenate([body[number == 0], some(1, a, ab, c), some(1, ab, b, c), some(2, a, ab, c), some(2, ab, b, bc), some(2, ab, bc, c),
                               some(3, a, ab, ca), some(3, ab, b, bc), some(3, ca, bc, c), some(3, ab, bc, ca)]).astype(np.float32)
    return body


def upright(body: np.ndarray, overhang: float = 45.0) -> np.ndarray:
    """A turn (3 x 3) after which the body stands on a flat side with little to support: each large flat side of its hull is tried."""
    from scipy.spatial import ConvexHull, QhullError
    points = np.unique(body.reshape(-1, 3), axis=0).astype(np.float64)
    try:
        hull = ConvexHull(points)
    except QhullError:
        return np.eye(3)
    tri = points[hull.simplices]
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1) / 2
    groups: dict[tuple[float, ...], float] = {}
    for normal, a in zip(hull.equations[:, :3].round(3), area):
        groups[tuple(normal)] = groups.get(tuple(normal), 0.0) + float(a)
    b = body.astype(np.float64)
    cross = np.cross(b[:, 1] - b[:, 0], b[:, 2] - b[:, 0])
    size = np.linalg.norm(cross, axis=1)
    normal = np.divide(cross, size[:, None], out=np.zeros_like(cross), where=size[:, None] > 0)
    best = (np.inf, np.array([0.0, 0, -1]))
    for down, base in sorted(groups.items(), key=lambda g: -g[1])[:40]:
        d = np.array(down) / np.linalg.norm(down)
        high = points @ -d
        lean = normal @ d
        low = (b @ -d).min(1) < high.min() + 0.05                               # what lies on the plate needs no support
        hangs = float((size[(lean > np.cos(np.radians(overhang))) & ~low] / 2).sum())
        cost = hangs * 1.0 + 0.15 * float(np.ptp(high)) * np.sqrt(area.sum()) - 0.6 * base
        if cost < best[0] - 1e-6:
            best = (cost, d)
    turn = turn_down(best[1])
    import shapely
    box = np.array(shapely.minimum_rotated_rectangle(shapely.MultiPoint((points @ turn.T)[:, :2])).exterior.coords)[:3]
    side = max((box[1] - box[0], box[2] - box[1]), key=lambda v: float(np.hypot(*v)))
    a = -math.atan2(side[1], side[0])
    a -= math.pi / 2 * round(a / (math.pi / 2))                            # square to the plate, by the smallest turn
    return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]]) @ turn


def turn_down(way: Any) -> np.ndarray:
    """The turn that brings a direction to straight down."""
    d = np.array(way, dtype=np.float64)
    d /= np.linalg.norm(d)
    down = np.array([0.0, 0.0, -1.0])
    axis, c = np.cross(d, down), float(d @ down)
    if c < -1 + 1e-9:
        return np.diag([1.0, -1.0, -1.0])
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


class Store:
    """Models in a folder, each in a file named after its content."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def put(self, body: np.ndarray) -> str:
        body = np.ascontiguousarray(body, dtype="<f4")
        name = hashlib.sha256(body.tobytes()).hexdigest()[:24]
        path = self.folder / f"{name}.mesh"
        if not path.is_file():
            self.folder.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(".part")
            part.write_bytes(body.tobytes())
            part.replace(path)
        return name

    def path(self, name: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{24}", str(name)):
            raise LookupError("no such model")
        path = self.folder / f"{name}.mesh"
        if not path.is_file():
            raise LookupError("this model is not on this computer any more: add its file again")
        return path

    def tidy(self, days: float = 60) -> None:
        """Takes models away that nobody has used for so long."""
        if self.folder.is_dir():
            for path in self.folder.glob("*.mesh"):
                if time.time() - path.stat().st_mtime > days * 86400:
                    path.unlink(missing_ok=True)

    def get(self, name: str) -> np.ndarray:
        os.utime(self.path(name))
        return np.fromfile(self.path(name), dtype="<f4").reshape(-1, 3, 3)
