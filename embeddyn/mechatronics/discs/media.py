"""The kinds of disc: their light, their groove, how much goes on them, and what their recording layer likes.

Light, groove, cell length and capacity are those of the formats. What a layer needs (power, noise, how it ages) differs from maker to
maker: the values here are typical ones, chosen by this program, and marked so in the documentation."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


class DiscError(ValueError):
    """Something the drive or the disc cannot do, said in plain words."""


@dataclass(frozen=True)
class Family:
    key: str
    name: str
    wavelength: float           # nm
    aperture: float
    cover: float                # mm between the surface and the layer
    clock: float                # channel bits a second at 1x
    shortest: int               # T
    longest: int
    block: int                  # sectors that are corrected together
    block_bits: int             # channel bits of such a block on the disc
    frame_bits: int
    rate: float                 # bytes a second at 1x
    lead_in_s: float            # what lead-in, lead-out and closing take at 1x, seconds


CD = Family("cd", "CD", 780, 0.50, 1.2, 4.3218e6, 3, 11, 1, 588 * 98, 588, 75 * 2048, 210)
DVD = Family("dvd", "DVD", 650, 0.60, 0.6, 26.15625e6, 3, 14, 16, 416 * 1488, 1488, 1385000, 120)
BD = Family("bd", "Blu-ray", 405, 0.85, 0.1, 66e6, 2, 9, 32, 498 * 1932, 1932, 4495625, 90)


@dataclass(frozen=True)
class Medium:
    key: str
    name: str
    family: Family
    sectors: int                # of 2048 bytes, all layers
    cell: float                 # nm of one channel bit
    pitch: float                # um from track to track
    speeds: tuple[int, ...]     # that it is made for
    power: float                # mW at 1x that suits its layer
    inner: float = 24.0         # mm where the data begin
    layers: int = 1
    rewritable: bool = False
    cycles: int = 1000
    noise: float = 1.0          # of its layer, against a good disc
    profile: int = 0            # its number in the MMC command set
    maker: str = "EMBEDDYN"
    more: dict[str, Any] = field(default_factory=dict)

    @property
    def bytes(self) -> int:
        return self.sectors * 2048

    @property
    def speed(self) -> float:
        """m/s of the track under the light at 1x."""
        return self.cell * 1e-9 * self.family.clock

    @property
    def outer(self) -> float:
        return self.radius(self.sectors // self.layers)

    def radius(self, sector: float) -> float:
        """mm from the axis; the second layer is written from the outside in."""
        each = self.sectors // self.layers
        if self.layers > 1 and sector > each:
            sector = max(0.0, 2 * each - sector)
        long = sector / self.family.block * self.family.block_bits * self.cell * 1e-6            # mm of track
        return math.sqrt(self.inner ** 2 + long * self.pitch * 1e-3 / math.pi)

    def layer(self, sector: float) -> int:
        return min(self.layers - 1, int(sector // (self.sectors // self.layers)))

    def turns(self, sector: float) -> float:
        """Turns of the spiral from the start of the data to this sector: its whole part is the track, the rest the angle."""
        return (self.radius(sector) - self.inner) / (self.pitch * 1e-3)

    def spot_on_surface(self) -> float:
        """Radius in mm of the light where it enters the disc: the larger, the less a scratch matters."""
        f = self.family
        return f.cover * f.aperture / math.sqrt(1.55 ** 2 - f.aperture ** 2)


_CD = dict(inner=25.0)
MEDIA: dict[str, Medium] = {m.key: m for m in (
    Medium("cd-r", "CD-R 700 MB", CD, 359847, 277.7, 1.5, (4, 8, 16, 24, 32, 40, 48, 52), 5.5, profile=0x09, **_CD),
    Medium("cd-r-74", "CD-R 650 MB", CD, 333000, 277.7, 1.6, (1, 2, 4, 8, 16, 24), 5.5, profile=0x09, **_CD),
    Medium("cd-rw", "CD-RW 700 MB", CD, 359847, 277.7, 1.5, (4, 10, 12, 16, 24), 9.0, rewritable=True, noise=1.15, profile=0x0A, **_CD),
    Medium("dvd-r", "DVD-R 4.7 GB", DVD, 2298496, 133.3, 0.74, (1, 2, 4, 8, 12, 16), 7.5, profile=0x11),
    Medium("dvd+r", "DVD+R 4.7 GB", DVD, 2295104, 133.3, 0.74, (2, 4, 8, 12, 16), 7.5, profile=0x1B),
    Medium("dvd-rw", "DVD-RW 4.7 GB", DVD, 2298496, 133.3, 0.74, (1, 2, 4, 6), 11.0, rewritable=True, noise=1.12, profile=0x14),
    Medium("dvd+rw", "DVD+RW 4.7 GB", DVD, 2295104, 133.3, 0.74, (2, 4, 8), 11.0, rewritable=True, noise=1.12, profile=0x1A),
    Medium("dvd+r-dl", "DVD+R DL 8.5 GB", DVD, 4173824, 146.7, 0.74, (2, 4, 6, 8), 15.0, layers=2, noise=1.12, profile=0x2B),
    Medium("bd-r", "BD-R 25 GB", BD, 12219392, 74.5, 0.32, (1, 2, 4, 6, 8, 12), 3.6, profile=0x41),
    Medium("bd-r-dl", "BD-R DL 50 GB", BD, 24438784, 74.5, 0.32, (1, 2, 4, 6, 8), 6.5, layers=2, noise=1.1, profile=0x41),
    Medium("bd-re", "BD-RE 25 GB", BD, 12219392, 74.5, 0.32, (1, 2), 4.0, rewritable=True, noise=1.08, profile=0x43),
)}


def medium(key: str) -> Medium:
    if key not in MEDIA:
        raise DiscError(f"there is no disc called {key!r}: choose one of {', '.join(MEDIA)}")
    return MEDIA[key]
