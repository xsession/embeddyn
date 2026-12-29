"""The kinds of floppy disk. Geometry and format are those of the standards (ECMA-125, ECMA-147, ECMA-78, ECMA-99); the width of a pulse is a
typical value of such a layer."""
from __future__ import annotations

import math
from dataclasses import dataclass


class FloppyError(ValueError):
    """Something a floppy, its drive or a file system on it cannot do; the text says why."""


@dataclass(frozen=True)
class Medium:
    key: str
    name: str
    inches: float
    tracks: int
    sectors: int
    rate: int                                                    # data bits a second
    rpm: int
    first: float                                                 # radius of track 0 of side 0, mm
    pitch: float                                                 # from track to track, mm
    inward: float                                                # how much nearer to the axis side 1 lies, mm
    head: float                                                  # width of a written track, mm
    pulse: float                                                 # width of a pulse at half its height, um
    pre: float                                                   # write precompensation, ns
    gap2: int
    gap3: int
    cluster: int                                                 # sectors
    fat: int                                                     # sectors of one FAT
    root: int                                                    # entries of the root folder
    kind: int                                                    # media byte

    @property
    def total(self) -> int:
        return self.tracks * 2 * self.sectors

    @property
    def bytes(self) -> int:
        return self.total * 512

    @property
    def cells(self) -> int:
        """Channel cells of a turn: two for each bit."""
        return self.rate * 120 // self.rpm

    def radius(self, track: float, side: int) -> float:
        return self.first - track * self.pitch - side * self.inward

    def cell(self, track: float, side: int) -> float:
        """Length of a cell, um."""
        return 2000 * math.pi * self.radius(track, side) / self.cells


MEDIA: dict[str, Medium] = {m.key: m for m in (
    Medium("3.5-hd", '3½" HD 1.44 MB', 3.5, 80, 18, 500_000, 300, 39.5, 0.1875, 1.5, 0.115, 1.6, 125, 22, 108, 1, 9, 224, 0xF0),
    Medium("3.5-dd", '3½" DD 720 kB', 3.5, 80, 9, 250_000, 300, 39.5, 0.1875, 1.5, 0.115, 2.6, 125, 22, 80, 2, 3, 112, 0xF9),
    Medium("3.5-ed", '3½" ED 2.88 MB', 3.5, 80, 36, 1_000_000, 300, 39.5, 0.1875, 1.5, 0.115, 0.85, 40, 41, 83, 2, 9, 240, 0xF0),
    Medium("5.25-hd", '5¼" HD 1.2 MB', 5.25, 80, 15, 500_000, 360, 57.15, 0.26458, 2.1167, 0.16, 2.6, 125, 22, 84, 1, 7, 224, 0xF9),
    Medium("5.25-dd", '5¼" DD 360 kB', 5.25, 40, 9, 250_000, 300, 57.15, 0.52917, 2.1167, 0.33, 4.2, 125, 22, 80, 2, 2, 112, 0xFD),
)}


def medium(key: str) -> Medium:
    if key not in MEDIA:
        raise FloppyError(f"there is no kind of floppy {key!r}. There are {', '.join(MEDIA)}")
    return MEDIA[key]
