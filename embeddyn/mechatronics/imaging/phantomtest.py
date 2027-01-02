"""The accreditation test as a part of the Lab: when a CT scan is finished, it measures the phantom in its image, holds the numbers against the
limits of the American College of Radiology, and shows them beside those of a real scanner. Also a command, for any image folder::

    python -m embeddyn.mechatronics.imaging.phantomtest <folder of an image> [--picture report.png]

``data/acr-real.json`` and ``.png`` are measured and calculated with this module from a real scan: C. McCollough et al., Low Dose CT Image and
Projection Data (LDCT-and-Projection-data), The Cancer Imaging Archive, https://doi.org/10.7937/9npb-2637, CC BY 4.0.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from ..adapters.engine import Engine
from . import acr, ctfile, pictures
from .ctimage import CtImage

DATA = Path(__file__).with_name("data")
SOFT = "smooth"                                                  # the filter in which low contrast is judged, as a clinic does for the abdomen
CREDIT = "real scan: McCollough et al., doi.org/10.7937/9npb-2637, CC BY 4.0"
LINES = (("noise", "noise, one slice", "HU"), ("noise_200", "noise at 200 mAs", "HU"), ("noise_frequency", "noise, mean frequency", "lp/cm"), ("mtf50", "sharpness, 50 %", "lp/cm"), ("mtf10", "sharpness, 10 %", "lp/cm"),
         ("contrast", "contrast of the 25 mm rod", "HU"), ("contrast_to_noise_same_filter", "contrast to noise, filter of the rest", ""), ("bars_seen", "bar pattern still seen", "lp/cm"))


def real() -> dict[str, Any]:
    return json.loads((DATA / "acr-real.json").read_text(encoding="utf-8"))


def soft(folder: Path) -> Any:
    """For acr.measure: a part of the scan in this folder once more, with the filter for soft tissue, if its raw data is there and its own image has another."""
    about = json.loads((folder / "image.json").read_text(encoding="utf-8"))
    if about.get("kernel") == SOFT or not (folder / "scan.json").is_file() or not (folder / "raw.jsonl").is_file():
        return None
    y, z = about["y_mm"], about["z_mm"]
    return lambda span: ctfile.make_image(folder, SOFT, round(y[1] - y[0] + about["pixel_mm"], 3), round((y[1] - y[0]) / about["pixel_mm"]) + 1, about["slice_mm"], sum(y) / 2, sum(z) / 2,
                                          about["views_bridged"] > 0 or not about["views_without_x-rays"], ",".join(map(str, about["bad_channels"])), x_from=span[0] + 2, x_to=span[1] - 2, keep_it=False)


def rows(measured: dict[str, Any], other: dict[str, Any]) -> list[tuple[str, str, str, str, bool | None]]:
    """(name, limit, value, value of the real scanner, does it hold)"""
    theirs = {line["name"]: line["value"] for line in acr.judge(other)}
    say = lambda v, unit="": "-" if v is None else f"{v:g} {unit}".strip()      # noqa: E731
    out = []
    for line in acr.judge(measured):
        limit = f"{line['low']:g} to {line['high']:g}" if line["high"] is not None else f"above {line['low']:g}"
        out.append((line["name"], limit, say(line["value"], line["unit"]), say(theirs.get(line["name"]), line["unit"]), line["holds"]))
    return out + [(name, "", say(measured.get(key), unit), say(other.get(key), unit), None) for key, name, unit in LINES if key in measured or key in other]


def picture(image: CtImage, measured: dict[str, Any], other: dict[str, Any], words: str = "") -> np.ndarray:
    """The table, and the first module of both scanners."""
    from PIL import Image as Picture, ImageDraw
    table = rows(measured, other)
    wide, high = 960, 64 + 21 * len(table) + 22 + 34
    high = max(high, 540)
    high += high % 2
    whole = Picture.new("RGB", (wide, high), (18, 20, 24))
    pen = ImageDraw.Draw(whole)
    grey, white, good, bad = (150, 156, 165), (228, 230, 234), (110, 200, 130), (255, 120, 100)
    held = [line[4] for line in table if line[4] is not None]
    pen.text((10, 8), f"Accreditation phantom: {sum(held)} of {len(held)} limits hold", fill=good if held and all(held) else bad, font_size=17)
    for x, title in ((10, ""), (200, "limit"), (320, "this scan"), (440, "a real scanner")):
        pen.text((x, 40), title, fill=grey, font_size=13)
    for n, (name, limit, value, theirs, holds) in enumerate(table):
        y = 62 + 21 * n
        pen.text((10, y), name, fill=white, font_size=13)
        pen.text((200, y), limit, fill=grey, font_size=13)
        pen.text((320, y), value + ("" if holds is None else "  ok" if holds else "  NOT"), fill=white if holds is None else good if holds else bad, font_size=13)
        pen.text((440, y), theirs, fill=white, font_size=13)
    size = 230
    tiles = [("this scan", slice_of(image, measured)), ("the real scanner", np.asarray(Picture.open(DATA / "acr-real.png").convert("RGB")))]
    for n, (title, tile) in enumerate(tiles):
        y = 8 + n * (size + 24)
        pen.text((wide - size - 130, y + 4), title, fill=grey, font_size=13)
        if tile is not None:
            whole.paste(Picture.fromarray(tile).resize((size, size), Picture.BICUBIC), (wide - size - 10, y))
        else:
            pen.text((wide - size, y + 40), "the first module is not in it", fill=grey, font_size=13)
    pen.text((10, high - 34), words[:120], fill=grey, font_size=12)
    pen.text((10, high - 17), f"{pictures.NOTE}; {CREDIT}", fill=(255, 170, 60), font_size=12)
    return np.asarray(whole)


def slice_of(image: CtImage, measured: dict[str, Any], side: float = 210.0) -> np.ndarray | None:
    """The middle of the first module as a picture of `side` mm, or nothing if it is not in the image."""
    span = measured["modules_mm"].get("1")
    if span is None:
        return None
    flat = image.values[np.abs(image.x - sum(span) / 2) <= 2.5]
    if not len(flat):
        return None
    grid = (np.arange(420) - 209.5) * side / 420
    gy, gz = np.meshgrid(grid + measured["lies"]["y_mm"], grid + measured["lies"]["z_mm"], indexing="ij")
    return ctfile.grey(acr.sample(image, flat.mean(0), gy, gz).T[::-1, ::-1], "soft tissue")


class PhantomTest(Engine):
    """``scan``: the events of a CT (`blocks`); when one says that a scan is finished, its image is measured. ``holds``: limits that hold, of ``judged``."""
    inputs = ()
    outputs = ("judged", "holds", "water", "air", "bone", "acrylic", "polyethylene", "uneven", "noise", "sharpness", "contrast_to_noise", "bars")
    units = {**dict.fromkeys(("water", "air", "bone", "acrylic", "polyethylene", "uneven", "noise"), "HU")}
    event_inputs = ("scan",)
    event_outputs = text_outputs = ("report",)

    def __init__(self) -> None:
        self.given = dict.fromkeys(self.outputs, 0.0)
        self.waiting: Path | None = None
        self.frames = 0
        self.shown: np.ndarray | None = None
        self.events: list[tuple[float, str, Any]] = []

    def receive(self, now: float, port: str, payload: Any) -> None:
        if isinstance(payload, Mapping) and payload.get("finished"):
            self.waiting = Path(payload["folder"])

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        folder, self.waiting = self.waiting, None
        if folder is not None:
            self.given = dict.fromkeys(self.outputs, 0.0)
            try:
                if not (folder / "image.json").is_file():
                    raise ValueError("the scan has no image: it was stopped, or too short")
                image = ctfile.load_image(folder)
                measured = acr.measure(image, soft(folder))
            except ValueError as why:
                shown, said = pictures.sheet([("no test", np.zeros((160, 480, 3), np.uint8))], 960, str(why)[:150]), {"why": str(why)}
            else:
                said = {"measured": measured, "judged": acr.judge(measured)}
                ctfile.write_json(folder / "phantom.json", said)
                about = image.about
                shown = picture(image, measured, real(), f"this scan: {about.get('kv', 0):.0f} kV, {about.get('mas_effective', 0):.0f} mAs, slices {measured['slice_mm']:g} mm, filter {about.get('kernel')}, low contrast {SOFT}")
                found = {**measured, **measured.get("hu", {})}
                self.given |= {"judged": float(len(said["judged"])), "holds": float(sum(line["holds"] for line in said["judged"])), "sharpness": float(found.get("mtf50", 0.0)), "bars": float(found.get("bars_seen", 0.0)),
                               **{name: float(found[name]) for name in self.outputs if name in found and name != "bars"}}
            self.frames += 1
            self.shown = shown
            self.events.append((until, "report", {"frame": self.frames, "width": shown.shape[1], "height": shown.shape[0], "folder": str(folder), **said}))
        return self.given

    def close(self) -> None:
        """The adapter's word for a plant with pictures; there is nothing to end."""

    def picture(self, port: str) -> np.ndarray | None:
        return self.shown

    def depth(self, port: str) -> None:
        return None

    track = shape = depth

    def pop_events(self) -> list[tuple[float, str, Any]]:
        out, self.events = self.events, []
        return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="embeddyn phantom test", description="Measures the CT accreditation phantom in an image.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--picture", type=Path, help="where the report goes as a picture")
    given = parser.parse_args(argv)
    image = ctfile.load_image(given.folder)
    measured = acr.measure(image, soft(given.folder))
    for name, limit, value, theirs, holds in rows(measured, real()):
        print(f"{name:28}{limit:>16}{value:>16}{theirs:>18}  {'' if holds is None else 'ok' if holds else 'NOT'}")
    if given.picture:
        given.picture.write_bytes(pictures.png(picture(image, measured, real(), str(given.folder))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
