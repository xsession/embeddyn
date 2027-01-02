"""The CT accreditation phantom of the American College of Radiology (Gammex 464): finds it in an image and measures what the test asks for.

Four modules of 20 cm across and 4 cm long: 1 five materials, 2 rods of low contrast, 3 nothing but solid water, 4 bar patterns. Limits and
sizes are the college's ("Phantom Testing: CT", revised 11-9-2022; "Phantom Overview: CT", revised 2-13-2026, accreditationsupport.acr.org).
Noise texture and sharpness are not part of its test; they are here to compare one scanner with another.

Nothing is told where the phantom lies. Everything is measured against the circle that its edge draws in each slice.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy import ndimage

from .ctimage import CtImage

RADIUS = 100.0                                                   # mm
LONG = 40.0                                                      # mm of a module
LIMITS = {"polyethylene": (-107.0, -84.0), "water": (-7.0, 7.0), "acrylic": (110.0, 135.0), "bone": (850.0, 970.0), "air": (-1005.0, -970.0)}    # HU
UNEVEN = 5.0                                                     # HU, edge against middle; above 7 the phantom has failed
CONTRAST = 1.0                                                   # contrast to noise, adult abdomen
BARS = (4, 5, 6, 7, 8, 9, 10, 12)                                # line pairs per cm
RODS = 62.5                                                      # mm from the axis to the rods, and 70.7 to the patterns: measured in the real phantom's image
PATTERNS = 70.7
SEEN = 0.05                                                      # modulation of a bar pattern that an eye still sees. Chosen


def circle(image: CtImage, values: np.ndarray) -> tuple[float, float, float] | None:
    """(y, z, radius) of the phantom's edge in one slice [y, z]; None if no phantom is there."""
    inside = ndimage.binary_opening(ndimage.uniform_filter(values, 3) > -400, iterations=max(1, round(4 / image.pixel)))          # a tabletop is thinner
    marks, count = ndimage.label(inside)
    if not count:
        return None
    size = np.bincount(marks.ravel())[1:]
    body = ndimage.binary_fill_holes(marks == 1 + int(np.argmax(size)))
    if abs(math.sqrt(body.sum() / math.pi) * image.pixel - RADIUS) > 8:
        return None
    cy, cz = (float(c) for c in ndimage.center_of_mass(body))
    y, z = (float(np.interp(c, np.arange(len(a)), a)) for c, a in ((cy, image.y), (cz, image.z)))
    angles = np.arange(0, 2 * np.pi, 2 * np.pi / 360)
    far = np.arange(RADIUS - 9, RADIUS + 9, 0.1)
    for _ in range(3):
        rays = sample(image, values, y + np.cos(angles)[:, None] * far, z + np.sin(angles)[:, None] * far)
        edge = far[len(far) - 1 - np.argmax(rays[:, ::-1] > -500, 1)]      # from the outside
        good = np.abs(edge - np.median(edge)) < 1.5              # not where the phantom lies on something, nor at a marker
        a = np.stack([np.cos(angles), np.sin(angles), np.ones(len(angles))], 1)[good]
        dy, dz, radius = np.linalg.lstsq(a, edge[good], rcond=None)[0]
        y, z = y + float(dy), z + float(dz)
    return y, z, float(radius)


def sample(image: CtImage, values: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
    at = np.stack([(y - image.y[0]) / image.pixel, (z - image.z[0]) / image.pixel])
    return ndimage.map_coordinates(values, at, order=1, mode="nearest")


def disc(image: CtImage, y: float, z: float, area: float) -> np.ndarray:
    """Which pixels lie in a circle of `area` mm2"""
    gy, gz = np.meshgrid(image.y - y, image.z - z, indexing="ij")
    return gy ** 2 + gz ** 2 <= area / math.pi


def edge(image: CtImage, values: np.ndarray, y: float, z: float, radius: float) -> tuple[np.ndarray, np.ndarray]:
    """(lp/cm, modulation): how sharp the picture is, from the edge of a round rod about (y, z) (S. Richard et al., Med. Phys. 39 (2012) 4115).
    The picture of an edge, averaged around the rod, differentiated, in frequencies."""
    gy, gz = np.meshgrid(image.y, image.z, indexing="ij")
    near = np.hypot(gy - y, gz - z) < radius * 0.5
    ring = (np.hypot(gy - y, gz - z) > radius * 1.35) & (np.hypot(gy - y, gz - z) < radius * 1.6)
    inner, outer = float(values[near].mean()), float(np.median(values[ring]))
    share = np.clip((values - outer) / (inner - outer), -0.2, 1.2) * (np.hypot(gy - y, gz - z) < radius * 1.35)
    y, z = float((share * gy).sum() / share.sum()), float((share * gz).sum() / share.sum())
    far = np.hypot(gy - y, gz - z).ravel()
    step = 0.1
    bins = np.round((far - radius) / step).astype(int)
    reach = round(radius * 0.55 / step)
    use = np.abs(bins) <= reach
    total = np.bincount(bins[use] + reach, values.ravel()[use], 2 * reach + 1)
    count = np.bincount(bins[use] + reach, minlength=2 * reach + 1)
    place = np.arange(-reach, reach + 1) * step
    profile = np.interp(place, place[count > 0], total[count > 0] / count[count > 0])
    line = np.diff(profile) * np.hanning(2 * reach)
    f = np.fft.rfftfreq(4096, step) * 10
    m = np.abs(np.fft.rfft(line, 4096))
    m = m / np.maximum(np.sinc(f / 10 * step), 0.5)              # the bins' own width
    return f[f < 20], (m / m[0])[f < 20]


def falls_to(f: np.ndarray, m: np.ndarray, level: float) -> float:
    n = int(np.argmax(m < level))
    return float(f[n - 1] + (m[n - 1] - level) / (m[n - 1] - m[n]) * (f[n] - f[n - 1])) if n else float("nan")


def texture(image: CtImage, slices: np.ndarray, y: float, z: float, side: float = 32.0) -> tuple[np.ndarray, np.ndarray]:
    """(lp/cm, HU2 cm2): the noise's power at each frequency, from the differences of neighbouring slices in even material, so that what
    is the same in all slices (rings, shading) does not count. Squares around the middle."""
    n = round(side / image.pixel)
    bits = []
    first = np.array([np.argmin(np.abs(image.y - y)), np.argmin(np.abs(image.z - z))])
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            i, j = first + np.array([a, b]) * n - n // 2
            bits.append(slices[:, i:i + n, j:j + n])
    parts = np.concatenate([(b[1:] - b[:-1]) / math.sqrt(2) for b in bits])
    parts = parts - parts.mean((1, 2), keepdims=True)
    power = (np.abs(np.fft.fft2(parts)) ** 2).mean(0) * (image.pixel / 10) ** 2 / n ** 2
    f = np.fft.fftfreq(n, image.pixel / 10)
    far = np.hypot(*np.meshgrid(f, f, indexing="ij"))
    bins = np.rint(far / (f[1] - f[0])).astype(int)
    last = n // 2
    return np.arange(last) * (f[1] - f[0]), (np.bincount(bins.ravel(), power.ravel()) / np.bincount(bins.ravel()))[:last]


def modules(image: CtImage) -> tuple[dict[int, tuple[float, float]], dict[str, Any]]:
    """{module: (begin, end) along x in mm}, and how the phantom lies. The first and the last are found by what is in them: the rod of air,
    and the aluminium bars; the two between by the length of a module."""
    rows, air, bars = [], [], []
    for n, x in enumerate(image.x):
        found = circle(image, image.values[n])
        if found is None:
            continue
        y, z, radius = found
        rows.append((x, y, z, radius))
        inner = disc(image, y, z, math.pi * 85 ** 2)
        flat = ndimage.uniform_filter(image.values[n], max(1, round(14 / image.pixel)))
        air.append(float(flat[inner].min()) < -850)
        bars.append(float((image.values[n][inner] > 1150).sum()) * image.pixel ** 2 > 60)
    if len(rows) < 1:
        raise ValueError("no phantom of 20 cm in this image")
    table = np.array(rows)
    x, air_, bars_ = table[:, 0], np.array(air), np.array(bars)
    bars_ &= ~air_
    if not air_.any() and not bars_.any():
        raise ValueError("neither the rod of air nor the bar patterns are in this image: which part of the phantom it is cannot be told")
    step = float(np.median(np.diff(x))) if len(x) > 1 else LONG
    out: dict[int, tuple[float, float]] = {}
    span = lambda on: (float(x[on].min()) - step / 2, float(x[on].max()) + step / 2)        # noqa: E731
    if air_.any():
        out[1] = span(air_)
    if bars_.any():
        out[4] = span(bars_)
    if air_.any() and bars_.any():
        way = 1 if out[4][0] > out[1][0] else -1
        near = out[1][1] if way > 0 else out[1][0]                # where module 1 ends and 2 begins
        for number in (2, 3):
            a, b = near + way * LONG * (number - 2), near + way * LONG * (number - 1)
            out[number] = (min(a, b), max(a, b))
    lies: dict[str, Any] = {"y_mm": float(np.median(table[:, 1])), "z_mm": float(np.median(table[:, 2])), "radius_mm": float(np.median(table[:, 3]))}
    if len(x) > 4:
        for name, k in (("y", 1), ("z", 2)):
            slope = np.polyfit(x, table[:, k], 1)[0]
            lies[f"tilt_{name}_degrees"] = float(math.degrees(math.atan(slope)))
    if min(len(image.y), len(image.z)) * image.pixel < 2 * RADIUS + 4:         # the picture cuts it off
        del lies["radius_mm"]
    lies["_places"] = table
    return dict(sorted(out.items())), lies


def _middle(image: CtImage, span: tuple[float, float], most: float) -> np.ndarray:
    """Slices wholly within a module, at most `most` mm about its middle"""
    middle, half = sum(span) / 2, min((span[1] - span[0]) / 2 - 3, most / 2)
    thick = image.x[1] - image.x[0] if len(image.x) > 1 else 1.0
    return np.flatnonzero(np.abs(image.x - middle) <= max(half - thick / 2, thick / 2))


def _rods(image: CtImage, flat: np.ndarray, y: float, z: float) -> dict[str, tuple[float, float]]:
    """Where the four rods are that differ from water, by their numbers; water lies on a place that is known to be like the rest."""
    smooth = ndimage.uniform_filter(flat, max(1, round(8 / image.pixel)))
    inner = disc(image, y, z, math.pi * 88 ** 2)
    out = {}
    for name, low, high in (("air", -2000, -700), ("polyethylene", -180, -45), ("acrylic", 60, 250), ("bone", 600, 1400)):
        marks, count = ndimage.label(ndimage.binary_opening(inner & (smooth > low) & (smooth < high), iterations=max(1, round(3 / image.pixel))))
        if not count:
            continue
        size = np.bincount(marks.ravel())[1:] * image.pixel ** 2
        n = int(np.argmin(np.abs(size - math.pi * 12.5 ** 2)))
        if not 150 < size[n] < 900:
            continue
        cy, cz = ndimage.center_of_mass(marks == n + 1)
        out[name] = (float(image.y[0] + cy * image.pixel), float(image.z[0] + cz * image.pixel))
    return out


def low_contrast(image: CtImage, span: tuple[float, float], at: Any, turned: float) -> tuple[float, float]:
    """(HU between the rod of 25 mm and the material beside it, that over the noise). ``at``: x -> (y, z) of the phantom's axis"""
    pick = _middle(image, span, 30)
    thick = float(image.x[1] - image.x[0]) if len(image.x) > 1 else float(image.about.get("slice_mm", 1.0))
    y, z = at(float(image.x[pick].mean()))
    up = math.radians(turned + 90)
    rod = disc(image, y + RODS * math.cos(up), z + RODS * math.sin(up), 100)
    beside = disc(image, y + 0.45 * RODS * math.cos(up), z + 0.45 * RODS * math.sin(up), 100)
    contrast = float(image.values[pick][:, rod].mean() - image.values[pick][:, beside].mean())
    many = max(1, min(round(5 / thick), len(pick)))              # the college judges the clinical slices; these are 5 mm
    group = image.values[pick][:len(pick) // many * many].reshape(-1, many, *image.values.shape[1:]).mean(1)
    return round(contrast, 2), round(abs(contrast) / float(group[:, beside].std(1).mean()), 2)


def measure(image: CtImage, body: Any = None) -> dict[str, Any]:
    """Everything that the image has to say about the phantom; what is not in it is left out. ``body``: (begin, end) -> the image of this part with
    the filter for soft tissue. The college judges low contrast in the protocol for the adult abdomen, which has one; without it, in ``image``."""
    found, lies = modules(image)
    table = lies.pop("_places")
    at = lambda x: tuple(float(np.polyval(np.polyfit(table[:, 0], table[:, k], 1 if len(table) > 4 else 0), x)) for k in (1, 2))          # noqa: E731       the axis
    thick = float(image.x[1] - image.x[0]) if len(image.x) > 1 else float(image.about.get("slice_mm", 1.0))
    out: dict[str, Any] = {"lies": lies, "modules_mm": {str(k): [round(v, 1) for v in span] for k, span in found.items()}, "slice_mm": thick}
    turned = 0.0                                                 # degrees: how far the phantom is turned about its axis
    if 1 in found:
        pick = _middle(image, found[1], 20)
        flat, (y, z) = image.values[pick].mean(0), at(float(image.x[pick].mean()))
        rods = _rods(image, flat, y, z)
        numbers = {name: float(flat[disc(image, *place, 200)].mean()) for name, place in rods.items()}
        if "air" in rods and "bone" in rods:
            a = [math.atan2(rods[n][1] - z, rods[n][0] - y) for n in ("air", "bone")]
            turned = math.degrees(math.atan2(-sum(map(math.sin, a)), -sum(map(math.cos, a))))
            side = math.radians(turned + 180)
            numbers["water"] = float(flat[disc(image, y + RODS * math.cos(side), z + RODS * math.sin(side), 200)].mean())
        out["hu"] = {name: round(numbers[name], 1) for name in LIMITS if name in numbers}
        if "acrylic" in rods:
            curve = edge(image, flat, *rods["acrylic"], 12.5)
            out["mtf50"], out["mtf10"] = (round(falls_to(*curve, level), 2) for level in (0.5, 0.1))
    if 2 in found:
        out["contrast"], out["contrast_to_noise"] = low_contrast(image, found[2], at, turned)
        if body is not None:
            out["contrast_to_noise_same_filter"] = out["contrast_to_noise"]
            out["contrast"], out["contrast_to_noise"] = low_contrast(body(found[2]), found[2], at, turned)
    if 3 in found:
        pick = _middle(image, found[3], 30)
        y, z = at(float(image.x[pick].mean()))
        slices, far = image.values[pick], RADIUS - 3 * math.sqrt(400 / math.pi)
        means = [float(slices[:, disc(image, y + a * far, z + b * far, 400)].mean()) for a, b in ((0, 0), (1, 0), (0, 1), (-1, 0), (0, -1))]
        out["even_water"], out["uneven"] = round(means[0], 2), round(max((m - means[0] for m in means[1:]), key=abs), 2)
        out["noise"] = round(float(slices[:, disc(image, y, z, 400)].std(1).mean()), 2)
        if image.about.get("mas_effective"):
            out["noise_200"] = round(out["noise"] * math.sqrt(image.about["mas_effective"] / 200), 2)
        if len(pick) > 2:
            f, power = texture(image, slices, y, z)
            out["noise_frequency"] = round(float((f * power * f).sum() / (power * f).sum()), 2)
    if 4 in found:
        pick = _middle(image, found[4], 20)
        flat, (y, z) = image.values[pick].mean(0), at(float(image.x[pick].mean()))
        # in the real phantom 4 lp/cm lies at 45 degrees, beside it 5, and so on
        out["bars"] = {str(f): round(_bar(image, flat, y, z, turned + 45 - 45 * n, f), 3) for n, f in enumerate(BARS)}
        seen = [f for f in BARS if out["bars"][str(f)] >= SEEN]
        out["bars_seen"] = max(seen) if seen else 0
    return out


def _bar(image: CtImage, flat: np.ndarray, y: float, z: float, angle: float, wanted: float) -> float:
    """Modulation of the pattern in this direction: 1 would be a picture without blur. All bars of the phantom run the same way."""
    cy, cz = y + PATTERNS * math.cos(math.radians(angle)), z + PATTERNS * math.sin(math.radians(angle))
    across = math.degrees(math.atan2(cz - z, cy - y)) - angle + 135 + (angle - round(angle / 45) * 45)
    u, v = np.meshgrid(np.arange(-6.5, 6.5, 0.05), np.arange(-5, 5, 0.25), indexing="ij")
    weight, best = np.hanning(len(u)), 0.0
    for turn in np.arange(-3, 3.1, 1.0):
        c, s = math.cos(math.radians(across + turn)), math.sin(math.radians(across + turn))
        line = sample(image, flat, cy + u * c - v * s, cz + u * s + v * c).mean(1)
        high = float((line * weight).sum() / weight.sum())       # half of the bars' height, whatever the blur
        for f in (wanted - 0.1, wanted, wanted + 0.1):
            wave = np.abs(((line - high) * weight * np.exp(-2j * np.pi * f / 10 * u[:, 0])).sum()) * 2 / weight.sum()
            best = max(best, float(wave) / (4 / math.pi * max(high, 1.0)))
    return best


def judge(measured: dict[str, Any]) -> list[dict[str, Any]]:
    """The college's test, line by line: name, value, limit, whether it holds."""
    out = [{"name": name, "value": measured["hu"][name], "unit": "HU", "low": low, "high": high, "holds": low <= measured["hu"][name] <= high} for name, (low, high) in LIMITS.items() if name in measured.get("hu", {})]
    if "uneven" in measured:
        out.append({"name": "edge against middle", "value": measured["uneven"], "unit": "HU", "low": -UNEVEN, "high": UNEVEN, "holds": abs(measured["uneven"]) <= UNEVEN})
    if "contrast_to_noise" in measured:
        out.append({"name": "contrast to noise", "value": measured["contrast_to_noise"], "unit": "", "low": CONTRAST, "high": None, "holds": measured["contrast_to_noise"] > CONTRAST})
    return out
