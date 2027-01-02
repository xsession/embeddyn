"""One patient through a CT, a PET and a SPECT: one machine log, three images in one frame, and their DICOM files.

Each scanner writes its own raw data and its own log while it scans. When the coordinator asks for the images, :func:`make` joins the logs to
one (:class:`StudyLog`), on one clock, and from then on nothing is read from the three others. The CT's image gives the PET and the SPECT
their maps of attenuation. All three images have their places in the CT's frame: in the PET's the way of the table is in the reconstruction,
the SPECT's is moved afterwards, both by what the controllers REPORT and by the alignment table. :func:`truth` compares that with the
mechanics; it is for tests and the engineer.

A study folder has ``study.json``, the block ``machine-log``, ``fused.png`` and ``dicom/CT``, ``dicom/PT``, ``dicom/NM``. It is also a command::

    python -m embeddyn.mechatronics.imaging.study <folder> --ct <scan> [--pet <scan>] [--spect <scan>] [--align-pet X Y Z] [--align-spect X Y Z] [--capsules]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
from scipy.ndimage import map_coordinates

from ..adapters.engine import Engine
from . import ctfile, dicom, fusion, petfile, pictures, scanfile
from .blocks import BlockReader, BlockWriter
from .ctbody import CAPSULES
from .ctimage import CtImage
from .gammacamera import scans_folder
from .hybrid import TableLog
from .machinelog import MachineLog
from .petbody import CtMap

LOGS: dict[str, type[MachineLog]] = {"CT": ctfile.ViewLog, "PET": petfile.PetLog, "SPECT": TableLog}
PLANES = tuple(LOGS)
ZERO = (0.0, 0.0, 0.0)


class StudyLog:
    """A row for each view of the CT, block of the PET, and view of a head of the SPECT, by time. ``plane``: its number in PLANES; ``clock``: s since the run began, by the machine's clock.
    A column that a plane does not have is NaN there."""
    columns = ("plane", "clock", *dict.fromkeys(name for log in LOGS.values() for name in log.columns))
    dtype = np.dtype([(name, "<f8") for name in columns])

    def __init__(self, rows: np.ndarray) -> None:
        if rows.dtype != self.dtype:
            raise ValueError(f"a study's log with other columns: {rows.dtype.names}")
        self.rows = rows

    @classmethod
    def gather(cls, folders: Mapping[str, Path]) -> "StudyLog":
        parts = []
        for plane, folder in folders.items():
            scan, own = scanfile.about(folder), LOGS[plane].load(folder).rows
            rows = np.full(len(own), np.nan, cls.dtype)
            for name in own.dtype.names:
                rows[name] = own[name]
            rows["plane"] = PLANES.index(plane)
            rows["clock"] = began(scan) + (own["time"] if plane == "CT" else own["start"] / scan["time_factor"])
            parts.append(rows)
        rows = np.concatenate(parts)
        return cls(rows[np.argsort(rows["clock"], kind="stable")])

    def part(self, plane: str) -> MachineLog:
        """The log of one scanner, as it wrote it."""
        rows = self.rows[self.rows["plane"] == PLANES.index(plane)]
        kind = LOGS[plane]
        own = np.empty(len(rows), kind.dtype)
        for name in kind.columns:
            own[name] = rows[name]
        return kind(own)

    def save(self, folder: Path) -> dict[str, Any]:
        writer = BlockWriter(folder, "machine-log")
        try:
            return writer.append(self.rows)
        finally:
            writer.close()

    @classmethod
    def load(cls, folder: Path) -> "StudyLog":
        return cls(BlockReader(folder, "machine-log").read(0))


def began(scan: Mapping[str, Any]) -> float:
    """s of the run at which a scan began, from its scan.json."""
    return float(scan["start_seconds"] if "start_seconds" in scan else scan["start_s"] / scan["time_factor"])


def ct_map(ct: CtImage, kv: float, cell: float = petfile.CELL) -> CtMap:
    """The CT's image on the cells that the PET takes its map from."""
    places = [np.arange(axis[0] + cell / 4, axis[-1], cell) for axis in (ct.x, ct.y, ct.z)]
    return CtMap(fusion.onto(ct, ct.values, places, ZERO, -1000.0), np.array([p[0] for p in places]), cell, kv, f"CT of this study, {kv:g} kV")


def _in_ct(points: np.ndarray, shift: Sequence[float]) -> list[list[float]]:
    return (points - np.array(shift)).round(3).tolist()


def make(folder: Path, ct: Path, pet: Path | None = None, spect: Path | None = None, align_pet: Sequence[float] = ZERO, align_spect: Sequence[float] = ZERO, points: bool = False, cut: Sequence[float] | None = None,
         day: str = "", seconds: float | None = None, iterations: int = 4, smooth: float = 5.0, time_of_flight: bool = True) -> dict[str, Any]:
    """``points``: the three capsules lie on the table: find them, and let the alignment tables out. ``cut``: the place in the CT that the picture goes through, mm; without it the brightest of the PET.
    ``day``, ``seconds``: the date and the time of day at which the run began, for the DICOM files; without them now."""
    folder = Path(folder)
    folders = {plane: Path(f) for plane, f in zip(PLANES, (ct, pet, spect)) if f is not None}
    log = StudyLog.gather(folders)
    row = log.save(folder)
    log = StudyLog.load(folder)
    if points:
        align_pet = align_spect = ZERO
    scans = {plane: scanfile.about(f) for plane, f in folders.items()}
    kv = float(scans["CT"]["kv"])
    ctfile.make_image(folders["CT"], **fusion.CT_PICTURE, log=log.part("CT"))
    image = ctfile.load_image(folders["CT"])                     # as it is stored, in whole HU: the last digits depend on the number of processes
    facts: dict[str, Any] = {"planes": list(folders), "scans": {plane: str(f) for plane, f in folders.items()}, "raw_sha256": {plane: _hash(f) for plane, f in folders.items()}, "log_sha256": row["sha256"], "kv": kv,
                             "align_mm": {"PET": list(map(float, align_pet)), "SPECT": list(map(float, align_spect))}, "began_s": {plane: round(began(scan), 3) for plane, scan in scans.items()}, "note": pictures.NOTE}
    found: dict[str, Any] = {}
    if points:
        here = fusion.spots(np.maximum(image.values + 1000 - 60, 0), (image.x, image.y, image.z), len(CAPSULES), around=6.0)
        here = here[np.argsort(here[:, 0])]
        found["CT"] = here.round(3).tolist()
    said = log.part("CT").reported()
    series = [dicom.Series("CT", image.values, (image.x, image.y, image.z), "CT, standard filter", began(scans["CT"]), float(said.time[-1] - said.time[0]), more={"kv": kv})]
    if "PET" in folders:
        if points:                                               # fine cells and few rounds: after many a capsule is in one cell, and its place is that of the cell
            seen = petfile.make_image(folders["PET"], None, align_pet, wide=100.0, low=-100.0, high=100.0, log=log.part("PET"), iterations=1, subsets=4, smooth=0.0, time_of_flight=True, cell=2.0)
        else:
            seen = petfile.make_image(folders["PET"], ct_map(image, kv), align_pet, cut=cut, log=log.part("PET"), iterations=iterations, smooth=smooth, time_of_flight=time_of_flight)
        if points:
            found["PET"] = fusion.matched(here, fusion.spots(seen.values, seen.places, len(CAPSULES))).round(3).tolist()
        start, beds = began(scans["PET"]), seen.about["beds"]
        series.append(dicom.Series("PT", seen.values, seen.places, "PET, F-18", start, sum(b["seconds"] for b in beds), more={"beds": len(beds), "scatter": seen.about["scatter_share"]}))
    if "SPECT" in folders:
        part = log.part("SPECT")
        together = fusion.make(folders["CT"], folders["SPECT"], align_spect, points=points, log=part)
        shift, glow = fusion.way(folders["SPECT"], align_spect, part), scanfile.load_image(folders["SPECT"])
        facts["spect_shift_mm"] = [round(v, 3) for v in shift]
        if points:
            found["SPECT"] = _in_ct(np.array(together["spect_points_mm"]), shift)
        here_ = tuple(p - s for p, s in zip(glow.places, shift))
        said = part.reported()
        series.append(dicom.Series("NM", glow.values, here_, "SPECT, Tc-99m", began(scans["SPECT"]), float(said.end.max() - said.start.min())))
    now = time.localtime()
    study = dicom.Study(row["sha256"], "capsules" if points else str(_subject(scans)), "CT, PET and SPECT of one patient", day or time.strftime("%Y%m%d", now),
                        seconds if seconds is not None else now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec)
    files = dicom.save(folder / "dicom", study, series)
    facts |= {"points_mm": found, "dicom_files": len(files), "covered_mm": [float(image.x[0]), float(image.x[-1])]}
    at = _place(series, cut, found)
    facts["cut_mm"] = [round(float(v), 2) for v in at]
    scanfile.write_json(folder / "study.json", facts)
    (folder / "fused.png").write_bytes(pictures.png(overview(series, at, facts)))
    return facts


def _hash(folder: Path) -> str:
    import hashlib
    whole = hashlib.sha256()
    for row in BlockReader(folder, "raw").rows:
        whole.update(row["sha256"].encode())
    return whole.hexdigest()


def _subject(scans: Mapping[str, Any]) -> str:
    return next((scan[key]["name"] for scan in scans.values() for key in ("subject", "phantom") if isinstance(scan.get(key), Mapping)), "body")


# -- pictures -----------------------------------------------------------------------------------------------------------------------------------
def _place(series: Sequence[dicom.Series], cut: Sequence[float] | None, found: Mapping[str, Any]) -> Sequence[float]:
    if cut is not None:
        return cut
    if found:
        return found["CT"][0]
    one = next((s for s in series if s.kind == "PT"), series[-1])
    edge = 6 if len(one.values) > 24 else 0                      # the ends of a PET have few counts
    inner = one.values[edge:len(one.values) - edge]
    k = np.unravel_index(int(np.argmax(inner)), inner.shape)
    return [float(p[i + (edge if n == 0 else 0)]) for n, (p, i) in enumerate(zip(one.places, k))]


def sample(one: dicom.Series, cut: Sequence[np.ndarray], outside: float) -> np.ndarray:
    grid = np.meshgrid(*[(np.asarray(c) - p[0]) / (p[1] - p[0]) for c, p in zip(cut, one.places)], indexing="ij")
    return map_coordinates(one.values.astype(np.float32), grid, order=1, mode="constant", cval=outside)


def overview(series: Sequence[dicom.Series], at: Sequence[float], facts: Mapping[str, Any], width: int = 960, pixel: float = 1.5) -> np.ndarray:
    """Three cuts through one place of the CT's frame; a row for each of PET and SPECT, in colour over the CT."""
    by = {s.kind: s for s in series}
    x = by["CT"].places[0]
    fine = [np.arange(x[0], x[-1], pixel), np.arange(-215, 215.1, pixel), np.arange(-165, 135.1, pixel)]
    rows = []
    for kind, name in (("PT", "PET"), ("NM", "SPECT")):
        if kind not in by:
            continue
        one, tiles = by[kind], []
        edge = 6 if kind == "PT" and len(one.values) > 24 else 0
        inside = (one.places[0] >= x[0]) & (one.places[0] <= x[-1])
        inside[:edge] = False
        inside[len(inside) - edge:] = False
        shown = one.values[inside] if inside.any() else one.values
        top = float(np.quantile(shown, 0.9998)) or 1.0
        for title, axis in (("across (seen from the feet)", 0), ("front", 2), ("side", 1)):
            cut = [np.array([at[k]]) if k == axis else fine[k] for k in range(3)]
            base = ctfile.grey(sample(by["CT"], cut, -1000.0).squeeze(axis), "soft tissue").astype(float)
            glow = np.maximum(sample(one, cut, 0.0).squeeze(axis), 0)
            warm = np.clip(glow / top, 0, 1)[..., None]
            both = np.clip(base * (1 - 0.75 * np.sqrt(warm)) + pictures.colours(glow, top) * 0.75 * np.sqrt(warm), 0, 255).astype(np.uint8)
            tiles.append((f"{name}, {title}", both.transpose(1, 0, 2)[::-1, ::-1] if axis == 0 else both[::-1, ::-1]))
        rows.append(pictures.sheet(tiles, width, f"{name} in colour over the CT ({facts['kv']:.0f} kV); white is {top / 1000:.0f} kBq/ml; cuts at {at[0]:.0f}, {at[1]:.0f}, {at[2]:.0f} mm", (50 / pixel, "50 mm")))
    return np.concatenate(rows) if rows else ctfile.overview(CtImage(by["CT"].values, *by["CT"].places, {"kv": facts["kv"]}))      # type: ignore[arg-type]


# -- for the viewer ------------------------------------------------------------------------------------------------------------------------------
def volumes(folder: Path) -> bytes:
    """The images as the DICOM files have them: a length (32 bits), a JSON text, and for each series 16-bit numbers [x, y, z]. value = number * slope + intercept."""
    folder, head, data = Path(folder), [], []
    for home in sorted((folder / "dicom").iterdir()):
        values, places = dicom.volume(home, word=False)      # the viewer writes the word itself
        low, high = float(values.min()), float(values.max())
        slope, zero = (1.0, 0.0) if home.name == "CT" else ((high - low) / 65000 or 1.0, low + 32500 * (high - low) / 65000)
        data.append(np.rint((values - zero) / slope).astype("<i2").tobytes())
        head.append({"kind": home.name, "unit": "HU" if home.name == "CT" else "kBq/ml", "shape": list(values.shape), "first": [float(p[0]) for p in places], "step": [float(p[1] - p[0]) for p in places],
                     "slope": slope if home.name == "CT" else slope / 1000, "intercept": zero if home.name == "CT" else zero / 1000, "top": high if home.name == "CT" else float(np.quantile(values, 0.9998)) / 1000})
    facts = json.loads((folder / "study.json").read_text(encoding="utf-8"))
    text = json.dumps({"series": head, "at": facts["cut_mm"], "points": facts["points_mm"], "note": pictures.NOTE, "folder": str(folder)}).encode()
    text += b" " * (-len(text) % 4)
    return b"".join([struct.pack("<I", len(text)), text, *data])


def packed(folder: Path) -> bytes:
    """All DICOM files of a study as a .zip."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as file:
        for path in sorted((Path(folder) / "dicom").rglob("*.dcm")):
            file.write(path, path.relative_to(folder))
    return out.getvalue()


# -- for tests and the engineer ------------------------------------------------------------------------------------------------------------------
def truth(folder: Path) -> dict[str, list[float]]:
    """mm along x, y, z that the PET and the SPECT lie off the CT, from the TRUE columns of the study's log. No scanner has it, no image is made from it."""
    folder = Path(folder)
    facts, log = json.loads((folder / "study.json").read_text(encoding="utf-8")), StudyLog.load(folder)
    ct, out = log.part("CT").rows, {}
    for plane in facts["planes"][1:]:
        rows, scan = log.part(plane).rows, scanfile.about(Path(facts["scans"][plane]))
        weights = rows["seconds"] if plane == "PET" else None
        true, said = ([float(np.average(rows[f"{side}_{name}"], weights=weights)) for name in ("travel", "side", "lift")] for side in ("true", "said"))
        true[0] += float((ct["true_travel"] - ct["said_travel"]).mean())      # the CT's image has its slices where the table was said to be
        true[2] += (scan["place_ct"] - scan["level"] if plane == "PET" else 0.0) - float(ct["true_lift"].mean())
        out[plane] = [round(s + a - t, 3) for s, a, t in zip(said, facts["align_mm"][plane], true)]
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="embeddyn study", description="The images of one patient in a simulated CT, PET and SPECT, in one frame, and their DICOM files.")
    parser.add_argument("folder", type=Path, help="where the study goes")
    parser.add_argument("--ct", type=Path, required=True, help="folder of the CT scan")
    parser.add_argument("--pet", type=Path, help="folder of the PET scan")
    parser.add_argument("--spect", type=Path, help="folder of the SPECT scan")
    for plane in ("pet", "spect"):
        parser.add_argument(f"--align-{plane}", type=float, nargs=3, default=ZERO, metavar=("X", "Y", "Z"), help="mm, its alignment table")
    parser.add_argument("--capsules", dest="points", action="store_true", help="three capsules lie on the table: find them in all images")
    parser.add_argument("--cut", type=float, nargs=3, metavar=("X", "Y", "Z"), help="mm, the place that the picture goes through")
    parser.add_argument("--iterations", type=int, default=4, help="of the PET")
    parser.add_argument("--day", default="", help="YYYYMMDD, for the DICOM files")
    parser.add_argument("--seconds", type=float, help="of that day, at which the run began")
    given = vars(parser.parse_args(argv))
    print(json.dumps(make(given.pop("folder"), **given)))
    return 0


def start(folder: Path, scans: Mapping[str, Path], align_pet: Sequence[float], align_spect: Sequence[float], more: Sequence[str]) -> subprocess.Popen[str]:
    """:func:`make` in a process of its own."""
    root = str(Path(__file__).resolve().parents[3])
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONPATH": os.pathsep.join(filter(None, (root, os.environ.get("PYTHONPATH"))))}
    flags = [part for plane, place in scans.items() for part in (f"--{plane.lower()}", str(place))]
    return subprocess.Popen([sys.executable, "-m", __name__, str(folder), *flags, "--align-pet", *(f"{a:.6f}" for a in align_pet), "--align-spect", *(f"{a:.6f}" for a in align_spect), *more], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)


class StudyComputer(Engine):
    """The computer of the console. It hears from the three scanners when a scan is finished. When the coordinator asks (``order``: a new number), it makes the study from what was scanned since the last CT,
    and tells that it is ready, with the places of the capsules when these were scanned. The run waits for the images, so it is the same each time."""
    inputs = ("order", "calibrate", *(f"align_{plane}_{axis}" for plane in ("pet", "spect") for axis in "xyz"))
    outputs = ("ready", "failed", *(f"{plane}{n}{axis}" for plane in ("ct", "pet", "spect") for n in range(1, 4) for axis in "xyz"))
    units = {name: "mm" for name in (*inputs[2:], *outputs[2:])}
    event_inputs = ("ct", "pet", "spect")
    event_outputs = text_outputs = ("fused", "study")
    readable_after = True                                        # `shape` reads files: it works after the run too

    def __init__(self, name: str = "study", cut: str = "", iterations: int = 4) -> None:
        """``cut``: "x y z", mm in the CT, the place that the pictures go through; without it the brightest of the PET."""
        self.name = re.sub(r"[^\w-]+", "-", str(name)).strip("-") or "study"
        self.more = ["--iterations", str(int(iterations)), *(["--cut", *(str(float(v)) for v in str(cut).split())] if cut else [])]
        self.given = dict.fromkeys(self.outputs, 0.0)
        self.finished: dict[str, Path] = {}
        self.orders = self.made = self.frames = 0
        self.root: Path | None = None
        self.last: Path | None = None
        self.shown: dict[str, np.ndarray] = {}
        self.events: list[tuple[float, str, Any]] = []
        self.began = time.localtime()

    def receive(self, now: float, port: str, payload: Any) -> None:
        if isinstance(payload, Mapping) and payload.get("finished"):
            if port == "ct":
                self.finished.clear()                            # a new patient, or the same again
            if payload.get("complete"):
                self.finished[port.upper()] = Path(payload["folder"])

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        if int(values["order"]) != self.orders:
            self.orders = int(values["order"])
            self._make(until, values)
        return self.given

    def _make(self, now: float, values: Mapping[str, float]) -> None:
        if self.root is None:
            wanted = scans_folder() / f"{self.name}-{time.strftime('%Y%m%d-%H%M%S')}"
            self.root = next(p for p in (wanted, *(wanted.with_name(f"{wanted.name}-{n}") for n in range(2, 1000))) if not p.exists())
        self.made += 1
        folder, points, why = self.root / f"study-{self.made}", values["calibrate"] > 0.5, ""
        if "CT" not in self.finished:
            why = "there is no finished CT"
        else:
            b = self.began
            more = [*self.more, "--day", time.strftime("%Y%m%d", b), "--seconds", str(b.tm_hour * 3600 + b.tm_min * 60 + b.tm_sec), *(["--capsules"] if points else [])]
            tables = ([values[f"align_{plane}_{axis}"] for axis in "xyz"] for plane in ("pet", "spect"))
            process = start(folder, self.finished, *tables, more)
            try:
                _, said = process.communicate(timeout=1800)
            except BaseException as error:                       # also when the run is ended meanwhile: no process stays behind
                process.kill()
                process.communicate()
                if not isinstance(error, subprocess.TimeoutExpired):
                    raise
                said = "it took more than 1800 s"
            if process.returncode:
                why = ((said or "").strip().splitlines() or ["the process ended"])[-1]
        if why:
            self._show(now, "fused", pictures.sheet([("no image", np.zeros((160, 480, 3), np.uint8))], 960, why[:150]), folder=str(folder), why=why)
        else:
            from PIL import Image as Picture
            self._show(now, "fused", np.asarray(Picture.open(folder / "fused.png").convert("RGB")), folder=str(folder), why="")
            facts = json.loads((folder / "study.json").read_text(encoding="utf-8"))
            for plane, places in facts["points_mm"].items():
                for n, at in enumerate(places, 1):
                    self.given |= {f"{plane.lower()}{n}{axis}": float(v) for axis, v in zip("xyz", at)}
            self.last = folder
            self.events.append((now, "study", {"frame": self.made, "folder": str(folder), "planes": facts["planes"], "dicom_files": facts["dicom_files"]}))
        self.given["failed"] = float(bool(why))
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

    track = depth

    def shape(self, port: str, view: str = "") -> bytes | None:
        """For the Lab's scan viewer: the images of the last study, or with ``view`` dicom its files as a .zip."""
        if port != "study" or self.last is None:
            return None
        return packed(self.last) if view == "dicom" else volumes(self.last)

    def pop_events(self) -> list[tuple[float, str, Any]]:
        out, self.events = self.events, []
        return out


if __name__ == "__main__":
    raise SystemExit(main())
