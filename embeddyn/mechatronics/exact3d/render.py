"""A small software renderer for a picture of the exact board without a browser: a z-buffer rasteriser in numpy
with the faces' pictures, light from above and a little shine on metal. For previews and tests."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image

from .scene import SUBSTRATE, Scene, board_meshes, face_picture

LIGHT = np.array([0.35, 0.85, 0.4]) / np.linalg.norm([0.35, 0.85, 0.4])


def _gather(scene: Scene, longest: int):
    """Triangles in the viewer frame: positions (n, 3, 3), normals (n, 3, 3), colour (n, 3), metal (n,), and the
    textured faces apart: (positions, uv, texture)."""
    view = scene.view()
    rot = view[:3, :3]
    plain_p, plain_n, plain_c, plain_m = [], [], [], []
    built = board_meshes(scene)

    def add(p, n, t, colour, metal, matrix):
        if not len(t):
            return
        hp = np.concatenate([p, np.ones((len(p), 1))], axis=1) @ matrix.T
        rn = n @ (matrix[:3, :3]).T
        rn = rn / np.maximum(np.linalg.norm(rn, axis=1), 1e-9)[:, None]
        plain_p.append(hp[:, :3][t])
        plain_n.append(rn[t])
        plain_c.append(np.tile(colour, (len(t), 1)))
        plain_m.append(np.full(len(t), metal))
    for key, (p, n, t) in built.walls.items():
        colour = scene.look.finish if key == "plated" else np.array(scene.look.mask) * 0.55 + np.array(SUBSTRATE) * 0.45
        add(p.astype(np.float64), n.astype(np.float64), t.astype(np.int64), colour, key == "plated", view)
    for part in scene.parts:
        model = scene.models[part.model]
        m = view @ part.matrix
        for mesh in model.meshes:
            colour = np.array(part.colour) * 0.75 if (part.colour and mesh.material == "lens") else np.array(mesh.color)
            add(mesh.positions.astype(np.float64), mesh.normals.astype(np.float64), mesh.triangles.astype(np.int64),
                colour, mesh.metal, m)
    faces = []
    for side, (p, n, uv, t) in built.faces.items():
        if not len(t):
            continue
        rgba, _ = face_picture(scene, side, longest)
        hp = np.concatenate([p.astype(np.float64), np.ones((len(p), 1))], axis=1) @ view.T
        faces.append((hp[:, :3][t.astype(np.int64)], uv[t.astype(np.int64)], (n[0] @ rot.T), rgba))
    if plain_p:
        return (np.concatenate(plain_p), np.concatenate(plain_n), np.concatenate(plain_c), np.concatenate(plain_m)), faces
    return (np.zeros((0, 3, 3)), np.zeros((0, 3, 3)), np.zeros((0, 3)), np.zeros(0, bool)), faces


def picture(scene: Scene, width: int = 1600, height: int = 1000, yaw: float = -0.55, pitch: float = 0.62,
            distance: float | None = None, samples: int = 2, longest: int = 2048,
            background=((0.17, 0.2, 0.24), (0.08, 0.09, 0.1))) -> Image.Image:
    """The board seen from a three-quarter angle, as a PIL image."""
    (P, N, C, M), faces = _gather(scene, longest)
    W, H = width * samples, height * samples
    x0, y0, x1, y1 = scene.extent
    span = math.hypot(x1 - x0, y1 - y0)
    tall = float(P[:, :, 1].max()) if len(P) else scene.thickness
    target = np.array([0.0, tall * 0.25, 0.0])
    dist = distance or span * 1.25
    eye = target + dist * np.array([math.cos(pitch) * math.sin(yaw), math.sin(pitch), math.cos(pitch) * math.cos(yaw)])
    fwd = (target - eye) / np.linalg.norm(target - eye)
    right = np.cross(fwd, [0, 1, 0])
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    focal = H / (2 * math.tan(0.4))

    def project(points: np.ndarray) -> np.ndarray:
        d = points - eye
        z = d @ fwd
        return np.stack([W / 2 + (d @ right) * focal / z, H / 2 - (d @ up) * focal / z, z], axis=-1)
    image = np.zeros((H, W, 3), np.float32)
    top, bottom = np.array(background[0]), np.array(background[1])
    image[:] = (top[None, :] + (bottom - top)[None, :] * np.linspace(0, 1, H)[:, None])[:, None, :]
    depth = np.full((H, W), np.inf, np.float32)

    # lit colours per corner
    view_dir = eye[None, None, :] - P
    view_dir /= np.maximum(np.linalg.norm(view_dir, axis=2), 1e-9)[:, :, None]
    flip = np.sign(np.einsum("ijk,ijk->ij", N, view_dir))
    flip[flip == 0] = 1
    Nn = N * flip[:, :, None]
    lam = np.clip(Nn @ LIGHT, 0, 1)
    half = view_dir + LIGHT[None, None, :]
    half /= np.maximum(np.linalg.norm(half, axis=2), 1e-9)[:, :, None]
    spec = np.clip(np.einsum("ijk,ijk->ij", Nn, half), 0, 1) ** np.where(M, 24, 40)[:, None]
    lin = C[:, None, :] ** 2.2
    shade = lin * (0.28 + 0.85 * lam[:, :, None]) + spec[:, :, None] * np.where(M, 0.9, 0.12)[:, None, None]
    shade = np.where(M[:, None, None], lin * (0.45 + 0.5 * lam[:, :, None]) + spec[:, :, None] * 0.9, shade)
    corner_colour = np.clip(shade, 0, 4) ** (1 / 2.2)
    S = project(P.reshape(-1, 3)).reshape(-1, 3, 3)
    _raster(S, corner_colour, None, None, image, depth)
    for fp, fuv, fn, rgba in faces:
        fs = project(fp.reshape(-1, 3)).reshape(-1, 3, 3)
        n = fn / np.linalg.norm(fn)
        towards = eye - fp.mean(axis=(0, 1))
        if n @ towards < 0:
            n = -n
        light = 0.3 + 0.8 * max(0.0, float(n @ LIGHT))
        tex = (rgba[:, :, :3].astype(np.float32) / 255) ** 2.2 * light
        tex = np.clip(tex, 0, 1) ** (1 / 2.2)
        _raster(fs, None, fuv, (tex, rgba[:, :, 3]), image, depth, bias=-0.004 * dist / 100)
    out = Image.fromarray((np.clip(image, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB")
    if samples > 1:
        out = out.resize((width, height), Image.Resampling.LANCZOS)
    return out


def _raster(S: np.ndarray, colours, uvs, texture, image: np.ndarray, depth: np.ndarray, bias: float = 0.0) -> None:
    H, W = depth.shape
    good = np.all(S[:, :, 2] > 1e-3, axis=1)
    lo = np.floor(S[:, :, :2].min(axis=1)).astype(np.int64)
    hi = np.ceil(S[:, :, :2].max(axis=1)).astype(np.int64)
    good &= (hi[:, 0] >= 0) & (hi[:, 1] >= 0) & (lo[:, 0] < W) & (lo[:, 1] < H)
    area = (S[:, 1, 0] - S[:, 0, 0]) * (S[:, 2, 1] - S[:, 0, 1]) - (S[:, 2, 0] - S[:, 0, 0]) * (S[:, 1, 1] - S[:, 0, 1])
    good &= np.abs(area) > 1e-9
    for k in np.flatnonzero(good):
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = S[k]
        c0, r0 = max(0, lo[k, 0]), max(0, lo[k, 1])
        c1, r1 = min(W, hi[k, 0] + 1), min(H, hi[k, 1] + 1)
        if c1 <= c0 or r1 <= r0:
            continue
        xs = np.arange(c0, c1) + 0.5
        ys = np.arange(r0, r1)[:, None] + 0.5
        a = area[k]
        w0 = ((bx - xs) * (cy - ys) - (cx - xs) * (by - ys)) / a
        w1 = ((cx - xs) * (ay - ys) - (ax - xs) * (cy - ys)) / a
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not inside.any():
            continue
        iz = w0 / az + w1 / bz + w2 / cz                    # perspective: 1/z is linear on the screen
        z = 1.0 / np.where(inside, iz, 1.0) + bias
        block = depth[r0:r1, c0:c1]
        win = inside & (z < block)
        if not win.any():
            continue
        if texture is None:
            col = (w0[..., None] / az * colours[k, 0] + w1[..., None] / bz * colours[k, 1]
                   + w2[..., None] / cz * colours[k, 2]) / iz[..., None]
        else:
            tex, alpha = texture
            u = (w0 / az * uvs[k, 0, 0] + w1 / bz * uvs[k, 1, 0] + w2 / cz * uvs[k, 2, 0]) / iz
            v = (w0 / az * uvs[k, 0, 1] + w1 / bz * uvs[k, 1, 1] + w2 / cz * uvs[k, 2, 1]) / iz
            tx = np.clip((u * tex.shape[1]).astype(np.int64), 0, tex.shape[1] - 1)
            ty = np.clip((v * tex.shape[0]).astype(np.int64), 0, tex.shape[0] - 1)
            col = tex[ty, tx]
            win &= alpha[ty, tx] > 0
        block[win] = z[win]
        image[r0:r1, c0:c1][win] = col[win]


def save(scene: Scene, path: Path, **options) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    picture(scene, **options).save(path)
    return path
