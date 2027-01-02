"""A CT scan on the disk, and its way to an image; like scanfile.py for the gamma camera.

A folder has ``scan.json``, the blocks ``raw`` (16-bit words of :func:`ctdetector.pack`, [view, row, channel]), ``machine-log`` (a row for
each view) and ``service`` (dark and air scan). :func:`make_image` adds ``image.bin`` (HU as 16-bit integers, [x, y, z]), ``image.png``,
``slices.png`` and ``image.json``. It is also a command::

    python -m embeddyn.mechatronics.imaging.ctfile <folder> [--kernel sharp] [--size 200] [--thick 1.5] ...
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

from . import pictures, workers as processes
from .blocks import BlockReader, BlockWriter
from .ctcore import BROKE, ON, PARTLY
from .ctdetector import Ct, unpack
from .ctimage import KERNELS, CtImage, Table, bridge, lengths, reconstruct, thicker, water_curve
from .machinelog import MachineLog
from .scanfile import about, write_json

WINDOWS = {"soft tissue": (40.0, 400.0), "lung": (-500.0, 1500.0), "bone": (500.0, 2000.0)}      # HU: middle, width


class ViewLog(MachineLog):
    """``view``: place in the turn, ``number``: in the scan, ``time``: s when it began, ``marks``: see ctcore.py; lengths in mm, angles in
    degrees. ``travel``: which place of the body (its x) is in the plane of the focus."""
    shared = ("scan", "number", "view", "time", "marks", "reference")
    pose = ("angle", "travel", "kv", "mas", "side", "lift")


def ct_of(scan: dict[str, Any]) -> Ct:
    given = dict(scan["ct"])
    return Ct(**{**given, "glow": tuple(tuple(g) for g in given["glow"])})


def save_table(folder: Path, table: Table) -> None:
    writer = BlockWriter(folder, "service")
    writer.append(np.stack([table.dark, table.air]).astype("<f4"), kv=table.kv)
    writer.close()


def load_table(folder: Path, ct: Ct) -> Table:
    reader = BlockReader(folder, "service")
    dark, air = reader.read(0)
    return Table(reader.rows[0]["kv"], dark, air, water_curve(ct, reader.rows[0]["kv"]))



def make_image(folder: Path, kernel: str = "standard", size: float = 360.0, pixels: int = 320, thick: float = 2.0, middle_y: float = 0.0, middle_z: float = 0.0, bridged: bool = True, bad: str = "",
               workers: int = 0, x_from: float | None = None, x_to: float | None = None, progress: Any = None, log: MachineLog | None = None, keep_it: bool = True) -> CtImage:
    """``log``: the machine log, when it is not in the scan's own folder (study.py); ``keep_it``: write the image into the folder."""
    folder = Path(folder)
    scan, log = about(folder), (log if log is not None else ViewLog.load(folder)).reported()
    ct, table = ct_of(scan), load_table(folder, ct_of(scan))
    table.bad = tuple(int(c) for c in bad.split(",") if c.strip())
    marks = log.marks.astype(int)
    whole = np.flatnonzero((marks & ON > 0) & (marks & PARTLY == 0) & (log.number > 0))              # in the first view the voltage comes up
    if len(whole) < ct.views // 2 + 170:
        raise ValueError(f"{len(whole)} whole views are too few for an image; it needs {ct.views // 2 + 170}")
    keep = slice(int(whole[0]), int(whole[-1]) + 1)
    raw = np.concatenate(list(BlockReader(folder, "raw")))[keep]
    p = lengths(unpack(raw), log.reference[keep], table)
    lost = marks[keep] & BROKE > 0
    if bridged:
        p = bridge(p, lost)
    travel = log.travel[keep]
    way, tall = float(travel[-1] - travel[0]), ct.rows * ct.row
    moves = abs(way) > 1.0
    ends = sorted((float(travel[0]), float(travel[-1])))
    if moves:                                                    # each slice needs half a turn of views, to both sides
        low, high = ends[0] + tall / 2, ends[1] - tall / 2
        if high <= low:
            low = high = (ends[0] + ends[1]) / 2
    else:
        low, high = (float(np.mean(ends)) + side * max(tall / 2 - 0.7, 0.0) for side in (-1, 1))
    low, high = max(low, x_from) if x_from is not None else low, min(high, x_to) if x_to is not None else high
    fine = max(1, round(thick / 1.0)) if thick > 1.5 else 1     # thin slices, then the mean of them
    slices = np.arange(low, max(high, low) + 1e-6, thick / fine)
    image = reconstruct(p, float(log.angle[keep][0]), travel, ct, slices, size, pixels, (middle_y, middle_z), kernel, workers=workers or processes.spare(), only_body=not bad and size > 150, progress=progress)
    image = thicker(image, fine) if len(slices) >= fine else image
    if not keep_it:
        image.about = {"kernel": kernel, "slice_mm": thick}
        return image
    writer = BlockWriter(folder, "image")
    row = writer.append(np.clip(np.rint(image.values), -1024, 3071).astype("<i2"))
    writer.close()
    facts = {"kernel": kernel, "views": int(len(p)), "views_bridged": int(lost.sum()) if bridged else 0, "views_without_x-rays": int(lost.sum()), "pixel_mm": image.pixel, "slice_mm": thick, "x_mm": [float(v) for v in image.x],
             "y_mm": [float(image.y[0]), float(image.y[-1])], "z_mm": [float(image.z[0]), float(image.z[-1])], "unit": "HU", "axes": ["x", "y", "z"], "sha256": row["sha256"], "note": pictures.NOTE,
             "kv": table.kv, "mas": round(float(log.mas[keep].sum()), 1), "mas_effective": round(float(log.mas[keep].mean()) * (tall * (len(p) - 1) / abs(way) if moves else ct.views), 1),
             "bad_channels": list(table.bad)}
    image.about = facts
    write_json(folder / "image.json", facts)
    (folder / "image.png").write_bytes(pictures.png(overview(image)))
    (folder / "slices.png").write_bytes(pictures.png(montage(image)))
    return image


def load_image(folder: Path) -> CtImage:
    folder = Path(folder)
    info = json.loads((folder / "image.json").read_text(encoding="utf-8"))
    values = BlockReader(folder, "image").read(0).astype(np.float32)
    y, z = (np.linspace(*info[f"{a}_mm"], values.shape[n + 1]) for n, a in enumerate("yz"))
    return CtImage(values, np.array(info["x_mm"]), y, z, info)


def grey(values: np.ndarray, window: str) -> np.ndarray:
    middle, width = WINDOWS[window]
    v = np.clip((values - middle) / width + 0.5, 0, 1)
    return np.repeat(np.round(255 * v).astype(np.uint8)[..., None], 3, -1)


def _across(values: np.ndarray) -> np.ndarray:
    """[y, z] as a doctor sees it: from the feet, the front up, the patient's left at the right."""
    return values.T[::-1, ::-1]


def overview(image: CtImage, width: int = 960) -> np.ndarray:
    """The middle slice in two windows, and below it the cuts along the body when the scan is long enough."""
    n = len(image.x) // 2
    words = f"{image.about.get('kv', 0):.0f} kV, {image.about.get('mas', 0):.0f} mAs, slice {image.about.get('slice_mm', 0):g} mm, filter {image.about.get('kernel')}, {image.about.get('views')} views"
    top = pictures.sheet([(f"x {image.x[n]:.0f} mm, {w}", grey(_across(image.values[n]), w)) for w in ("soft tissue", "lung")], width, words, (50 / image.pixel, "50 mm"))
    long = float(image.x[-1] - image.x[0]) if len(image.x) > 1 else 0.0
    if long < 20:
        return top
    step = (image.x[1] - image.x[0]) / image.pixel
    count = max(1, round(len(image.x) * step))
    rows = np.clip(np.rint(np.linspace(0, len(image.x) - 1, count)).astype(int), 0, len(image.x) - 1)
    cut = lambda plane: grey(plane[rows][::-1, ::-1], "soft tissue")       # noqa: E731
    k = len(image.z) // 2
    below = pictures.sheet([("from the front", cut(image.values[:, :, k])), ("from the side", cut(image.values[:, len(image.y) // 2, :]))], width, "", None)
    return np.concatenate([top[:-34], below[:-34], top[-34:]])


def montage(image: CtImage, count: int = 8) -> np.ndarray:
    at = np.unique(np.linspace(0, len(image.x) - 1, min(count, len(image.x))).round().astype(int))
    tiles = [(f"x {image.x[i]:.0f} mm", grey(_across(image.values[i]), "soft tissue")) for i in at]
    half = (len(tiles) + 1) // 2
    sheets = [pictures.sheet(part + [("", np.zeros_like(tiles[0][1]))] * (half - len(part)), 960, "seen from the feet" if n else "", None) for n, part in enumerate((tiles[:half], tiles[half:])) if part]
    return np.concatenate(sheets)


def start_image(folder: Path, **settings: Any) -> subprocess.Popen[str]:
    """:func:`make_image` in a process of its own, with as many workers as the computer has spare."""
    root = str(Path(__file__).resolve().parents[3])
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONPATH": os.pathsep.join(filter(None, (root, os.environ.get("PYTHONPATH"))))}
    flags = ["--as-is" if name == "bridged" else f"--{name.replace('_', '-')}={value}" for name, value in settings.items() if not (name == "bridged" and value)]
    return subprocess.Popen([sys.executable, "-m", __name__, str(folder), *flags], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)


def image_of(folder: Path, seconds: float = 900, **settings: Any) -> CtImage:
    process = start_image(folder, **settings)
    try:
        _, said = process.communicate(timeout=seconds)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise RuntimeError(f"the image of {folder} was not ready after {seconds:g} s") from None
    if process.returncode:
        raise RuntimeError(f"no image of {folder}: {(said or '').strip().splitlines()[-1:] or 'the process ended'}")
    return load_image(folder)


def scan_json(ct: Ct, **more: Any) -> dict[str, Any]:
    return {"ct": asdict(ct), "format": 1, "note": pictures.NOTE, **more}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="embeddyn CT image", description="The image of a simulated CT scan, from its raw data and what the scanner reported.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--kernel", choices=KERNELS, default="standard", help="the filter: smooth, standard or sharp")
    for name, default, text in (("size", 360.0, "mm of the picture"), ("thick", 2.0, "mm of a slice"), ("middle-y", 0.0, "mm, middle of the picture"), ("middle-z", 0.0, "mm, middle of the picture"),
                                ("x-from", None, "mm, first slice"), ("x-to", None, "mm, last slice")):
        parser.add_argument(f"--{name}", type=float, default=default, help=text)
    parser.add_argument("--pixels", type=int, default=320)
    parser.add_argument("--workers", type=int, default=0, help="processes; 0: half of the computer's threads, at most 6")
    parser.add_argument("--bad", default="", help="channels that are known to be dead, with commas between: they are taken from their neighbours")
    parser.add_argument("--as-is", dest="bridged", action="store_false", help="do not bridge views in which the tube has arced")
    given = vars(parser.parse_args(argv))
    folder = given.pop("folder")
    image = make_image(folder, **given)
    print(json.dumps({"image": str(folder / "image.png"), **{k: v for k, v in image.about.items() if k != "x_mm"}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
