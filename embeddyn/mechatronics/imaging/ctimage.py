"""From the CT's raw data and what the scanner reported to an image in Hounsfield units.

First the numbers become lengths of water: dark value off, divided by the air scan, by the cell that watches the tube, logarithm, and
the hardening of the beam in water taken out. The two tables come from service scans with the same detector, not from its truth.

Then one method for a single row, for a turn at rest and for a helix: the fan's rays are sorted into parallel views, filtered (each ray at
its own place, so that the quarter shift of the detector works), and each voxel takes from every view that saw it the row that points
at it. Views that look along the same line, from both sides and from several turns, share one vote, weighted down at the edge of the
detector. It is the weighted filtered back projection of Stierstorfer et al., Phys. Med. Biol. 49 (2004) 2209, written anew.
It takes the cone into account at every voxel, but filters along the rows only: good for 16 rows, not for 320.
"""
from __future__ import annotations

import math
import tempfile
from concurrent.futures import as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import workers as processes
from .ctdetector import Ct, Detector, Pose
from .xray import ENERGIES, attenuation, spectrum

# lp/cm: up to where the filter leaves the frequencies as they are, and where it ends
KERNELS = {"smooth": (0.0, 7.0), "standard": (1.0, 9.5), "sharp": (8.5, 17.3)}

TILE = 6000                                                      # pixels worked on at a time


@dataclass(frozen=True)
class Spot:
    """Where the focal spot is, off the middle of the detector's cylinder. Real tubes throw it to and fro from view to view ("flying focal
    spot"), so that the rays of neighbouring views fall between each other."""
    turn: float = 0.0                                            # radians about the axis
    out: float = 0.0                                             # mm farther from the axis
    along: float = 0.0                                           # mm along the axis


@dataclass(frozen=True)
class Fan:
    """The rays from one place of the focal spot, as the image calculation needs them."""
    focus: float                                                 # mm from the axis
    angles: np.ndarray                                           # radians, of each channel against the line to the axis
    wide: np.ndarray                                             # mm between the rays at the axis
    row: float                                                   # mm at the axis
    middle: float                                                # mm at the axis, of the rows' middle against the focal spot
    along: float
    late: float                                                  # views: how much later than the view's number says it is measured

    @classmethod
    def of(cls, ct: Ct, spot: Spot = Spot(), late: float = 0.0) -> "Fan":
        if spot == Spot():
            return cls(ct.focus, ct.fan, ct.focus * np.cos(ct.fan) * ct.pitch, ct.row, 0.0, 0.0, late)
        focus, long = ct.focus + spot.out, ct.detector + spot.out          # long: to the cell in the middle. To one at the side it is a little shorter: 0.01 mm of height
        across = ct.detector * np.sin(ct.fan) + focus * math.sin(spot.turn)
        down = ct.detector * np.cos(ct.fan) - ct.focus + focus * math.cos(spot.turn)
        angles = np.arctan2(across, down) - spot.turn
        return cls(focus, angles, np.gradient(focus * np.sin(angles)), ct.row * ct.detector / ct.focus * focus / long, -spot.along * focus / long, spot.along, late + spot.turn * ct.views / (2 * math.pi))


@dataclass
class Table:
    """The service scans: what the detector gives in the dark and in air, and the water correction, for one voltage."""
    kv: float
    dark: np.ndarray                                             # [row, channel]
    air: np.ndarray                                              # per unit of the reference
    water: np.ndarray                                            # [channel, power]: mm of water = sum c[n] p^(n + 1)
    bad: tuple[int, ...] = ()                                    # channels that the service found to be dead


def service(ct: Ct, detector: Detector, kv: float, seed: int = 1, views: int = 400) -> Table:
    """Dark and air scans with the detector as it is now, as before the first patient of the day."""
    rng, pose = np.random.default_rng([seed, 77, round(kv)]), Pose(0, 0, kv, 0.05)
    kept, detector.glowing, detector.watching = detector.glowing, None, []
    dark = np.mean([detector.count(np.zeros((ct.rows, ct.channels), np.float32), np.zeros((ct.rows, ct.channels), np.float32), pose.seconds, rng) for _ in range(views)], 0)
    mean, variance = detector.signal(None, pose)
    # the scintillator glows as brightly as it can before the scan begins
    detector.glowing = [part * mean * math.exp(-pose.seconds / tau) / (1 - math.exp(-pose.seconds / tau)) for part, tau in ct.glow]
    air = np.zeros_like(dark)
    for _ in range(views):
        air += (detector.count(mean, variance, pose.seconds, rng) - dark) / detector.reference(pose, rng)
    detector.glowing, detector.watching = kept, []
    return Table(kv, dark.astype(np.float32), (air / views).astype(np.float32), water_curve(ct, kv))


def water_curve(ct: Ct, kv: float, power: int = 5) -> np.ndarray:
    long = np.linspace(0, 500, 101)
    weight = ENERGIES * spectrum(kv)[None] * ct.seen
    p = -np.log(weight @ np.exp(-attenuation("water")[:, None] * long[None]) / weight.sum(1, keepdims=True))
    out = np.empty((ct.channels, power))
    for channel in range(ct.channels):
        terms = p[channel, 1:, None] ** np.arange(1, power + 1)
        # equal error in 1/m at all lengths
        out[channel] = np.linalg.lstsq(terms / long[1:, None], np.ones(100), rcond=None)[0]
    return out.astype(np.float32)


def lengths(counts: np.ndarray, reference: np.ndarray, table: Table) -> np.ndarray:
    """mm of water from the converters' numbers [view, row, channel]."""
    signal = (counts - table.dark) / table.air / np.maximum(reference, 1e-9)[:, None, None].astype(np.float32)
    p = -np.log(np.maximum(signal, 1e-6))
    out = np.zeros_like(p)
    for n in range(table.water.shape[1] - 1, -1, -1):
        out = (out + table.water[:, n]) * p
    for channel in table.bad:                                    # known to be dead: from its neighbours
        good = [c for c in (channel - 1, channel + 1) if 0 <= c < out.shape[2] and c not in table.bad]
        if good:
            out[:, :, channel] = out[:, :, good].mean(2)
    return out


def bridge(p: np.ndarray, lost: np.ndarray, most: int = 12) -> np.ndarray:
    """Views without X-rays (the tube has arced): a line between the last good and the next good one. At most `most` in a row."""
    lost = np.asarray(lost, bool)
    if not lost.any():
        return p
    good = np.flatnonzero(~lost)
    if not len(good):
        raise ValueError("no view has any X-rays")
    p = p.copy()
    for view in np.flatnonzero(lost):
        after = int(np.searchsorted(good, view))
        a, b = good[max(after - 1, 0)], good[min(after, len(good) - 1)]
        if b - a - 1 > most:
            raise ValueError(f"{b - a - 1} views in a row have no X-rays: too many to bridge")
        part = (view - a) / (b - a) if b > a else 0.0
        p[view] = (1 - part) * p[a] + part * p[b]
    return p


@dataclass
class CtImage:
    values: np.ndarray                                           # HU, [x, y, z]
    x: np.ndarray                                                # mm: the slices
    y: np.ndarray
    z: np.ndarray
    about: dict[str, Any] = field(default_factory=dict)

    @property
    def pixel(self) -> float:
        return float(self.y[1] - self.y[0])


def _ramp(kernel: str | tuple[float, float]) -> Callable[[np.ndarray], np.ndarray]:
    flat, end = (v / 10 for v in (KERNELS[kernel] if isinstance(kernel, str) else kernel))                                    # 1/mm
    count = 1500
    f = (np.arange(count) + 0.5) / count * end
    keep = np.where(f <= flat, 1.0, np.cos(np.pi / 2 * np.clip((f - flat) / (end - flat), 0, 1)) ** 2)
    away = np.concatenate([np.arange(0, 20, 0.005), np.linspace(20, 600, 20001)])
    corner = (end / count) ** 2 / 12                              # what the sum has too much, because the ramp starts with a corner
    table = np.concatenate([2 * (np.cos(2 * np.pi * part[:, None] * f[None]) @ (f * keep)) * (end / count) - corner for part in np.array_split(away, 60)])
    return lambda t: np.interp(np.abs(t), away, table)


def _plan(ct: Ct, size: float, pixels: int, middle: tuple[float, float], kernel: str | tuple[float, float], only: np.ndarray | None, fans: tuple[Fan, ...] = ()) -> dict[str, Any]:
    """What is the same for all views: the pixels, the filter from the rays' own places to an even grid, the sorting into parallel views."""
    fans = fans or (Fan.of(ct),)
    end, most = (KERNELS[kernel] if isinstance(kernel, str) else kernel)[1], 10 / (ct.focus * ct.pitch)      # with the quarter shift: twice what one view sees
    if end > most * 1.001:
        raise ValueError(f"filter {kernel} goes up to {end:g} lp/cm, but channels {ct.focus * ct.pitch:.2f} mm wide see only {most:.1f}: the image would be wrong")
    pixel = size / pixels
    y, z = (m + (np.arange(pixels) - (pixels - 1) / 2) * pixel for m in middle)
    gy, gz = np.meshgrid(y, z, indexing="ij")
    limit = min(fan.focus * math.sin(min(-fan.angles[0], fan.angles[-1]) * 0.995) for fan in fans) if len(fans) > 1 else ct.focus * math.sin(ct.fan[-1] * 0.995)
    inside = ((gy - middle[0]) ** 2 + (gz - middle[1]) ** 2 <= (size / 2) ** 2) & (gy ** 2 + gz ** 2 <= limit ** 2)
    used = inside if only is None else inside & only
    far = min(float(np.hypot(*middle)) + size / 2 + 2 * pixel, limit)
    fine = min(ct.focus * ct.pitch, pixel) / 8                    # so fine that a pixel may take the nearest place
    grid = np.arange(-math.ceil(far / fine), math.ceil(far / fine) + 1) * fine
    ramp, looks = _ramp(kernel), []
    for fan in fans:
        filter_ = ramp(grid[:, None] - fan.focus * np.sin(fan.angles)[None]) * fan.wide[None]
        back = fan.angles * ct.views / (2 * math.pi) + fan.late  # views between a ray and the parallel view it belongs to
        base = np.floor(-back)
        part = -back - base
        keys = np.stack([-0.5 * part + part ** 2 - 0.5 * part ** 3, 1 - 2.5 * part ** 2 + 1.5 * part ** 3, 0.5 * part + 2 * part ** 2 - 1.5 * part ** 3, -0.5 * part ** 2 + 0.5 * part ** 3])
        looks.append({"fan": fan, "filter": filter_.astype(np.float32), "base": base.astype(int), "keys": keys.astype(np.float32)})
    return {"y": y, "z": z, "inside": inside, "used": used, "gy": gy[used].astype(np.float32), "gz": gz[used].astype(np.float32), "fine": fine, "looks": looks,
            "margin": int(math.ceil(max(float(np.abs(fan.angles).max()) * ct.views / (2 * math.pi) + abs(fan.late) for fan in fans))) + 1}


def _turns(lines: np.ndarray, p: np.ndarray, first: float, travel: np.ndarray, ct: Ct, slices: np.ndarray, plan: dict[str, Any], edge: float) -> np.ndarray:
    """The part of the image, [slice, pixel], of all views that look along these lines of the half turn."""
    margin, half, step, looks = plan["margin"], ct.views // 2, 2 * math.pi / ct.views, plan["looks"]
    channels, grid = np.arange(ct.channels), len(looks[0]["filter"])
    out = np.zeros((len(slices), len(plan["gy"])), np.float32)
    for m in lines:
        turn, seen = math.radians(first) + m * step, []
        for n_look, look in enumerate(looks):                    # the focal spot's places take turns
            mine, way, fan = p[n_look::len(looks)], travel[n_look::len(looks)], look["fan"]
            views = len(mine)
            flat_cone = (1 / np.sqrt(1 + (((np.arange(ct.rows) - (ct.rows - 1) / 2) * fan.row + fan.middle) / fan.focus) ** 2)).astype(np.float32)[:, None]
            for k in range(-((margin + m) // half), (views - 1 + margin - m) // half + 1):
                view = m + k * half
                at = view + look["base"][None, :] + np.arange(-1, 3)[:, None]
                if ((at[1] >= 0) & (at[2] <= views - 1)).any():
                    at = np.clip(at, 0, views - 1)
                    ray = sum(look["keys"][n][:, None] * mine[at[n], :, channels] for n in range(4)).T * flat_cone       # [row, channel]
                    seen.append((view, 1.0 if k % 2 == 0 else -1.0, (ray @ look["filter"].T).ravel().astype(np.float32, copy=False), fan, way))      # [row, grid]
        for start in range(0, len(plan["gy"]), TILE):            # a tile fits the processor's cache: several times faster
            tile = slice(start, start + TILE)
            gy, gz = plan["gy"][tile], plan["gz"][tile]
            # of each pixel: its place on the detector; along the ray, from the axis away from the tube
            _tile(out[:, tile], gy * math.cos(turn) + gz * math.sin(turn), gy * math.sin(turn) - gz * math.cos(turn), seen, ct, slices, plan["fine"], grid, edge)
    return out


def _tile(out: np.ndarray, across: np.ndarray, deep: np.ndarray, seen: list[tuple[int, float, np.ndarray, Fan, np.ndarray]], ct: Ct, slices: np.ndarray, fine: float, grid: int, edge: float) -> None:
    """The innermost loop. It writes into the same few arrays again and again: making new ones takes five times as long as the sums."""
    reach, step = 1.6, 2 * math.pi / ct.views
    above, below = np.zeros_like(out), np.zeros_like(out)
    high, away, share, spare, one, two = np.empty((6, len(across)), np.float32)
    here, near_by = np.empty(len(across), np.intp), np.empty(len(across), bool)
    for view, sign, flat, fan, travel in seen:
        t, views, tall = sign * across, len(travel), ct.rows * fan.row / 2
        left = np.floor(t / fine + grid / 2)                     # the nearest place of the fine grid
        sine = t / fan.focus
        when = view - np.arcsin(sine) / step - fan.late          # the scanner's view in which the ray was measured
        low = np.clip(when.astype(np.intp), 0, max(views - 2, 0))
        table = travel[low] + (travel[low + 1] - travel[low]) * (when - low.astype(np.float32)) + fan.along                 # where the focal spot was
        bigger = fan.focus / (fan.focus * np.sqrt(1 - sine * sine) + sign * deep)
        span = tall * reach / float(bigger.min())
        ok = ((when >= 0) & (when <= views - 1)).astype(np.float32)
        bigger /= tall
        for n in np.flatnonzero((slices > table.min() - span) & (slices < table.max() + span)):
            np.subtract(slices[n], table, out=high)
            high *= bigger
            high -= fan.middle / tall                            # place on the detector: -1 and 1 are its edges
            np.abs(high, out=away)
            np.subtract(1, away, out=share)
            share *= 1 / (1 - edge)
            np.maximum(share, 0, out=share)
            np.minimum(share, 1, out=share)
            np.multiply(share, -2, out=spare)                    # share^2 (3 - 2 share): it ends smoothly
            spare += 3
            spare *= share
            share *= spare
            np.maximum(share, 1e-4, out=share)                   # better a view from beside the detector than none
            share *= ok
            np.less(away, reach, out=near_by)
            share *= near_by
            if ct.rows > 1:
                high *= ct.rows / 2
                high += (ct.rows - 1) / 2
                np.maximum(high, 0, out=high)
                np.minimum(high, ct.rows - 1, out=high)
                np.floor(high, out=spare)
                np.minimum(spare, ct.rows - 2, out=spare)
                high -= spare                                    # between two rows
                spare *= grid
                spare += left
                np.copyto(here, spare, casting="unsafe")
                flat.take(here, out=one, mode="clip")
                here += grid
                flat.take(here, out=two, mode="clip")
                two -= one
                two *= high
                one += two
            else:
                np.copyto(here, left, casting="unsafe")
                flat.take(here, out=one, mode="clip")
            one *= share
            above[n] += one
            below[n] += share
    out += np.divide(above, below, out=above, where=below > 0)


def _worker(file: str, lines: np.ndarray, job: tuple) -> np.ndarray:
    return _turns(lines, np.load(file, mmap_mode="r"), *job)


def _outline(p: np.ndarray, ct: Ct, plan: dict[str, Any], first: float) -> np.ndarray:
    """Pixels that some view and the one opposite of it say are empty in every row and turn are air: the rest is the body, with an edge
    about it. One view alone is not enough: in a helix a small thing is before the detector for less than a turn."""
    body = plan["inside"].copy()
    gy, gz = np.meshgrid(plan["y"], plan["z"], indexing="ij")
    middle, step, half = (ct.channels - 1) / 2 - ct.shift, 2 * math.pi / ct.views, ct.views // 2

    def filled(view: int) -> np.ndarray:
        thick = p[view::ct.views].max((0, 1), initial=0.0) > 2.0                        # mm of water
        thick = np.convolve(thick, np.ones(9), "same") > 0
        a = math.radians(first) + view * step
        t, down = gy * math.cos(a) + gz * math.sin(a), ct.focus + gy * math.sin(a) - gz * math.cos(a)
        return thick[np.clip(np.rint(np.arctan2(t, down) / ct.pitch + middle).astype(int), 0, ct.channels - 1)]

    for view in range(0, half, 12):
        if view >= len(p):
            break
        body &= filled(view) | filled(view + half) if view + half < len(p) else filled(view)
    return body


def reconstruct(p: np.ndarray, first: float, travel: np.ndarray, ct: Ct, slices: np.ndarray, size: float = 360.0, pixels: int = 512, middle: tuple[float, float] = (0.0, 0.0),
                kernel: str | tuple[float, float] = "standard", edge: float = 0.6, workers: int = 1, only_body: bool = False, progress: Callable[[float], None] | None = None,
                spots: tuple[Spot, ...] = (Spot(),)) -> CtImage:
    """``p``: mm of water, [view, row, channel]; ``first``: angle of the first view in degrees, the others follow evenly, as the view
    trigger promises; ``travel``: where the table was in each view; ``slices``: places along x; ``size``: mm of the picture;
    ``workers``: processes; ``only_body``: leave out what is plainly air; ``spots``: the places that the focal spot takes, one after the other;
    `ct.views` counts the views of a turn from one of them, and `first` and `travel` belong to the middle of the detector's cylinder."""
    fans = tuple(Fan.of(ct, spot, n / len(spots)) for n, spot in enumerate(spots))
    if len(p) // len(spots) < ct.views // 2 + 2 * ct.fan[-1] * ct.views / (2 * math.pi):
        raise ValueError(f"{len(p)} views are not half a turn and the fan")
    slices, travel = np.asarray(slices, np.float32), np.asarray(travel, np.float32)
    plan = _plan(ct, size, pixels, middle, kernel, None, fans)
    if only_body:
        plan = _plan(ct, size, pixels, middle, kernel, _outline(p[::len(spots)], ct, plan, first), fans)
    lines, job = np.arange(ct.views // 2), (first, travel, ct, slices, {k: v for k, v in plan.items() if k not in ("inside", "used", "y", "z")}, edge)
    total = np.zeros((len(slices), len(plan["gy"])), np.float32)
    if workers <= 1:
        total += _turns(lines, p, *job)
    else:
        parts = [lines[n::workers * 3] for n in range(workers * 3)]
        with tempfile.TemporaryDirectory(prefix="ct-") as folder:
            file = getattr(p, "filename", None)                  # large raw data is a file already (numpy.lib.format.open_memmap)
            if file is None:
                file = Path(folder) / "p.npy"
                np.save(file, p.astype(np.float32, copy=False))
            with processes.pool(workers) as pool:
                for n, done in enumerate(as_completed([pool.submit(_worker, str(file), part, job) for part in parts])):
                    total += done.result()
                    if progress:
                        progress((n + 1) / len(parts))
    out = np.full((len(slices), pixels, pixels), -1000.0, np.float32)
    out[:, plan["used"]] = 1000 * (total * (2 * math.pi / ct.views) - 1)
    return CtImage(out, slices, plan["y"], plan["z"], {"kernel": kernel, "views": len(p)})


def thicker(image: CtImage, times: int) -> CtImage:
    """Slices of `times` thin ones each: less noise, less detail along the body."""
    if times <= 1:
        return image
    count = len(image.x) // times
    group = lambda a: a[:count * times].reshape(count, times, *a.shape[1:]).mean(1)      # noqa: E731
    return CtImage(group(image.values), group(image.x), image.y, image.z, {**image.about, "slice_mm": times * float(image.x[1] - image.x[0])})
