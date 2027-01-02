"""Raw data of a real CT scanner, to the same image calculation as that of the simulated one.

It reads DICOM-CT-PD (B. Chen et al., Med. Phys. 42 (2015) 6964), the open format in which the Mayo Clinic publishes projections: a file
for each view, with the place of the detector and of the focal spot, and line integrals that are corrected and put through the logarithm
already. So the tables of :mod:`ctimage` for dark, air and hardening are not tested by it; geometry, filter, weights and the sums are.

Frame: ours (x to the head, y to the patient's left is negative, z up). The format's z is our x; seen from the table its angles run
against the clock from the top, as ours do for somebody who looks from the head. A command::

    python -m embeddyn.mechatronics.imaging.realct <zip or folder> <folder for the image> [--kernel sharp] [--from -120] [--to -100] ...
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

import numpy as np

from . import dicom, pictures, workers as processes
from .blocks import BlockWriter
from .ctbody import Body
from .ctdetector import Ct
from .ctimage import KERNELS, CtImage, Spot, reconstruct, thicker, water_curve
from .scanfile import write_json
from .xray import ENERGIES, spectrum

HEAD = 12000                                                     # bytes of a file in which the header surely ends
CELL, SPOT = 0.9, 0.9                                           # of a channel that counts; mm of the focal spot, across. Chosen: the format does not tell them
TWO = (-0.5 / math.sqrt(3), 0.5 / math.sqrt(3))                     # two rays with the spread of an even width of 1
NOTE = "REAL SCAN OF A TEST PHANTOM - NOT FOR DIAGNOSIS"
COLUMNS = ("number", "angle", "travel", "turn", "out", "along", "ma")
ANGLE, TRAVEL, RADIUS, LONG, MIDDLE = ((0x7031, n) for n in (0x1001, 0x1002, 0x1003, 0x1031, 0x1033))
TURN, ALONG, OUT, JUMPS, VIEWS, PHOTONS = ((0x7033, n) for n in (0x100B, 0x100C, 0x100D, 0x100E, 0x1013, 0x1065))
WIDE, TALL, SHAPE, ROWS, CHANNELS = ((0x7029, n) for n in (0x1002, 0x1006, 0x100B, 0x1010, 0x1011))
NUMBER, CURRENT, VOLTAGE, ZERO, SLOPE, WATER, PIXELS = (0x20, 0x13), (0x18, 0x1151), (0x18, 0x60), (0x28, 0x1052), (0x28, 0x1053), (0x7041, 0x1001), (0x7FE0, 0x10)


def _floats(value: bytes) -> np.ndarray:
    return np.frombuffer(value, "<f4").astype(float)


def _text(value: bytes) -> str:
    return value.decode("ascii", "replace").strip(" \0")


class _Files:
    """The views' files in a folder, or in the zip file as it was downloaded."""

    def __init__(self, source: Path) -> None:
        self.zip = zipfile.ZipFile(source) if source.is_file() else None
        names = self.zip.namelist() if self.zip else [str(p.relative_to(source)) for p in sorted(source.rglob("*.dcm"))]
        self.source, self.names = source, [n for n in names if n.lower().endswith(".dcm")]
        if not self.names:
            raise ValueError(f"no views (.dcm files) in {source}")

    def read(self, name: str, size: int = -1) -> bytes:
        with (self.zip.open(name) if self.zip else open(self.source / name, "rb")) as file:
            return file.read(size)


@dataclass
class RealScan:
    files: _Files
    names: list[str]                                             # by time
    views: np.ndarray                                            # a row for each view, COLUMNS
    ct: Ct
    spots: tuple[Spot, ...]
    first: float                                                 # degrees in our frame, of view 0
    mirrored: bool                                               # the picture comes out with left and right changed
    water: float                                                 # 1/mm
    about: dict[str, Any]
    photons: np.ndarray                                          # before the patient, for each channel, at the first view's current

    @property
    def travel(self) -> np.ndarray:
        return self.views[:, COLUMNS.index("travel")]

    @property
    def mas(self) -> float:
        """of a turn"""
        return float(self.views[:, COLUMNS.index("ma")].mean()) * self.about["turn_s"]

    def lines(self, begin: int, end: int, out: np.ndarray) -> None:
        """mm of water of the views, [view, row, channel], rows to the head"""
        for n in range(begin, end):
            d = dicom.plain(self.files.read(self.names[n]))
            p = np.frombuffer(d[PIXELS], "<u2").reshape(self.ct.channels, self.ct.rows).T[::-1].astype(np.float32)         # the manual's row 1 is nearest to the head
            out[n - begin] = (p[:, ::-1] if not self.mirrored else p) * (float(d[SLOPE]) / self.water) + float(d[ZERO]) / self.water


def open_scan(source: Path, progress: Callable[[float], None] | None = None) -> RealScan:
    """Reads the headers of all views and checks that they are an even helix, as the image calculation needs it."""
    files, rows, names, head = _Files(Path(source)), [], [], {}
    for n, name in enumerate(files.names):
        d = dicom.plain(files.read(name, HEAD))
        try:
            rows.append((int(d[NUMBER]), *(float(_floats(d[tag])[0]) for tag in (ANGLE, TRAVEL, TURN, OUT, ALONG)), float(d[CURRENT])))
        except KeyError as missing:
            raise ValueError(f"{name} has no element {missing}: it is no DICOM-CT-PD file") from None
        names.append(name)
        head = head or d
        if progress and n % 500 == 0:
            progress(n / len(files.names))
    table = np.array(rows)
    order = np.argsort(table[:, 0], kind="stable")
    table, names = table[order], [names[k] for k in order]
    return _scan(files, names, table, head)


def _scan(files: _Files, names: list[str], table: np.ndarray, d: dict[dicom.Tag, bytes]) -> RealScan:
    number = table[:, 0]
    if np.any(np.diff(number) != 1):
        raise ValueError(f"views are missing or there twice: {len(number)} files for the numbers {number[0]:.0f} to {number[-1]:.0f}")
    if _text(d[SHAPE]) != "CYLINDRICAL":
        raise ValueError(f"the detector is {_text(d[SHAPE]).lower()}: only a cylinder about the focal spot is understood")
    turn = int.from_bytes(d[VIEWS][:2], "little")
    steps = np.diff(np.unwrap(table[:, 1]))
    step = float(np.sign(steps.mean())) * 2 * math.pi / turn
    if np.abs(steps - step).max() > 0.02 * abs(step):
        raise ValueError("the views do not follow each other evenly")
    count = {"FFSNONE": 1, "FFSZ": 2, "FFSXY": 2, "FFSXYZ": 4}.get(_text(d[JUMPS]))
    places = table[:, 3:6]
    if count is None or len(places) < count or np.abs(places[count:] - places[:-count]).max() > 1e-3:
        raise ValueError(f"the focal spot jumps in an unknown way ({_text(d[JUMPS])})")
    # against our angles (as seen from the head) those of the format run backwards
    mirrored, way = step > 0, 1 if step > 0 else -1
    radius, long = float(_floats(d[RADIUS])[0]), float(_floats(d[LONG])[0])
    rows, channels = (int.from_bytes(d[tag][:2], "little") for tag in (ROWS, CHANNELS))
    wide, tall = float(_floats(d[WIDE])[0]), float(_floats(d[TALL])[0])
    channel, row = _floats(d[MIDDLE])
    shift = ((channels + 1) / 2 - channel) * way
    ct = Ct(focus=radius, detector=long, channels=channels, rows=rows, row=tall * radius / long, field=2 * radius * math.sin(wide / long * channels / 2), views=turn // count, shift=shift)
    spots = tuple(Spot(way * float(turned), float(out), float(along)) for turned, out, along in places[:count])
    table[:, 2] += (row - (rows + 1) / 2) * ct.row                # the middle of the rows, if the format's centre is not it
    about = {"scanner": _text(d.get((8, 0x70), b"")), "phantom": _text(d.get((0x10, 0x10), b"")), "protocol": _text(d.get((0x18, 0x1030), b"")), "date": _text(d.get((8, 0x23), b"")), "kv": float(d[VOLTAGE]), "turn_s": float(d[0x18, 0x1150]) / 1000,
             "pitch": abs(float(table[-1, 2] - table[0, 2])) / (len(table) - 1) * turn / (rows * ct.row), "focal_spot": _text(d[JUMPS]), "views": len(table), "views_per_turn": turn}
    angle = float(np.mean(np.unwrap(table[:, 1]) - step * np.arange(len(table))))              # of view 0, from all of them
    return RealScan(files, names, table, ct, spots, math.degrees(angle) * way, mirrored, float(d[WATER]), about, _floats(d[PHOTONS]) if PHOTONS in d else np.zeros(0))


def _rays(ct: Ct, spot: Spot, body: Body, place: tuple[float, float, float, float], angle: float, travel: float, kv: float, curve: np.ndarray, photons: np.ndarray, seed: tuple[int, ...]) -> np.ndarray:
    """What the real scanner would give for a drawn body: mm of water, [row, channel]. The spectrum is ours, the photons are the real one's."""
    a = math.radians(angle)
    c, s = math.cos(a), math.sin(a)
    around = lambda y, z: (y * c - z * s, y * s + z * c)         # noqa: E731
    radius = ct.focus + spot.out
    weight = (spectrum(kv) * ENERGIES).astype(np.float32)
    clear, left = ct.seen @ weight, np.zeros((ct.rows, ct.channels), np.float32)
    hit = np.flatnonzero(np.abs(ct.focus * np.sin(ct.fan)) < place[3])
    rows = np.arange(ct.rows)
    for lit, part in ((a, b) for a in TWO for b in TWO):         # every place of the focal spot with every place of a cell: then their widths add up
        y, z = around(-radius * math.sin(spot.turn) + lit * SPOT, radius * math.cos(spot.turn))
        source = np.array([travel + spot.along - place[0], y - place[1], z - place[2]])
        fan = ct.fan[hit] + part * CELL * ct.pitch
        y, z = around(ct.detector * np.sin(fan), ct.focus - ct.detector * np.cos(fan))
        ray = np.empty((ct.rows, len(hit), 3))
        ray[..., 0], ray[..., 1], ray[..., 2] = (travel + ct.heights * ct.detector / ct.focus - place[0])[:, None], y - place[1], z - place[2]
        ray = (ray - source).reshape(-1, 3)
        ray /= np.linalg.norm(ray, axis=1, keepdims=True)
        seen = (np.exp(-(body.paths(source, ray) @ body.attenuation)).reshape(ct.rows, len(hit), -1) * ct.seen[hit]) @ weight
        left[np.ix_(rows, hit)] += seen / 4
    share = np.ones_like(left)
    share[:, hit] = left[:, hit] / clear[hit]
    share += np.sqrt(share / photons) * np.random.default_rng(seed).standard_normal(share.shape, np.float32)
    p = -np.log(np.maximum(share, 1e-6))
    out = np.zeros_like(p)
    for n in range(curve.shape[1] - 1, -1, -1):
        out = (out + curve[:, n]) * p
    return out


@dataclass
class Twin(RealScan):
    """The same scan once more, with a drawn body instead of the real one: the same path, focal spot, number of photons. What then differs in the image is what our X-rays lack.
    No scattered rays, no afterglow, no table. ``place``: mm, where the body's middle was."""
    body: Body = None                                            # type: ignore[assignment]
    place: tuple[float, float, float] = (0.0, 0.0, 0.0)
    seed: int = 1

    @classmethod
    def of(cls, scan: RealScan, body: Body, place: tuple[float, float, float], seed: int = 1) -> "Twin":
        if not len(scan.photons):
            raise ValueError("the scan does not say how many photons it had")
        about = {**scan.about, "phantom": body.name, "scanner": "simulated twin of " + scan.about["scanner"]}
        return cls(**{**{k: getattr(scan, k) for k in RealScan.__dataclass_fields__}, "about": about, "body": body, "place": place, "seed": seed})

    def lines(self, begin: int, end: int, out: np.ndarray) -> None:
        ct, count = self.ct, len(self.spots)
        step, curve = 360 / (ct.views * count), water_curve(ct, self.about["kv"])
        ma = self.views[:, COLUMNS.index("ma")]
        photons = self.photons if self.mirrored else self.photons[::-1]
        far = max(math.hypot(abs(s.center[1]) + s.size[1], abs(s.center[2]) + s.size[2]) for s in self.body.solids) + math.hypot(*self.place[1:]) + 3
        jobs = [(ct, self.spots[n % count], self.body, (*self.place, far), self.first + n * step, float(self.travel[n]), self.about["kv"], curve, (photons * ma[n] / ma[0]).astype(np.float32), (self.seed, n)) for n in range(begin, end)]
        with processes.pool(processes.spare()) as pool:
            for n, got in enumerate(pool.map(_many, (jobs[k:k + 16] for k in range(0, len(jobs), 16)))):
                out[n * 16:n * 16 + len(got)] = got


def _many(jobs: list[tuple]) -> np.ndarray:
    return np.stack([_rays(*job) for job in jobs])


def _room(need: int) -> Path | None:
    """Where the lines may lie while they are worked on: in memory, if there is plenty; otherwise where temporary files go."""
    memory = Path("/dev/shm")
    return memory if memory.is_dir() and os.access(memory, os.W_OK) and shutil.disk_usage(memory).free > 2 * need else None


def pieces(scan: RealScan, slices: np.ndarray, most: float, far: float = 125.0) -> Iterator[tuple[np.ndarray, slice]]:
    """Slices a few at a time, each time with the views that see them: a whole scan does not fit into the memory. ``far``: mm from the axis to
    the picture's edge; what is farther from the tube than the axis is seen by more views."""
    reach = scan.ct.rows * scan.ct.row * 0.5 * (1 + far / scan.ct.focus) * 1.1 + 2
    begin = 0
    while begin < len(slices):
        end = begin + int(np.searchsorted(slices[begin:], slices[begin] + most, "right"))
        here = slices[begin:end]
        seen = np.flatnonzero((scan.travel > here[0] - reach) & (scan.travel < here[-1] + reach))
        if len(seen):
            count = len(scan.spots)
            yield here, slice(int(seen[0]) // count * count, int(seen[-1]) + 1)
        begin = end


def calculate(scan: RealScan, slices: np.ndarray, size: float = 250.0, pixels: int = 512, middle: tuple[float, float] = (0.0, 0.0), kernel: str | tuple[float, float] = "standard", workers: int = 0,
              most: float = 24.0, progress: Callable[[float], None] | None = None) -> CtImage:
    """The image at the places `slices` along x. ``most``: mm of slices at a time."""
    slices, out, done = np.asarray(slices, float), [], 0
    ct = scan.ct
    step, flip = 360 / (ct.views * len(scan.spots)), -1 if scan.mirrored else 1
    for here, views in pieces(scan, slices, most, size / 2 + math.hypot(*middle)):
        shape = (views.stop - views.start, ct.rows, ct.channels)
        with tempfile.TemporaryDirectory(prefix="ct-", dir=_room(int(np.prod(shape)) * 4)) as folder:
            p = np.lib.format.open_memmap(Path(folder) / "p.npy", "w+", np.float32, shape)
            scan.lines(views.start, views.stop, p)
            image = reconstruct(p, scan.first + views.start * step, scan.travel[views], ct, here, size, pixels, (flip * middle[0], middle[1]), kernel, workers=workers or processes.spare(), spots=scan.spots)
            del p
        out.append(image.values[:, ::flip])
        done += len(here)
        if progress:
            progress(done / len(slices))
    if done != len(slices):
        raise ValueError("no view sees some of these slices")
    pixel = size / pixels
    y = middle[0] + (np.arange(pixels) - (pixels - 1) / 2) * pixel
    return CtImage(np.concatenate(out), slices, y, image.z, {"kernel": kernel, "views": len(scan.names), "kv": scan.about["kv"], "note": pictures.NOTE if isinstance(scan, Twin) else NOTE})


def save(folder: Path, image: CtImage, scan: RealScan, **more: Any) -> dict[str, Any]:
    """As a folder that :func:`ctfile.load_image` opens."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    writer = BlockWriter(folder, "image")
    row = writer.append(np.clip(np.rint(image.values), -1024, 3071).astype("<i2"))
    writer.close()
    facts = {**image.about, "pixel_mm": image.pixel, "x_mm": [float(v) for v in image.x], "y_mm": [float(image.y[0]), float(image.y[-1])], "z_mm": [float(image.z[0]), float(image.z[-1])], "unit": "HU",
             "axes": ["x", "y", "z"], "sha256": row["sha256"], "mas_effective": round(scan.mas / scan.about["pitch"], 1), "scan": scan.about, **more}
    write_json(folder / "image.json", facts)
    return facts


def main(argv: list[str] | None = None) -> int:
    from .ctfile import montage
    parser = argparse.ArgumentParser(prog="embeddyn real CT", description="The image of a real CT scan from its published raw data (DICOM-CT-PD), with the calculation of the simulated scanner.")
    parser.add_argument("source", type=Path, help="the zip file or the folder with the views")
    parser.add_argument("folder", type=Path, help="where the image goes")
    parser.add_argument("--kernel", choices=KERNELS, default="standard")
    for name, default, text in (("from", None, "mm, first slice"), ("to", None, "mm, last slice"), ("thick", 3.0, "mm of a slice"), ("size", 250.0, "mm of the picture"), ("middle-y", 0.0, "mm, middle of the picture"), ("middle-z", 0.0, "mm, middle of the picture")):
        parser.add_argument(f"--{name}", type=float, default=default, help=text)
    parser.add_argument("--pixels", type=int, default=512)
    parser.add_argument("--workers", type=int, default=0)
    given = vars(parser.parse_args(argv))
    scan = open_scan(given["source"])
    edge = scan.ct.rows * scan.ct.row / 2
    low = given["from"] if given["from"] is not None else float(scan.travel.min()) + edge
    high = given["to"] if given["to"] is not None else float(scan.travel.max()) - edge
    fine = max(1, round(given["thick"]))
    slices = np.arange(low, high + 1e-6, given["thick"] / fine)
    image = thicker(calculate(scan, slices, given["size"], given["pixels"], (given["middle_y"], given["middle_z"]), given["kernel"], given["workers"], progress=lambda part: print(f"{100 * part:.0f} %", flush=True)), fine)
    image.about["slice_mm"] = given["thick"]
    facts = save(given["folder"], image, scan)
    (given["folder"] / "slices.png").write_bytes(pictures.png(montage(image)))
    print(json.dumps({k: v for k, v in facts.items() if k != "x_mm"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
