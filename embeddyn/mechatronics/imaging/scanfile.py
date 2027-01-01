"""A scan on the disk, and its way to an image.

A folder has ``scan.json`` (camera, what lies on the table, which windows), the blocks ``raw`` (a row of the machine log each),
``machine-log`` and ``uniformity`` (the scanner's own service table). :func:`make_image` adds ``image.bin`` (Bq/ml, [x, y, z]),
``image.png``, ``slices.png`` and ``image.json`` with what it was made with. It is also a command::

    python -m embeddyn.mechatronics.imaging.scanfile <folder> [--iterations 4] [--no-attenuation] ...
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

from . import phantoms, pictures
from .blocks import BlockReader, BlockWriter
from .machinelog import MachineLog
from .projector import Camera
from .reconstruct import Image, reconstruct

KEEP = ("raw.bin", "raw.jsonl", "machine-log.bin", "machine-log.jsonl", "uniformity.bin", "uniformity.jsonl", "scan.json")


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def about(folder: Path) -> dict[str, Any]:
    path = Path(folder) / "scan.json"
    if not path.is_file():
        raise FileNotFoundError(f"there is no finished scan in {folder}")
    return json.loads(path.read_text(encoding="utf-8"))


def camera_of(scan: dict[str, Any]) -> Camera:
    given = dict(scan["camera"])
    return Camera(**{**given, "windows": tuple(given["windows"])})


def ideal_attenuation(scan: dict[str, Any], camera: Camera) -> np.ndarray | None:
    """The phantom's own attenuation on the pixels of the image. A real scanner gets it from its CT: this stands in for it."""
    if scan["phantom"]["name"] not in phantoms.KINDS:
        raise ValueError(f"{scan['phantom']['name']} was scanned in a scanner with a CT: its map comes from there (imaging/fusion.py)")
    phantom = phantoms.make(scan["phantom"]["name"], **scan["phantom"]["settings"])
    if not phantom.shapes:
        return None
    along, across = camera.places
    x, y, z = np.meshgrid(along, across, across, indexing="ij", sparse=True)
    return phantom.maps(x, y, z, camera.pixel)[1]


def load_image(folder: Path) -> Image:
    folder = Path(folder)
    info = json.loads((folder / "image.json").read_text(encoding="utf-8"))
    return Image(BlockReader(folder, "image").read(0), info["pixel_mm"], info)


def make_image(folder: Path, iterations: int = 4, subsets: int = 6, attenuation: bool | np.ndarray = True, scatter: bool = True, uniformity: bool = True, smooth: float = 6.0, progress: Any = None, log_class: type[MachineLog] = MachineLog, log: MachineLog | None = None) -> Image:
    """``attenuation``: a map in 1/mm on the pixels of the image, or True: that of the phantom itself. ``log``: the machine log, when it is not in the scan's own folder (study.py)."""
    folder, given = Path(folder), attenuation if isinstance(attenuation, np.ndarray) else None
    scan, log = about(folder), log if log is not None else log_class.load(folder)
    camera, raw = camera_of(scan), np.stack(list(BlockReader(folder, "raw")))
    seen = np.flatnonzero(raw[:, 0].sum((0, 2)) > 0.002 * raw[:, 0].sum((0, 2)).max())
    slices = slice(int(max(0, seen[0] - 2)), int(min(camera.along, seen[-1] + 3))) if len(seen) else slice(0, camera.along)
    image = reconstruct(raw, log, camera, BlockReader(folder, "uniformity").read(0) if uniformity else None, given if given is not None else ideal_attenuation(scan, camera) if attenuation else None,
                        iterations=iterations, subsets=subsets, slices=slices, scatter=scatter, smooth=smooth, progress=progress, threads=min(6, max(1, (os.cpu_count() or 2) // 2)))
    whole = np.zeros((camera.along, camera.across, camera.across), "<f4")
    whole[slices] = image.values
    image = Image(whole, image.pixel, image.about)
    writer = BlockWriter(folder, "image")
    row = writer.append(whole)
    writer.close()
    write_json(folder / "image.json", {**image.about, "pixel_mm": image.pixel, "unit": "Bq/ml at the start of the scan", "axes": ["x", "y", "z"], "sha256": row["sha256"], "note": pictures.NOTE,
                                       "attenuation": "from the CT" if given is not None else "the phantom's own, in place of a CT" if image.about["attenuation"] == "map" else "none"})
    (folder / "image.png").write_bytes(pictures.png(overview(image)))
    (folder / "slices.png").write_bytes(pictures.png(montage(image)))
    return image


def _part(image: Image, top: float, least: float = 100.0, edge: float = 20.0) -> tuple[slice, ...]:
    """The part of the image that has something in it, with an edge about it, and not smaller than `least` mm."""
    out = []
    for axis, places in enumerate(image.places):
        there = places[image.values.max(tuple(k for k in range(3) if k != axis)) > 0.02 * top]
        low, high = (there[0] - edge, there[-1] + edge) if len(there) else (places[0], places[-1])
        wider = max(0.0, least - (high - low)) / 2
        seen = np.flatnonzero((places >= low - wider) & (places <= high + wider))
        out.append(slice(int(seen[0]), int(seen[-1]) + 1))
    return tuple(out)


def overview(image: Image, width: int = 960) -> np.ndarray:
    values = image.values
    hot = values >= np.quantile(values, 0.9995)
    at = [int(round(float(np.average(k, weights=values[hot])))) for k in np.nonzero(hot)] if hot.any() and values.max() > 0 else [n // 2 for n in values.shape]
    part = _part(image, float(values.max()) or 1.0)
    cuts = pictures.slices(values[part], [min(max(k - p.start, 0), p.stop - p.start - 1) for k, p in zip(at, part)])
    top = max(float(cut.max()) for _, cut in cuts) or 1.0
    place = ", ".join(f"{name} {image.places[n][at[n]]:.0f}" for n, name in enumerate("xyz"))
    words = f"cuts at {place} mm; white is {top / 1000:.3g} kBq/ml; {image.about.get('views', '?')} views"
    bar = 100 if sum(cut.shape[1] for _, cut in cuts) * image.pixel > 500 else 20
    return pictures.sheet([(title, pictures.colours(cut, top)) for title, cut in cuts], width, words, (bar / image.pixel, f"{bar} mm"))


def montage(image: Image, count: int = 10) -> np.ndarray:
    """Cuts across the patient, evenly from the first to the last that has something in it, in two rows; all at one scale."""
    values, there = image.values, np.flatnonzero(image.values.any((1, 2)))
    at = np.linspace(there[0] + 1, there[-1] - 1, count).round().astype(int) if len(there) > 2 else [len(values) // 2]
    top = float(values.max()) or 1.0
    tiles = [(f"x {image.places[0][i]:.0f} mm", pictures.colours(pictures.slices(values, (i, 0, 0))[0][1], top)) for i in at]
    half = (len(tiles) + 1) // 2
    rows = [pictures.sheet(part, 960, "seen from the feet" if n else "", (100 / image.pixel, "100 mm") if n else None) for n, part in enumerate((tiles[:half], tiles[half:])) if part]
    return np.concatenate(rows)


def command(folder: Path, **settings: Any) -> list[str]:
    flags = [f"--{name.replace('_', '-')}={value}" for name, value in settings.items() if not isinstance(value, bool)]
    return [sys.executable, "-m", __name__, str(folder), *flags, *(f"--no-{name}" for name, value in settings.items() if value is False)]


def start_image(folder: Path, **settings: Any) -> subprocess.Popen[str]:
    """:func:`make_image` in a process of its own: numpy may then use one thread for each view, which is much faster."""
    root = str(Path(__file__).resolve().parents[3])
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONPATH": os.pathsep.join(filter(None, (root, os.environ.get("PYTHONPATH"))))}
    return subprocess.Popen(command(folder, **settings), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)


def image_of(folder: Path, seconds: float = 900, **settings: Any) -> Image:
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


def scan_json(camera: Camera, **more: Any) -> dict[str, Any]:
    return {"camera": asdict(camera), "format": 1, "note": pictures.NOTE, **more}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="embeddyn scan image", description="The image of a simulated scan, from its raw data and what the scanner reported.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--iterations", type=int, default=4)
    parser.add_argument("--subsets", type=int, default=6)
    parser.add_argument("--smooth", type=float, default=6.0, help="FWHM of the filter at the end, mm")
    for name, text in (("attenuation", "do not correct for the patient's own absorption"), ("scatter", "do not take off scattered photons"), ("uniformity", "do not use the flood table")):
        parser.add_argument(f"--no-{name}", dest=name, action="store_false", help=text)
    given = vars(parser.parse_args(argv))
    folder = given.pop("folder")
    image = make_image(folder, **given)
    print(json.dumps({"image": str(folder / "image.png"), **image.about}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
