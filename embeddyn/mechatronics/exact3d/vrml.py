"""A VRML 2.0 (VRML97) reader for part models such as KiCad's: Transform, Group, Shape, Appearance, Material,
IndexedFaceSet (with ``creaseAngle`` smoothing), Box and Cylinder, DEF and USE. The result is a triangle mesh per
material, in millimetres (KiCad's files count in tenths of an inch: ``unit=2.54``).

A mesh: float32 positions (n, 3), float32 normals (n, 3), uint32 triangles (m, 3), with the material's colour,
transparency and how metal it looks.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np

_TOKEN = re.compile(r'\s+|#[^\n]*|"((?:[^"\\]|\\.)*)"|([{}\[\]])|([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)|'
                    r'(0x[0-9a-fA-F]+)|([^\s{}\[\]"#,]+)|(,)')
GROUPS = {"Transform", "Group", "Anchor", "Collision", "Billboard", "LOD", "Switch"}
METAL = re.compile(r"PIN|MET|GOLD|SILVER|COPPER|BRONZE|ALUMIN|STEEL|TIN|CHROME", re.I)
LENS = re.compile(r"LED|GLASS|LENS|CLEAR|TRANSP", re.I)


class VrmlError(ValueError):
    pass


@dataclass
class Node:
    type: str
    fields: dict = field(default_factory=dict)
    name: str = ""                       # DEF name


@dataclass
class Mesh:
    """One material's triangles."""
    material: str
    color: tuple[float, float, float]
    alpha: float
    metal: bool
    shine: float
    positions: np.ndarray
    normals: np.ndarray
    triangles: np.ndarray

    @property
    def lens(self) -> bool:
        return self.alpha < 0.95 or bool(LENS.search(self.material))


@dataclass
class Model:
    meshes: list[Mesh]

    @property
    def box(self) -> tuple[np.ndarray, np.ndarray]:
        pts = [m.positions for m in self.meshes if len(m.positions)]
        if not pts:
            return np.zeros(3), np.zeros(3)
        allp = np.concatenate(pts)
        return allp.min(axis=0), allp.max(axis=0)

    @property
    def triangle_count(self) -> int:
        return sum(len(m.triangles) for m in self.meshes)


# --- parsing --------------------------------------------------------------------------------------------------------

def _tokens(text: str) -> list:
    out = []
    pos, n = 0, len(text)
    while pos < n:
        m = _TOKEN.match(text, pos)
        if m is None:
            pos += 1
            continue
        pos = m.end()
        if m.group(1) is not None:
            out.append(("s", m.group(1)))
        elif m.group(2):
            out.append(m.group(2))
        elif m.group(3):
            out.append(float(m.group(3)))
        elif m.group(4):
            out.append(float(int(m.group(4), 16)))
        elif m.group(5):
            out.append(m.group(5))
    return out


def _numbers_fast(text: str) -> list:
    """Tokens, with long runs of numbers (point and index lists) read by numpy instead of one at a time."""
    out = []
    for piece in re.split(r"(\[[^\[\]{}]*\])", text):
        if piece.startswith("[") and piece.endswith("]") and len(piece) > 200 and not re.search(r'[A-Za-z_"#]', piece.replace("e", "").replace("E", "")):
            values = np.array(piece[1:-1].replace(",", " ").split(), dtype=np.float64)
            out += ["[", ("a", values), "]"]
        else:
            out += _tokens(piece)
    return out


class _Parser:
    def __init__(self, text: str) -> None:
        if not text.lstrip().startswith("#VRML V2.0"):
            raise VrmlError("not a VRML 2.0 file")
        text = re.sub(r'("(?:[^"\\]|\\.)*")|#[^\n]*', lambda m: m.group(1) or "", text)
        self.t = _numbers_fast(text)
        self.k = 0
        self.defs: dict[str, Node] = {}

    def peek(self, ahead: int = 0):
        k = self.k + ahead
        return self.t[k] if k < len(self.t) else None

    def take(self):
        v = self.peek()
        self.k += 1
        return v

    def nodes(self) -> list[Node]:
        out = []
        while self.peek() is not None:
            node = self.node()
            if node is not None:
                out.append(node)
        return out

    def node(self) -> Node | None:
        word = self.take()
        if word == "DEF":
            name = self.take()
            node = self.node()
            if node is not None:
                node.name = str(name)
                self.defs[str(name)] = node
            return node
        if word == "USE":
            name = str(self.take())
            return self.defs.get(name)
        if word in ("PROTO", "EXTERNPROTO"):
            self._skip_proto()
            return None
        if word == "ROUTE":
            self.k += 3
            return None
        if not isinstance(word, str) or self.peek() != "{":
            return None
        self.take()
        node = Node(word)
        while self.peek() not in ("}", None):
            name = self.take()
            if not isinstance(name, str):
                continue
            if name in ("eventIn", "eventOut", "field", "exposedField"):
                continue
            node.fields[name] = self.value()
        self.take()
        return node

    def _skip_proto(self) -> None:
        depth = 0
        while self.peek() is not None:
            v = self.take()
            if v in ("[", "{"):
                depth += 1
            elif v in ("]", "}"):
                depth -= 1
                if depth == 0 and v == "}":
                    return

    def value(self):
        v = self.peek()
        if v == "[":
            self.take()
            items = []
            while self.peek() not in ("]", None):
                p = self.peek()
                if isinstance(p, tuple) and p[0] == "a":
                    items.append(self.take()[1])
                elif isinstance(p, float):
                    items.append(self.take())
                elif isinstance(p, tuple):
                    items.append(self.take()[1])
                elif p in ("DEF", "USE") or (isinstance(p, str) and self.peek(1) == "{"):
                    node = self.node()
                    if node is not None:
                        items.append(node)
                else:
                    self.take()
            self.take()
            if items and all(isinstance(i, (float, np.ndarray)) for i in items):
                return np.concatenate([np.atleast_1d(np.asarray(i, dtype=np.float64)) for i in items])
            return items
        if isinstance(v, float):
            out = []
            while isinstance(self.peek(), float):
                out.append(self.take())
            return np.array(out)
        if isinstance(v, tuple):
            self.take()
            return v[1]
        if v in ("TRUE", "FALSE"):
            self.take()
            return v == "TRUE"
        if v == "NULL":
            self.take()
            return None
        if v in ("DEF", "USE") or (isinstance(v, str) and self.peek(1) == "{"):
            return self.node()
        self.take()
        return v


# --- the scene graph to meshes ------------------------------------------------------------------------------------

def _axis_angle(r) -> np.ndarray:
    x, y, z, a = (list(r) + [0, 0, 1, 0])[:4] if len(r) >= 4 else (0, 0, 1, 0)
    n = math.sqrt(x * x + y * y + z * z) or 1.0
    x, y, z = x / n, y / n, z / n
    c, s, t = math.cos(a), math.sin(a), 1 - math.cos(a)
    m = np.eye(4)
    m[:3, :3] = [[t * x * x + c, t * x * y - s * z, t * x * z + s * y],
                 [t * x * y + s * z, t * y * y + c, t * y * z - s * x],
                 [t * x * z - s * y, t * y * z + s * x, t * z * z + c]]
    return m


def _move(v) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = (list(v) + [0, 0, 0])[:3]
    return m


def _transform(node: Node) -> np.ndarray:
    f = node.fields
    t = _move(f.get("translation", (0, 0, 0)))
    c = _move(f.get("center", (0, 0, 0)))
    ci = _move([-v for v in (list(f.get("center", (0, 0, 0))) + [0, 0, 0])[:3]])
    r = _axis_angle(f.get("rotation", (0, 0, 1, 0)))
    so = _axis_angle(f.get("scaleOrientation", (0, 0, 1, 0)))
    s = np.diag(list((list(f.get("scale", (1, 1, 1))) + [1, 1, 1])[:3]) + [1.0])
    return t @ c @ r @ so @ s @ np.linalg.inv(so) @ ci


@dataclass
class _Part:
    material: str
    color: tuple
    alpha: float
    metal: bool
    shine: float
    points: np.ndarray
    faces: np.ndarray
    crease: float


def _material(shape: Node) -> tuple[str, tuple, float, bool, float]:
    app = shape.fields.get("appearance")
    mat = app.fields.get("material") if isinstance(app, Node) else None
    if not isinstance(mat, Node):
        return "default", (0.8, 0.8, 0.8), 1.0, False, 0.2
    f = mat.fields
    color = tuple(float(v) for v in (list(f.get("diffuseColor", (0.8, 0.8, 0.8))) + [0.8, 0.8, 0.8])[:3])
    alpha = 1.0 - float(np.atleast_1d(f.get("transparency", 0.0))[0])
    spec = (list(f.get("specularColor", (0, 0, 0))) + [0, 0, 0])[:3]
    shine = float(np.atleast_1d(f.get("shininess", 0.2))[0])
    name = mat.name or "material"
    grey = max(color) - min(color) < 0.12
    metal = bool(METAL.search(name)) or bool(sum(spec) / 3 > 0.45 and shine > 0.4 and grey)
    return name, color, max(0.0, min(1.0, alpha)), metal, shine


def _faces(index: np.ndarray, count: int) -> np.ndarray:
    """Polygons of a coordIndex (separated by -1) as triangle fans."""
    index = np.asarray(index, dtype=np.int64)
    if not len(index):
        return np.zeros((0, 3), np.int64)
    if index[-1] != -1:
        index = np.append(index, -1)
    ends = np.flatnonzero(index == -1)
    starts = np.concatenate([[0], ends[:-1] + 1])
    sizes = ends - starts
    if np.all(sizes == 3):
        tri = np.stack([index[starts], index[starts + 1], index[starts + 2]], axis=1)
    else:
        rows = []
        for s, n in zip(starts, sizes):
            for k in range(1, n - 1):
                rows.append((index[s], index[s + k], index[s + k + 1]))
        tri = np.array(rows, dtype=np.int64).reshape(-1, 3)
    good = np.all((tri >= 0) & (tri < count), axis=1)
    return tri[good]


def _box_geometry(size) -> tuple[np.ndarray, np.ndarray]:
    sx, sy, sz = (list(size) + [2, 2, 2])[:3]
    p = np.array([[x * sx / 2, y * sy / 2, z * sz / 2] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
    f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                  [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    return p, f


def _cylinder_geometry(radius: float, height: float, n: int = 24) -> tuple[np.ndarray, np.ndarray]:
    a = np.linspace(0, 2 * math.pi, n, endpoint=False)
    ring = np.stack([np.cos(a) * radius, np.zeros(n), np.sin(a) * radius], axis=1)
    bottom, top = ring + [0, -height / 2, 0], ring + [0, height / 2, 0]
    p = np.concatenate([bottom, top, [[0, -height / 2, 0], [0, height / 2, 0]]])
    f = []
    for k in range(n):
        j = (k + 1) % n
        f += [(k, n + k, n + j), (k, n + j, j), (2 * n, k, j), (2 * n + 1, n + j, n + k)]
    return p, np.array(f)


def _walk(node: Node | None, matrix: np.ndarray, out: list[_Part], depth: int = 0) -> None:
    if node is None or depth > 64:
        return
    if node.type in GROUPS:
        m = matrix @ _transform(node) if node.type == "Transform" else matrix
        children = node.fields.get("children") or node.fields.get("choice") or node.fields.get("level") or []
        if node.type == "Switch":
            which = int(np.atleast_1d(node.fields.get("whichChoice", -1))[0])
            children = [children[which]] if 0 <= which < len(children) else []
        elif node.type == "LOD":
            children = children[:1]
        for child in children if isinstance(children, list) else [children]:
            if isinstance(child, Node):
                _walk(child, m, out, depth + 1)
        return
    if node.type != "Shape":
        return
    geometry = node.fields.get("geometry")
    if not isinstance(geometry, Node):
        return
    crease = 0.0
    if geometry.type == "IndexedFaceSet":
        coord = geometry.fields.get("coord")
        if not isinstance(coord, Node):
            return
        points = np.asarray(coord.fields.get("point", []), dtype=np.float64).reshape(-1, 3)
        faces = _faces(geometry.fields.get("coordIndex", []), len(points))
        if geometry.fields.get("ccw") is False:
            faces = faces[:, ::-1]
        crease = float(np.atleast_1d(geometry.fields.get("creaseAngle", 0.0))[0])
    elif geometry.type == "Box":
        points, faces = _box_geometry(geometry.fields.get("size", (2, 2, 2)))
        crease = 0.0
    elif geometry.type == "Cylinder":
        points, faces = _cylinder_geometry(float(np.atleast_1d(geometry.fields.get("radius", 1.0))[0]),
                                           float(np.atleast_1d(geometry.fields.get("height", 2.0))[0]))
        crease = 0.8
    else:
        return
    if not len(points) or not len(faces):
        return
    homo = np.concatenate([points, np.ones((len(points), 1))], axis=1) @ matrix.T
    if np.linalg.det(matrix[:3, :3]) < 0:
        faces = faces[:, ::-1]
    name, color, alpha, metal, shine = _material(node)
    out.append(_Part(name, color, alpha, metal, shine, homo[:, :3], faces, crease))


def smooth(points: np.ndarray, faces: np.ndarray, crease: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vertices with normals: faces meeting at less than ``crease`` radians share a smooth normal, sharper edges
    stay sharp. Returns positions, normals, triangles."""
    a, b, c = points[faces[:, 0]], points[faces[:, 1]], points[faces[:, 2]]
    raw = np.cross(b - a, c - a)
    length = np.linalg.norm(raw, axis=1)
    keep = length > 1e-12
    faces, raw, length = faces[keep], raw[keep], length[keep]
    unit = raw / length[:, None]
    corners = faces.reshape(-1)                                   # corner k belongs to face k // 3
    face_of = np.repeat(np.arange(len(faces)), 3)
    if crease <= 1e-3 or not len(faces):
        normals = np.repeat(unit, 3, axis=0)
    else:
        limit = math.cos(min(crease, math.pi))
        order = np.argsort(corners, kind="stable")
        sorted_v = corners[order]
        bounds = np.flatnonzero(np.diff(sorted_v)) + 1
        starts = np.concatenate([[0], bounds])
        sizes = np.diff(np.concatenate([starts, [len(sorted_v)]]))
        group_start = np.repeat(starts, sizes)                     # per sorted corner
        group_size = np.repeat(sizes, sizes)
        total = int(np.sum(group_size))
        left = np.repeat(np.arange(len(sorted_v)), group_size)
        offset = np.arange(total) - np.repeat(np.cumsum(group_size) - group_size, group_size)
        right = group_start[left] + offset
        fa, fb = face_of[order[left]], face_of[order[right]]
        weight = (np.einsum("ij,ij->i", unit[fa], unit[fb]) >= limit).astype(np.float64)
        acc = np.zeros((len(sorted_v), 3))
        np.add.at(acc, left, raw[fb] * weight[:, None])
        n = np.linalg.norm(acc, axis=1)
        acc = acc / np.where(n > 1e-12, n, 1.0)[:, None]
        normals = np.zeros((len(corners), 3))
        normals[order] = acc
    positions = points[corners]
    q = np.round(normals * 1000).astype(np.int32)                 # corners with the same point and normal: one vertex
    key = np.concatenate([corners[:, None].astype(np.int64), q.astype(np.int64)], axis=1)
    unique, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    del unique
    return (positions[first].astype(np.float32), normals[first].astype(np.float32),
            inverse.reshape(-1, 3).astype(np.uint32))


def read(text: str, unit: float = 2.54) -> Model:
    """A VRML 2.0 text as meshes, one per material, scaled by ``unit`` (millimetres per file unit)."""
    parser = _Parser(text)
    roots = parser.nodes()
    parts: list[_Part] = []
    scale = np.diag([unit, unit, unit, 1.0])
    for node in roots:
        _walk(node, scale, parts)
    merged: dict[tuple, list[_Part]] = {}
    for part in parts:
        key = (part.material, tuple(round(c, 3) for c in part.color), round(part.alpha, 3))
        merged.setdefault(key, []).append(part)
    meshes = []
    for (name, color, alpha), group in merged.items():
        ps, ns, ts, base = [], [], [], 0
        for part in group:
            p, n, t = smooth(part.points, part.faces, part.crease)
            ps.append(p)
            ns.append(n)
            ts.append(t + base)
            base += len(p)
        if not base:
            continue
        meshes.append(Mesh(name, color, alpha, group[0].metal, group[0].shine, np.concatenate(ps), np.concatenate(ns),
                           np.concatenate(ts).astype(np.uint32)))
    return Model(meshes)
