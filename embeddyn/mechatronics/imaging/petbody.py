"""What lies in the PET, and the CT that tells how much it weakens the photons.

A subject is described once: the solids of ctbody.py weaken the X-rays of the tube and, with their attenuation at 511 keV, the photons of the PET; on them lie the places with F-18. The map
for the reconstruction does not come from the subject. It comes from the image of a CT scan of it: :func:`calculate` makes one with the detector, noise and hardening of ctdetector.py, but
with an ideal gantry; the controllers of that scanner are in the example ct-scan. It takes some minutes, so the example pet-scan has the finished ones as files::

    python -m embeddyn.mechatronics.imaging.petbody chest map.npz
"""
from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from scipy.ndimage import map_coordinates, uniform_filter

from . import ctbody
from .ctbody import Body, Solid
from .fusion import CURVES, MATERIALS
from .petring import attenuation
from .phantoms import Phantom, Shape

# NEMA NU 2 image quality: (diameter of the sphere, angle in degrees); they lie 57.2 mm from the middle, in the plane x 0
SPHERES = ((10.0, 60.0), (13.0, 0.0), (17.0, 300.0), (22.0, 240.0), (28.0, 180.0), (37.0, 120.0))
AROUND = 57.2
BARREL = 5e3                                                     # Bq/ml
CAPSULE = 1e6                                                    # Bq in each capsule


@dataclass(frozen=True)
class Subject:
    name: str
    body: Body                                                   # for the CT
    phantom: Phantom                                             # for the PET


def sphere(angle: float) -> tuple[float, float, float]:
    return 0.0, AROUND * math.cos(math.radians(angle)), AROUND * math.sin(math.radians(angle))


def _weakening(body: Body) -> tuple[Shape, ...]:
    return tuple(Shape(s.kind, s.center, s.size, s.material, None, s.inner, s.turn, weakens=attenuation(s.material)) for s in body.solids)


def _glow(kind: str, center: tuple[float, float, float], size: tuple[float, float, float], activity: float, inner: float = 0.0) -> Shape:
    return Shape(kind, center, size, "", activity, inner)


def _table() -> tuple[Solid, Solid]:
    return Solid("box", (0, 0, -132), (900, 215, 18), "carbon"), Solid("box", (0, 0, -132), (900, 213, 16), "foam")


def quality(activity: float = 5.3e3, contrast: float = 4.0, cold: int = 2) -> Subject:
    """The image quality phantom of NEMA NU 2: a trunk of water, a lung in its middle, six spheres; the `cold` largest without tracer, the others with `contrast` times as much as the rest. Its
    outline is an ellipse here, and the walls of the spheres are left out."""
    balls = tuple(Solid("ellipsoid", sphere(a), (d / 2,) * 3, "water") for d, a in SPHERES)
    body = Body("quality", (*_table(), Solid("cylinder", (0, 0, 0), (93, 150, 115), "plastic"), Solid("cylinder", (0, 0, 0), (90, 147, 112), "water"), Solid("cylinder", (0, 0, 0), (90, 25, 25), "lung"),
                            *balls), "a trunk of water with a lung and six spheres of 10 to 37 mm")
    much = [0.0 if n >= len(SPHERES) - cold else contrast * activity for n in range(len(SPHERES))]
    glow = (_glow("cylinder", (0, 0, 0), (90, 147, 112), activity), _glow("cylinder", (0, 0, 0), (90, 25, 25), 0.0), *(_glow("ellipsoid", sphere(a), (d / 2,) * 3, m) for (d, a), m in zip(SPHERES, much)))
    return Subject("quality", body, Phantom("quality", (*_weakening(body), *glow), about=body.about, spheres=tuple((f"{d:g} mm", sphere(a), d / 2) for d, a in SPHERES)))


def barrel(activity: float = BARREL) -> Subject:
    body = ctbody.barrel()
    return Subject("barrel", body, Phantom("barrel", (*_weakening(body), _glow("cylinder", (0, 0, 0), (93, 105, 105), activity)), about=body.about))


def point(activity: float = 2e6, y: float = 10.0, z: float = 0.0, x: float = 0.0) -> Subject:
    """A small source in air, for the resolution."""
    return Subject("point", Body("point", (Solid("ellipsoid", (x, y, z), (1, 1, 1), "water"),), "a small source in air"), Phantom("point", points=(((x, y, z), activity),), about="a small source in air"))


def capsules(activity: float = CAPSULE) -> Subject:
    """The three capsules of the alignment, here with F-18; the 511 keV that their titanium takes are left out."""
    body = ctbody.capsules()
    return Subject("capsules", body, Phantom("capsules", points=tuple((at, activity) for at in ctbody.CAPSULES), about=body.about))


def chest(activity: float = 1.0) -> Subject:
    """The drawn patient an hour after F-18 FDG. The heart muscle, the liver and the marrow take some, and so does the nodule of 8 mm in the left lung. Drawn, not measured."""
    body, k = ctbody.chest(), 1e3 * activity
    glow = (
        _glow("ellipsoid", (0, 0, 0), (440, 158, 98), 2.2 * k), _glow("ellipsoid", (90, 78, 8), (115, 58, 72), 0.8 * k), _glow("ellipsoid", (90, -78, 8), (115, 58, 72), 0.8 * k),
        _glow("ellipsoid", (-75, 62, 14), (62, 82, 62), 6 * k), _glow("ellipsoid", (-88, -88, -30), (42, 26, 30), 5 * k), _glow("ellipsoid", (55, -42, 26), (46, 38, 38), 4 * k),
        _glow("shell", (55, -42, 26), (46, 38, 38), 22 * k, 0.72), _glow("cylinder", (40, -26, -44), (300, 12, 12), 4 * k), _glow("cylinder", (0, 0, -72), (300, 13, 13), 5 * k),
        _glow("ellipsoid", (62, -112, 6), (4, 4, 4), 45 * k))
    return Subject("chest", body, Phantom("chest", (*_weakening(body), *glow), about="a drawn chest an hour after F-18 FDG, with a nodule of 8 mm", spheres=(("nodule", (62.0, -112.0, 6.0), 4.0),)))


KINDS = {"chest": chest, "capsules": capsules, "quality": quality, "barrel": barrel, "point": point}


@lru_cache(maxsize=8)
def _make(name: str, settings: tuple[tuple[str, Any], ...]) -> Subject:
    return KINDS[name](**dict(settings))


def make(name: str, **settings: Any) -> Subject:
    if name not in KINDS:
        raise ValueError(f"no subject {name!r}: {', '.join(KINDS)}")
    return _make(name, tuple(sorted(settings.items())))


# -- the map from the CT ------------------------------------------------------------------------------------------------------------------------
@dataclass
class CtMap:
    """A CT image on cells of 4 mm, HU, in the frame of the CT."""
    hu: np.ndarray
    corner: np.ndarray                                           # mm, the middle of the first cell
    cell: float
    kv: float
    about: str = ""

    def at(self, places: Sequence[np.ndarray], values: np.ndarray, outside: float, moved: Sequence[float] = (0, 0, 0)) -> np.ndarray:
        """`values` on these cells, at the places (x, y, z). Beyond the ends the last slice goes on; the body does too."""
        at = [(np.asarray(p, float) - m - c) / self.cell for p, c, m in zip(places, self.corner, moved)]
        at[0] = np.clip(at[0], 0, len(values) - 1)
        return map_coordinates(values, np.meshgrid(*at, indexing="ij"), order=1, mode="constant", cval=outside).astype(np.float32)

    def attenuation(self, places: Sequence[np.ndarray], moved: Sequence[float] = (0, 0, 0), kv: float | None = None) -> np.ndarray:
        """1/mm at 511 keV. ``moved``: the map lies that far off, mm; ``kv``: take the image for one of this voltage."""
        return self.at(places, to_attenuation(self.hu, kv or self.kv), 0.0, moved)

    def save(self, path: Path) -> None:
        np.savez_compressed(path, hu=np.rint(self.hu).astype(np.int16), corner=self.corner, cell=self.cell, kv=self.kv, about=self.about)

    @classmethod
    def load(cls, path: Path) -> "CtMap":
        with np.load(path, allow_pickle=False) as data:
            return cls(data["hu"].astype(np.float32), data["corner"], float(data["cell"]), float(data["kv"]), str(data["about"]))


def to_attenuation(hu: np.ndarray, kv: float) -> np.ndarray:
    """1/mm at 511 keV, by the same service scan of known rods as for the SPECT (fusion.py)."""
    known = np.array(sorted(CURVES), float)
    if not known[0] <= kv <= known[-1]:
        raise ValueError(f"no table of attenuation for {kv:g} kV: it goes from {known[0]:g} to {known[-1]:g} kV")
    numbers = [float(np.interp(kv, known, [CURVES[int(k)][n] for k in known])) for n in range(len(MATERIALS))]
    values = [attenuation(m) for m in MATERIALS]
    steep = (values[-1] - values[-2]) / (numbers[-1] - numbers[-2])
    return np.interp(hu, [-1000.0, *numbers, numbers[-1] + 3000.0], [0.0, *values, values[-1] + steep * 3000.0]).astype(np.float32)


def _views(name: str, first: int, last: int, count: int, middle: float, feed: float, kv: float) -> tuple[np.ndarray, np.ndarray]:
    from .ctdetector import Ct, Detector, Pose, pack
    ct = Ct()
    detector, body, step, raw, reference = Detector(ct, 1), make(name).body, 0.5 / ct.views, [], []
    detector.glowing = None
    for k in range(first, last):
        rng = np.random.default_rng([1, k, round(middle) + 10000])
        pose = Pose((k + 0.5) * 360 / ct.views % 360, middle + (k - (count - 1) / 2) * feed / ct.views, kv, 100 * step, step, 360 / ct.views)
        raw.append(pack(detector.count(*detector.signal(body, pose, (1, 1, 1)), step, rng)))
        reference.append(detector.reference(pose, rng))
    return np.stack(raw), np.array(reference)


def _piece(name: str, middle: float, length: float, kv: float, workers: int) -> Any:
    """The image of a helix over `length` mm about `middle`."""
    import tempfile

    from . import ctfile, workers as processes
    from .blocks import BlockWriter
    from .ctdetector import Ct, Detector
    from .ctimage import service
    ct = Ct()
    feed = 1.375 * ct.rows * ct.row
    count = int((length + 12) / feed * ct.views) + ct.views // 2 + ct.views // 5
    cuts = list(range(0, count, 100)) + [count]
    with tempfile.TemporaryDirectory(prefix="pet-ct-") as folder_:
        folder = Path(folder_)
        ctfile.save_table(folder, service(ct, Detector(ct, 1), kv, 1))
        raw, log = BlockWriter(folder, "raw"), ctfile.ViewLog()
        k, step, n = 0, 0.5 / ct.views, len(cuts) - 1
        with processes.pool(workers or processes.spare(0.5)) as pool:
            for views, reference in pool.map(_views, [name] * n, cuts[:-1], cuts[1:], [count] * n, [middle] * n, [feed] * n, [kv] * n):
                raw.append(views)
                for one in reference:
                    angle, travel = (k + 0.5) * 360 / ct.views % 360, middle + (k - (count - 1) / 2) * feed / ct.views
                    log.add(scan=1, number=k + 1, view=k % ct.views, time=k * step, marks=1, reference=one, true_angle=angle, said_angle=angle, true_travel=travel, said_travel=travel, true_kv=kv,
                            said_kv=kv, true_mas=100 * step, said_mas=100 * step, true_side=0, said_side=0, true_lift=0, said_lift=0)
                    k += 1
        raw.close()
        log.save(folder)
        ctfile.write_json(folder / "scan.json", ctfile.scan_json(ct, name=name, kv=kv, complete=True))
        return ctfile.make_image(folder, size=460.0, pixels=230, thick=2.0, workers=workers, x_from=middle - length / 2 + 0.5, x_to=middle + length / 2 - 0.5)


def calculate(name: str, length: float = 280.0, kv: float = 120.0, workers: int = 0, piece: float = 72.0) -> CtMap:
    """The image of a helix over `length` mm with 100 mA, on cells of 4 mm. It is made in pieces, because a long scan does not fit into the memory; light that stays in the detector from view to view is
    left out, because the views are calculated side by side."""
    count = max(1, math.ceil(length / piece))
    fine = []
    for n in range(count):
        image = _piece(name, (n - (count - 1) / 2) * piece, piece, kv, workers)
        if len(image.x) != round(piece / 2):
            raise ValueError(f"a piece of {piece:g} mm gave {len(image.x)} slices")
        fine.append(uniform_filter(image.values, 2, mode="nearest")[1::2, 1::2, 1::2])                      # the mean of eight pixels of 2 mm
        if n == 0:
            corner = np.array([(axis[0] + axis[1]) / 2 for axis in (image.x, image.y, image.z)])
    return CtMap(np.concatenate(fine), corner, 4.0, kv, f"calculated CT of {make(name).body.about}: {count * piece:g} mm, {kv:g} kV, 100 mA, ideal gantry")


def main(argv: Sequence[str] | None = None) -> int:
    given = list(sys.argv[1:] if argv is None else argv)
    if len(given) not in (2, 3) or given[0] not in KINDS:
        print(f"python -m embeddyn.mechatronics.imaging.petbody <{'|'.join(KINDS)}> <file.npz> [length in mm]")
        return 2
    calculate(given[0], *(float(v) for v in given[2:])).save(Path(given[1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
