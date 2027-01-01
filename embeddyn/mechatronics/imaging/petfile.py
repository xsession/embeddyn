"""A PET scan on the disk, and its way to an image.

A folder has ``scan.json``, the blocks ``raw`` (pairs, petring.PAIR; a row of the machine log each), ``modules`` (counts/s of each module, for each block), ``machine-log``, and the scanner's service
tables ``gains`` and ``clocks``. ``truth.json`` has what no scanner knows: how many of the pairs were scattered or came by chance. :func:`make_image` never opens it; it adds ``image.bin`` (Bq/ml, [x, y, z] in
the frame of the CT), ``image.json``, ``image.png`` and ``slices.png``. It is also a command::

    python -m embeddyn.mechatronics.imaging.petfile <folder> --map <CT map .npz> [--align X Y Z] [--time-of-flight] ...
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
from scipy.ndimage import map_coordinates

from . import pictures
from .blocks import BlockReader, BlockWriter
from .ctfile import grey
from .machinelog import MachineLog
from .petbody import CtMap
from .petimage import Bed, Grid, PetImage, Table, reconstruct
from .petring import Ring
from .scanfile import about, write_json

CELL = 4.0


class PetLog(MachineLog):
    """A row for each block of pairs. ``start``: s since the scan began, ``seconds``: with the gate open; ``use``: bit n is module n. ``travel``: how far the body's x 0 is beyond the middle of the ring, ``side``: to its
    right hand, ``lift``: height over its place in the CT; mm."""
    shared = ("scan", "bed", "block", "start", "seconds", "use", "prompts", "delayed")
    pose = ("travel", "side", "lift")


def save_table(folder: Path, table: Table) -> None:
    for name, values in (("gains", table.gain), ("clocks", table.clock)):
        writer = BlockWriter(folder, name)
        writer.append(values)
        writer.close()


def load_table(folder: Path) -> Table:
    return Table(*(BlockReader(folder, name).read(0) for name in ("gains", "clocks")))


def alive(ring: Ring, counted: np.ndarray) -> np.ndarray:
    """Part of the time in which a module can count, from what it did count: c = s exp(-s dead)."""
    true = counted.astype(float)
    for _ in range(30):
        true = counted * np.exp(np.minimum(true * ring.dead, 1.0))
    return np.exp(-true * ring.dead)


def beds(folder: Path, align: Sequence[float], log: MachineLog | None = None) -> tuple[Ring, list[Bed]]:
    """From the reports of the controllers. A module that was left out during a bed is left out of all of it."""
    scan, log = about(folder), (log if log is not None else PetLog.load(folder)).reported()
    ring, raw, modules, out = Ring(**scan["ring"]), BlockReader(folder, "raw"), BlockReader(folder, "modules"), []
    for bed in np.unique(log.bed):
        rows = np.flatnonzero(log.bed == bed)
        seconds = log.seconds[rows]
        use = np.bitwise_and.reduce(log.use[rows].astype(np.int64))
        on = (use >> np.arange(ring.modules) & 1).astype(bool)
        pairs = np.concatenate([raw.read(int(n)) for n in rows])
        pairs = pairs[on[ring.module(pairs["a"])] & on[ring.module(pairs["b"])]]
        counted = np.average(np.stack([modules.read(int(n)) for n in rows]), axis=0, weights=seconds)
        shift = tuple(float(np.average(getattr(log, name)[rows], weights=seconds)) + by for name, by in zip(("travel", "side", "lift"), align))
        out.append(Bed(float(seconds.sum()), float(log.start[rows[0]]), alive(ring, counted) * on, shift, pairs))      # type: ignore[arg-type]
    return ring, out


def make_image(folder: Path, ct: CtMap | None, align: Sequence[float] = (0.0, 0.0, 0.0), wide: float = 176.0, low: float = -152.0, high: float = 128.0, progress: Any = None, cut: Sequence[float] | None = None, log: MachineLog | None = None, cell: float = CELL, **more: Any) -> PetImage:
    """``ct`` None: without any correction for the body. The image has `wide` mm to both sides, and in height from `low` to `high`. ``cut``: the place that the pictures go through. ``log``: the machine log, when it is not in
    the scan's own folder (study.py). The rest is for petimage.reconstruct."""
    folder = Path(folder)
    ring, given = beds(folder, align, log)
    first, last = (f(b.shift[0] for b in given) for f in (min, max))
    ends = math.ceil((-last - ring.half) / cell) * cell, math.floor((ring.half - first) / cell) * cell
    count = [int(round(v / cell)) for v in (ends[1] - ends[0], 2 * wide, high - low)]
    grid = Grid(np.array([ends[0] + cell / 2, -wide + cell / 2, low + cell / 2]), cell, tuple(count))      # type: ignore[arg-type]
    mu = ct.attenuation(grid.places) if ct else np.zeros(grid.shape, np.float32)
    more = {"timing": ring.timing if more.pop("time_of_flight", False) else 0.0, "corrected": ct is not None, "work": folder, "progress": progress, **more}
    image = reconstruct(ring, load_table(folder), given, mu, grid, **more)
    writer = BlockWriter(folder, "image")
    row = writer.append(image.values.astype("<f4"))
    writer.close()
    image.about |= {"unit": "Bq/ml", "axes": ["x", "y", "z"], "corner_mm": grid.corner.tolist(), "cell_mm": cell, "align_mm": list(align), "attenuation": ct.about if ct else "not corrected", "sha256": row["sha256"],
                    "beds": [{"seconds": b.seconds, "shift_mm": [round(v, 3) for v in b.shift], "without_modules": [n + 1 for n in range(ring.modules) if b.alive[n] == 0]} for b in given], "note": pictures.NOTE}
    write_json(folder / "image.json", image.about)
    (folder / "image.png").write_bytes(pictures.png(overlay(image, ct, cut)))
    (folder / "slices.png").write_bytes(pictures.png(overlay(image, None, cut)))
    return image


def load_image(folder: Path) -> PetImage:
    folder = Path(folder)
    info = json.loads((folder / "image.json").read_text(encoding="utf-8"))
    values = BlockReader(folder, "image").read(0)
    return PetImage(values, Grid(np.array(info["corner_mm"]), info["cell_mm"], values.shape), info)


def overlay(image: PetImage, ct: CtMap | None, at: Sequence[float] | None = None, width: int = 960, pixel: float = 1.5) -> np.ndarray:
    """Three cuts through the place `at` (mm; without it: the brightest): the PET as doctors print it, dark is much; with a CT in colour over it."""
    places, values = image.places, np.maximum(image.values, 0)
    edge = 6 if len(values) > 24 else 0                          # the first and the last slices have few counts
    inner = values[edge:len(values) - edge]
    top = float(np.quantile(inner, 0.9995)) or 1.0
    if at is None:
        k = np.unravel_index(int(np.argmax(inner)), inner.shape)
        at = [float(p[i + (edge if n == 0 else 0)]) for n, (p, i) in enumerate(zip(places, k))]
    fine = [np.arange(p[0], p[-1] + 0.1, pixel) for p in places]
    tiles = []
    for name, axis in (("across (seen from the feet)", 0), ("front", 2), ("side", 1)):
        cut = [np.array([at[k]]) if k == axis else fine[k] for k in range(3)]
        glow = map_coordinates(values, np.meshgrid(*[(c - p[0]) / image.grid.cell for c, p in zip(cut, places)], indexing="ij"), order=1).squeeze(axis)
        if ct is None:
            drawn = pictures.colours(glow, top, "grey")
        else:
            warm = np.clip(glow / top, 0, 1)[..., None]
            base = grey(ct.at(cut, ct.hu, -1000.0).squeeze(axis), "soft tissue").astype(float)
            drawn = np.clip(base * (1 - 0.75 * np.sqrt(warm)) + pictures.colours(glow, top) * 0.75 * np.sqrt(warm), 0, 255).astype(np.uint8)
        tiles.append((name, drawn.transpose(1, 0, 2)[::-1, ::-1] if axis == 0 else drawn[::-1, ::-1]))
    a = image.about
    words = f"PET {'in colour over the CT' if ct else 'alone'}: {'white' if ct else 'black'} {top / 1000:.0f} kBq/ml; {a['prompts'] / 1e6:.1f} million pairs, {a['delayed'] / max(a['prompts'], 1):.0%} by chance, scatter {a['scatter_share']:.0%}" \
            f"{', time of flight' if a.get('time_of_flight_ns') else ''}"
    return pictures.sheet(tiles, width, words, (50 / pixel, "50 mm"))


def truth(folder: Path, align: Sequence[float] = (0.0, 0.0, 0.0)) -> dict[str, Any]:
    """For tests and the engineer, never for an image: how far the image is off, mm along x, y, z, for each bed; and the kinds of pairs."""
    rows, out = PetLog.load(folder).rows, []
    for bed in np.unique(rows["bed"]):
        here = rows[rows["bed"] == bed]
        out.append([round(float(np.average(here[f"said_{n}"] - here[f"true_{n}"], weights=here["seconds"])) + a, 3) for n, a in zip(PetLog.pose, align)])
    return {"off": out, **json.loads((Path(folder) / "truth.json").read_text(encoding="utf-8"))}


def start(folder: Path, map_file: Path | None, align: Sequence[float], more: Sequence[str] = ()) -> subprocess.Popen[str]:
    """The same in a process of its own."""
    root = str(Path(__file__).resolve().parents[3])
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONPATH": os.pathsep.join(filter(None, (root, os.environ.get("PYTHONPATH"))))}
    return subprocess.Popen([sys.executable, "-m", __name__, str(folder), *(["--map", str(map_file)] if map_file else []), "--align", *(f"{a:.6f}" for a in align), *more], env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="embeddyn PET image", description="The image of a simulated PET scan.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--map", type=Path, help="CT map (petbody.py); without it the body's own absorption and the scatter are not corrected")
    parser.add_argument("--align", type=float, nargs=3, default=(0.0, 0.0, 0.0), metavar=("X", "Y", "Z"), help="mm, the alignment table")
    parser.add_argument("--iterations", type=int, default=4, help="places without tracer get near to zero only after many")
    parser.add_argument("--smooth", type=float, default=5.0, help="FWHM of the filter at the end, mm")
    parser.add_argument("--cut", type=float, nargs=3, metavar=("X", "Y", "Z"), help="mm, the place that the pictures go through; without it the brightest")
    parser.add_argument("--time-of-flight", action="store_true")
    parser.add_argument("--no-randoms", dest="random", action="store_false", help="do not take off the pairs by chance")
    parser.add_argument("--no-scatter", dest="scatter", action="store_false")
    parser.add_argument("--workers", type=int, default=0)
    given: Mapping[str, Any] = vars(parser.parse_args(argv))
    settings = dict(given)
    folder, map_file = settings.pop("folder"), settings.pop("map")
    print(json.dumps(make_image(folder, CtMap.load(map_file) if map_file else None, **settings).about))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
