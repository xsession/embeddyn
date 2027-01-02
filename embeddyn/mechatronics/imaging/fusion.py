"""SPECT and CT together: the CT tells how much the body weakens the photons of Tc-99m, and where its organs are.

1. CT numbers become attenuation at 140.5 keV by a table for each tube voltage (`CURVES`), measured with a service scan of the phantom
   ``inserts``. A CT that ran at another voltage than it says gives a wrong map, and a wrong activity.
2. The map is put on the pixels of the SPECT with the places that the controllers REPORT and with the alignment table, which comes
   from a scan of three capsules. Nothing here can ask for a true place: the logs come in through :meth:`MachineLog.reported`.
3. The SPECT is reconstructed with this map, and both images are drawn over each other.

A point p of the CT's image is in the SPECT's image at ``p + travel + lift + align``. :func:`truth` compares that with where the mechanics
really had the body. It is for tests and for the engineer; no real scanner has it, and the reconstruction does not call it. A wrong table and
a wrong alignment can cancel each other, and the image looks right; there each shows by itself. It is also a command::

    python -m embeddyn.mechatronics.imaging.fusion <CT scan> <SPECT scan> [--align 1.8 -1.2 0.9] [--capsules]
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
from scipy.ndimage import map_coordinates, uniform_filter1d

from ..adapters.engine import Engine
from . import ctfile, pictures, scanfile
from .blocks import BlockReader, BlockWriter
from .ctbody import CAPSULES, INSERTS
from .ctimage import CtImage
from .hybrid import KEV, TableLog
from .machinelog import MachineLog
from .reconstruct import Image
from .xray import attenuation

MATERIALS = ("lung", "water", "tissue", "marrow", "bone")         # of the table, by rising CT number
# kV: the CT numbers of these materials in a scan of the phantom `inserts` (measure_curve; the tests measure one again)
CURVES: dict[int, tuple[float, ...]] = {
    80: (-697.6, -1.3, 48.1, 409.5, 2027.6), 100: (-698.4, -1.3, 46.5, 346.5, 1727.7), 120: (-698.8, -1.1, 45.7, 311.5, 1553.3), 140: (-699.0, -1.1, 45.2, 288.5, 1435.8)}
CT_PICTURE = {"size": 460.0, "pixels": 256, "thick": 2.0}        # wide enough for the tabletop, which weakens photons too


def measure_curve(kv: float, seed: int = 1) -> tuple[float, ...]:
    """The service scan: one slice of the phantom with known rods."""
    from .ctbody import inserts
    from .ctdetector import Ct, Detector, Pose
    from .ctimage import lengths, reconstruct, service
    from .ctquality import disc
    ct, body = Ct(rows=1, channels=448, field=250.0, views=492), inserts()
    detector, rng = Detector(ct, seed), np.random.default_rng([seed, 140])
    table, raw, reference = service(ct, detector, kv, seed), [], []
    for k in range(ct.views):
        pose = Pose(k * 360 / ct.views, 0.0, kv, 400 * 0.5 / ct.views, 0.5 / ct.views, 360 / ct.views)
        raw.append(detector.count(*detector.signal(body, pose, (1, 1, 1)), pose.seconds, rng))
        reference.append(detector.reference(pose, rng))
    image = reconstruct(lengths(np.stack(raw), np.array(reference), table), 0, np.zeros(ct.views), ct, np.array([0.0]), 230.0, 256)
    return tuple(round(float(disc(image, *(INSERTS[m] if m in INSERTS else (0.0, 0.0)), 9.0).mean()), 1) for m in MATERIALS)


def to_attenuation(hu: np.ndarray, kv: float) -> np.ndarray:
    """1/mm at 140.5 keV. Air and what is emptier: 0; beyond the bone of the table: on along the last line."""
    known = np.array(sorted(CURVES), float)
    if not known[0] <= kv <= known[-1]:
        raise ValueError(f"no table of attenuation for {kv:g} kV: it goes from {known[0]:g} to {known[-1]:g} kV")
    numbers = [float(np.interp(kv, known, [CURVES[int(k)][n] for k in known])) for n in range(len(MATERIALS))]
    values = [float(attenuation(m, KEV)) for m in MATERIALS]
    more = 3000.0
    steep = (values[-1] - values[-2]) / (numbers[-1] - numbers[-2])
    return np.interp(hu, [-1000.0, *numbers, numbers[-1] + more], [0.0, *values, values[-1] + steep * more]).astype(np.float32)


# -- one image on the other ------------------------------------------------------------------------------------------------------------------
def way(folder: Path, align: Sequence[float], log: MachineLog | None = None) -> tuple[float, float, float]:
    """What to add to a place in the CT's image to get it in the SPECT's, mm: what the controllers say, and the alignment table."""
    said = (log if log is not None else TableLog.load(folder)).reported()
    return float(np.mean(said.travel)) + align[0], align[1], float(np.mean(said.lift)) + align[2]


def onto(ct: CtImage, values: np.ndarray, places: Sequence[np.ndarray], shift: Sequence[float], outside: float) -> np.ndarray:
    """`values` on the CT's pixels, at other places (x, y, z) of the SPECT's frame. Along x the CT's end slices go on for 20 mm."""
    steps = [(axis[1] - axis[0]) if len(axis) > 1 else 1.0 for axis in (ct.x, ct.y, ct.z)]
    pixels = [abs(axis[1] - axis[0]) if len(axis) > 1 else 1.0 for axis in places]
    smooth = values.astype(np.float32)
    for axis, (coarse, fine) in enumerate(zip(pixels, steps)):    # the mean over the coarser pixel, not one place in it
        if (times := int(round(coarse / fine))) > 1:
            smooth = uniform_filter1d(smooth, times, axis=axis, mode="nearest")
    at = [(np.asarray(p) - s - axis[0]) / step for p, s, axis, step in zip(places, shift, (ct.x, ct.y, ct.z), steps)]
    there = (at[0] >= -20 / steps[0]) & (at[0] <= len(ct.x) - 1 + 20 / steps[0])
    at[0] = np.clip(at[0], 0, len(ct.x) - 1)
    out = map_coordinates(smooth, np.meshgrid(*at, indexing="ij"), order=1, mode="constant", cval=outside).astype(np.float32)
    out[~there] = outside
    return out


def attenuation_map(ct: CtImage, kv: float, camera: Any, shift: Sequence[float]) -> np.ndarray:
    along, across = camera.places
    return onto(ct, to_attenuation(ct.values, kv), (along, across, across), shift, 0.0)


# -- the capsules ----------------------------------------------------------------------------------------------------------------------------
def spots(values: np.ndarray, places: Sequence[np.ndarray], count: int = 3, around: float = 14.0, apart: float = 30.0) -> np.ndarray:
    """Centres of mass of the brightest separate spots, [count, 3] mm. One after the other: metal is brighter than a CT can count, and
    has many places that are equally the brightest."""
    left, least, peaks = values.astype(np.float32), 0.2 * float(values.max()), []
    while len(peaks) < count and left.max() > max(least, 0.0):
        peak = np.unravel_index(int(np.argmax(left)), left.shape)
        peaks.append(peak)
        left[tuple(slice(*np.flatnonzero(np.abs(p - p[k]) <= apart)[[0, -1]] + np.array([0, 1])) for p, k in zip(places, peak))] = 0
    if len(peaks) < count:
        raise ValueError(f"{len(peaks)} capsules in the image, not {count}")
    found = []
    for peak in peaks:
        box = [np.flatnonzero(np.abs(p - p[k]) <= around) for p, k in zip(places, peak)]
        part = values[np.ix_(*box)].astype(float)
        part = np.where(part > 0.1 * part.max(), part, 0)
        found.append([float((part.sum(tuple(k for k in range(3) if k != axis)) * places[axis][box[axis]]).sum() / part.sum()) for axis in range(3)])
    return np.array(found)


def matched(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    """`second` in the order in which its spots fit those of `first` best: by the distances between them, whatever the shift."""
    def misfit(order: tuple[int, ...]) -> float:
        away = second[list(order)] - first
        return float(((away - away.mean(0)) ** 2).sum())
    return second[list(min(itertools.permutations(range(len(second))), key=misfit))]


def capsules(ct: CtImage, image: Image) -> tuple[np.ndarray, np.ndarray]:
    """The three capsules in both images, in one order (along x in the CT), mm."""
    here = spots(np.maximum(ct.values + 1000 - 60, 0), (ct.x, ct.y, ct.z), len(CAPSULES), around=6.0)
    here = here[np.argsort(here[:, 0])]
    return here, matched(here, spots(image.values, image.places, len(CAPSULES)))


# -- the pair of scans -------------------------------------------------------------------------------------------------------------------------
def make(ct_folder: Path, spect_folder: Path, align: Sequence[float] = (0.0, 0.0, 0.0), points: bool = False, corrected: bool = True, iterations: int = 6, smooth: float = 6.0, log: MachineLog | None = None) -> dict[str, Any]:
    """The images of both scans, in the SPECT scan's folder: ``image`` (Bq/ml), ``ct`` (the CT on the SPECT's pixels), ``attenuation``, ``fused.png``, ``fusion.json``.
    ``log``: that of the SPECT, when it is not in the scan's own folder (study.py)."""
    ct_folder, spect_folder = Path(ct_folder), Path(spect_folder)
    scan = scanfile.about(spect_folder)
    camera, shift = scanfile.camera_of(scan), way(spect_folder, align, log)
    kv = float(ctfile.about(ct_folder)["kv"])
    ct = ctfile.load_image(ct_folder) if (ct_folder / "image.json").exists() else ctfile.make_image(ct_folder, **CT_PICTURE)
    weakens = attenuation_map(ct, kv, camera, shift)
    image = scanfile.make_image(spect_folder, iterations=iterations, smooth=0.0 if points else smooth, attenuation=weakens if corrected and not points else False, log_class=TableLog, log=log)
    numbers = onto(ct, ct.values, image.places, shift, -1000.0)
    for name, values in (("ct", numbers), ("attenuation", weakens)):
        writer = BlockWriter(spect_folder, name)
        writer.append(values.astype("<f4"))
        writer.close()
    facts: dict[str, Any] = {"ct_scan": str(ct_folder), "kv": kv, "align_mm": [float(a) for a in align], "shift_mm": [round(float(s), 3) for s in shift], "attenuation": "from the CT" if corrected and not points else "none",
                             "covered_mm": [round(float(ct.x[0] + shift[0]), 2), round(float(ct.x[-1] + shift[0]), 2)], "note": pictures.NOTE}
    if points:
        here, there = capsules(ct, image)
        facts |= {"ct_points_mm": here.round(3).tolist(), "spect_points_mm": there.round(3).tolist()}
    scanfile.write_json(spect_folder / "fusion.json", facts)
    (spect_folder / "fused.png").write_bytes(pictures.png(overlay(ct, image, shift, facts)))
    return facts


def overlay(ct: CtImage, image: Image, shift: Sequence[float], facts: Mapping[str, Any], width: int = 960, pixel: float = 1.5) -> np.ndarray:
    """Three cuts through the brightest place: the CT in grey, the SPECT in colour over it."""
    low, high = facts["covered_mm"]
    x, y, z = image.places
    seen = np.where(((x >= low) & (x <= high))[:, None, None], image.values, 0.0)
    if seen.max() <= 0:
        seen = image.values
    hot = np.argwhere(seen >= np.quantile(seen, 0.9998)) if "ct_points_mm" not in facts else np.array([np.unravel_index(int(np.argmax(seen)), seen.shape)])
    at = [float(p[hot[:, k]].mean()) for k, p in enumerate((x, y, z))]
    fine = [np.arange(max(low, x[0]), min(high, x[-1]), pixel), np.arange(-215, 215.1, pixel), np.arange(-165, 135.1, pixel)]
    top, tiles = float(np.quantile(seen, 0.9998)) or 1.0, []
    for name, axis in (("across (seen from the feet)", 0), ("front", 2), ("side", 1)):
        cut = [np.array([at[k]]) if k == axis else fine[k] for k in range(3)]
        grid = np.meshgrid(*[(c - p[0]) / (p[1] - p[0]) for c, p in zip(cut, (x, y, z))], indexing="ij")
        glow = map_coordinates(image.values, grid, order=1).squeeze(axis)
        numbers = onto(ct, ct.values, cut, shift, -1000.0).squeeze(axis) if len(cut[axis]) == 1 else None
        base = ctfile.grey(numbers, "soft tissue").astype(float)
        warm = np.clip(glow / top, 0, 1)[..., None]
        both = base * (1 - 0.75 * np.sqrt(warm)) + pictures.colours(glow, top) * 0.75 * np.sqrt(warm)
        both = np.clip(both, 0, 255).astype(np.uint8)
        tiles.append((name, both.transpose(1, 0, 2)[::-1, ::-1] if axis == 0 else both[::-1, ::-1]))
    words = f"CT {facts['kv']:.0f} kV in grey, SPECT in colour (white {top / 1000:.0f} kBq/ml); the CT is shifted by {', '.join(f'{s:.1f}' for s in shift)} mm; absorption: {facts['attenuation']}"
    return pictures.sheet(tiles, width, words, (50 / pixel, "50 mm"))


def load(folder: Path, name: str) -> np.ndarray:
    return BlockReader(Path(folder), name).read(0)


def truth(ct_folder: Path, spect_folder: Path, align: Sequence[float] = (0.0, 0.0, 0.0)) -> dict[str, list[float]]:
    """How far the fusion is off, mm along x, y, z, and why. ``off``: all together. ``table``: what the controllers say about the way between the
    scanners, against the mechanics (with what lies wrong on the table). ``align``: the alignment table against how the SPECT gantry is mounted.
    From the TRUE columns of both logs: for tests and the engineer, never for an image."""
    ct, spect = ctfile.ViewLog.load(ct_folder).rows, TableLog.load(spect_folder).rows
    mounted = np.array(scanfile.about(spect_folder)["phantom"].get("mounted_off_mm", (0.0, 0.0, 0.0)))
    true = np.array([spect["true_travel"].mean(), spect["true_side"].mean(), spect["true_lift"].mean() - ct["true_lift"].mean()])
    true[0] += (ct["true_travel"] - ct["said_travel"]).mean()    # the CT's image has its slices where the table was said to be
    used, by = np.array(way(spect_folder, align)), np.array(align) - mounted
    return {"off": (used - true).round(3).tolist(), "table": (used - true - by).round(3).tolist(), "align": by.round(3).tolist()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="embeddyn SPECT/CT image", description="The fused image of a simulated CT and a simulated SPECT scan of the same body.")
    parser.add_argument("ct", type=Path, help="folder of the CT scan")
    parser.add_argument("spect", type=Path, help="folder of the SPECT scan")
    parser.add_argument("--align", type=float, nargs=3, default=(0.0, 0.0, 0.0), metavar=("X", "Y", "Z"), help="mm, the alignment table")
    parser.add_argument("--capsules", dest="points", action="store_true", help="find the three capsules in both images")
    parser.add_argument("--no-attenuation", dest="corrected", action="store_false", help="do not correct for the body's own absorption")
    parser.add_argument("--iterations", type=int, default=6)
    parser.add_argument("--smooth", type=float, default=6.0, help="FWHM of the filter at the end, mm")
    given = vars(parser.parse_args(argv))
    print(json.dumps(make(given.pop("ct"), given.pop("spect"), **given)))
    return 0


def start(ct_folder: Path, spect_folder: Path, align: Sequence[float], points: bool) -> subprocess.Popen[str]:
    root = str(Path(__file__).resolve().parents[3])
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONPATH": os.pathsep.join(filter(None, (root, os.environ.get("PYTHONPATH"))))}
    return subprocess.Popen([sys.executable, "-m", __name__, str(ct_folder), str(spect_folder), "--align", *(f"{a:.6f}" for a in align), *(["--capsules"] if points else [])],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)


class ImageComputer(Engine):
    """The computer of the console: it hears from both scanners when a scan is finished, makes the images, and tells the coordinator that they are
    ready, with the places of the capsules when these were scanned. The run waits for the images, so it is the same each time."""
    inputs = ("align_x", "align_y", "align_z", "calibrate")
    outputs = ("ready", "failed", *(f"{side}{n}{axis}" for side in ("ct", "nm") for n in range(1, 4) for axis in "xyz"))
    units = {**dict.fromkeys(outputs[2:], "mm"), **dict.fromkeys(("align_x", "align_y", "align_z"), "mm")}
    event_inputs = ("ct", "spect")
    event_outputs = text_outputs = ("ct_image", "fused")

    def __init__(self) -> None:
        self.given = dict.fromkeys(self.outputs, 0.0)
        self.finished: dict[str, Path] = {}
        self.jobs: list[str] = []
        self.shown: dict[str, np.ndarray] = {}
        self.events: list[tuple[float, str, Any]] = []
        self.frames = 0

    def receive(self, now: float, port: str, payload: Any) -> None:
        if isinstance(payload, Mapping) and payload.get("finished") and payload.get("complete"):
            self.finished[port] = Path(payload["folder"])
            self.jobs.append(port)

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        for port in self.jobs:
            if port == "ct":
                self._show(until, "ct_image", ctfile.overview(ctfile.image_of(self.finished["ct"], **CT_PICTURE)))
            elif "ct" in self.finished:
                self._fuse(until, [values[f"align_{a}"] for a in "xyz"], values["calibrate"] > 0.5)
        self.jobs.clear()
        return self.given

    def _fuse(self, now: float, align: list[float], points: bool) -> None:
        ct, spect = self.finished["ct"], self.finished["spect"]
        process = start(ct, spect, (0.0, 0.0, 0.0) if points else align, points)
        try:
            _, said = process.communicate(timeout=900)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            said = "it took more than 900 s"
        facts = {}
        if process.returncode == 0:
            facts = json.loads((spect / "fusion.json").read_text(encoding="utf-8"))
            for side, name in (("ct", "ct_points_mm"), ("nm", "spect_points_mm")):
                for n, at in enumerate(facts.get(name, ()), 1):
                    self.given |= {f"{side}{n}{axis}": float(v) for axis, v in zip("xyz", at)}
            from PIL import Image as Picture
            self._show(now, "fused", np.asarray(Picture.open(spect / "fused.png").convert("RGB")), folder=str(spect), why="")
        else:
            why = ((said or "").strip().splitlines() or ["the process ended"])[-1]
            self._show(now, "fused", pictures.sheet([("no image", np.zeros((160, 480, 3), np.uint8))], 960, why[:150]), folder=str(spect), why=why)
        self.given["failed"] = float(not facts)
        self.given["ready"] += 1

    def _show(self, now: float, port: str, rgb: np.ndarray, **more: Any) -> None:
        self.frames += 1
        self.shown[port] = rgb
        self.events.append((now, port, {"frame": self.frames, "width": rgb.shape[1], "height": rgb.shape[0], **more}))

    def close(self) -> None:
        """The adapter's word for a plant with pictures; there is nothing to end."""

    def picture(self, port: str) -> np.ndarray | None:
        return self.shown.get(port)

    def depth(self, port: str) -> None:
        return None

    track = shape = depth

    def pop_events(self) -> list[tuple[float, str, Any]]:
        out, self.events = self.events, []
        return out


if __name__ == "__main__":
    raise SystemExit(main())
