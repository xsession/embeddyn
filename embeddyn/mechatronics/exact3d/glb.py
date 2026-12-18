"""The exact board as binary glTF 2.0 (.glb), in metres, y up: the board (its edge and hole walls, both faces with
their pictures) and one node per part that uses its model's mesh, so a board with a hundred 0603 resistors stores
one resistor. Blender, SolidCraft and most CAD viewers read it."""
from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import numpy as np

from .scene import SUBSTRATE, TEXTURE_MAX, Scene, board_meshes, face_picture, png


class _Writer:
    def __init__(self) -> None:
        self.data = bytearray()
        self.views: list[dict] = []
        self.accessors: list[dict] = []
        self.materials: list[dict] = []
        self.material_index: dict[tuple, int] = {}
        self.images: list[dict] = []
        self.textures: list[dict] = []

    def _align(self) -> None:
        while len(self.data) % 4:
            self.data.append(0)

    def view(self, raw: bytes, target: int | None = None) -> int:
        self._align()
        view = {"buffer": 0, "byteOffset": len(self.data), "byteLength": len(raw)}
        if target:
            view["target"] = target
        self.views.append(view)
        self.data.extend(raw)
        return len(self.views) - 1

    def accessor(self, array: np.ndarray, kind: str, bounds: bool = False) -> int:
        if kind == "SCALAR":
            raw = np.ascontiguousarray(array, dtype="<u4").reshape(-1)
            view = self.view(raw.tobytes(), 34963)
            acc = {"bufferView": view, "componentType": 5125, "count": int(raw.size), "type": "SCALAR"}
        else:
            raw = np.ascontiguousarray(array, dtype="<f4")
            view = self.view(raw.tobytes(), 34962)
            acc = {"bufferView": view, "componentType": 5126, "count": int(raw.shape[0]), "type": kind}
            if bounds and raw.size:
                acc.update(min=[float(v) for v in raw.min(axis=0)], max=[float(v) for v in raw.max(axis=0)])
        self.accessors.append(acc)
        return len(self.accessors) - 1

    def material(self, colour, alpha: float = 1.0, metal: bool = False, texture: int | None = None, name: str = "") -> int:
        key = (tuple(round(float(c), 3) for c in colour[:3]), round(alpha, 3), metal, texture)
        if key in self.material_index:
            return self.material_index[key]
        look: dict[str, Any] = {"metallicFactor": 1.0 if metal else 0.0, "roughnessFactor": 0.35 if metal else 0.6}
        if texture is not None:
            look["baseColorTexture"] = {"index": texture}
        else:
            look["baseColorFactor"] = [round(float(c) ** 2.2, 4) for c in colour[:3]] + [round(alpha, 3)]
        mat: dict[str, Any] = {"name": name or f"m{len(self.materials)}", "pbrMetallicRoughness": look, "doubleSided": True}
        if alpha < 0.99:
            mat["alphaMode"] = "BLEND"
        self.materials.append(mat)
        self.material_index[key] = len(self.materials) - 1
        return self.material_index[key]

    def texture(self, data: bytes) -> int:
        view = self.view(data)
        self.images.append({"bufferView": view, "mimeType": "image/png"})
        self.textures.append({"source": len(self.images) - 1})
        return len(self.textures) - 1

    def primitive(self, positions, normals, triangles, material: int, uv=None) -> dict:
        attributes = {"POSITION": self.accessor(positions, "VEC3", True), "NORMAL": self.accessor(_unit(normals), "VEC3")}
        if uv is not None:
            attributes["TEXCOORD_0"] = self.accessor(uv, "VEC2")
        return {"attributes": attributes, "indices": self.accessor(triangles, "SCALAR"), "material": material}


def _unit(normals) -> np.ndarray:
    n = np.asarray(normals, dtype=np.float64)
    length = np.linalg.norm(n, axis=1)
    return n / np.where(length > 1e-9, length, 1.0)[:, None]


def write(scene: Scene, path: Path | None = None, longest: int = TEXTURE_MAX) -> bytes:
    """The scene as .glb bytes (also written to ``path`` when given)."""
    w = _Writer()
    built = board_meshes(scene)
    board_prims = []
    for key, (p, n, t) in built.walls.items():
        if len(p):
            colour = scene.look.finish if key == "plated" else tuple(np.array(scene.look.mask) * 0.55 + np.array(SUBSTRATE) * 0.45)
            board_prims.append(w.primitive(p, n, t, w.material(colour, metal=key == "plated", name=f"board {key}")))
    for side, (p, n, uv, t) in built.faces.items():
        if not len(t):
            continue
        rgba, _ = face_picture(scene, side, longest)
        texture = w.texture(png(rgba))
        board_prims.append(w.primitive(p, n, t, w.material((1, 1, 1), texture=texture, name=f"board {side}"), uv))
    meshes = [{"name": scene.name or "board", "primitives": board_prims}]
    model_mesh = {}
    for k, model in enumerate(scene.models):
        prims = [w.primitive(m.positions, m.normals, m.triangles, w.material(m.color, m.alpha, m.metal, name=m.material))
                 for m in model.meshes if len(m.triangles)]
        if prims:
            model_mesh[k] = len(meshes)
            meshes.append({"name": scene.model_names[k].split("|")[0], "primitives": prims})
    nodes: list[dict[str, Any]] = [{"name": scene.name or "board", "children": [], "matrix": _flat(_root(scene))},
                                   {"name": "bare board", "mesh": 0}]
    nodes[0]["children"].append(1)
    for part in scene.parts:
        if part.model not in model_mesh:
            continue
        nodes.append({"name": part.ref, "mesh": model_mesh[part.model], "matrix": _flat(part.matrix),
                      "extras": {"value": part.value, "model": part.name, "side": part.side}})
        nodes[0]["children"].append(len(nodes) - 1)
    head: dict[str, Any] = {"asset": {"version": "2.0", "generator": "embeddyn exact3d"}, "scene": 0,
                            "scenes": [{"nodes": [0]}], "nodes": nodes, "meshes": meshes, "materials": w.materials,
                            "accessors": w.accessors}
    if w.images:
        head.update(images=w.images, textures=w.textures, samplers=[{"magFilter": 9729, "minFilter": 9987}])
        for t in w.textures:
            t["sampler"] = 0
    w._align()
    head.update(bufferViews=w.views, buffers=[{"byteLength": len(w.data)}])
    text = json.dumps(head, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    out = (struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(w.data)) + struct.pack("<I4s", len(text), b"JSON") + text
           + struct.pack("<I4s", len(w.data), b"BIN\0") + bytes(w.data))
    if path is not None:
        Path(path).write_bytes(out)
    return out


def _root(scene: Scene) -> np.ndarray:
    return np.diag([0.001, 0.001, 0.001, 1.0]) @ scene.view()


def _flat(m: np.ndarray) -> list[float]:
    return [round(float(v), 7) for v in np.asarray(m).T.reshape(-1)]


def read_header(data: bytes) -> dict[str, Any]:
    """The JSON of a .glb, after checking its header and chunks (for tests and tools)."""
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2 or length != len(data):
        raise ValueError("not a glTF 2.0 binary")
    size, kind = struct.unpack_from("<I4s", data, 12)
    if kind != b"JSON":
        raise ValueError("first chunk is not JSON")
    head = json.loads(data[20:20 + size])
    at = 20 + size
    bsize, bkind = struct.unpack_from("<I4s", data, at)
    if bkind != b"BIN\0" or at + 8 + bsize != len(data):
        raise ValueError("bad BIN chunk")
    if head["buffers"][0]["byteLength"] != bsize:
        raise ValueError("buffer length differs from the BIN chunk")
    for view in head["bufferViews"]:
        if view["byteOffset"] + view["byteLength"] > bsize:
            raise ValueError("a buffer view reaches past the buffer")
    return head
