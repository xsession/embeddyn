"""A flat panel whose surface rises in cells: electroosmotic pumps under a soft film, for haptic screens and shape displays.

It is a ``work`` of a mechanism (works.py) with ``kind: cells``: a grid of ``columns`` x ``rows`` cells of ``spot`` mm on the panel ``table``,
felt by the tip of the link ``tool``. The idea is that of *Flat Panel Haptics* (Future Interfaces Group, Carnegie Mellon, CHI 2023,
https://www.figlab.com/research/2023/flat-panel-haptics).

Each cell, all of it lumped:

* **pump**: an electroosmotic pump has a straight line between flow and pressure, and both ends of it follow the voltage (Helmholtz and
  Smoluchowski): flow = open_flow * v - pressure * open_flow / pressure_most. ``v`` is the voltage as a part of ``volts``, -1 … 1. Without a
  voltage the liquid runs back through the pump: a shape is only held while it is driven.
* **film**: a round plate, clamped at its rim, that bends little and then stretches (Roark's formula for large deflections):
  p = E t^4 / a^4 * (5.33 w/t + 2.6 (w/t)^3) / (1 - nu^2). The volume under it is that of a paraboloid.
* **finger**: a soft ball of ``FINGER`` mm radius; it presses with ``PAD`` kPa for each mm that a cell goes into it.

From the authors' page: 1.5 mm thick pumps, +-50 kPa, their whole volume moved in 1 s, features that hold just under 1 N.
**Assumed**, because that page does not say: the diameter of the cells, the film, the voltage, the softness of the finger. The power of a cell
(10 mW) is of the group's later work, Fluid Reality (UIST 2023). Measure yours and set them.

Not here: bubbles and heat in the pump, a charge that wears out, neighbours that share liquid, the reaction on the finger's joint
(wire ``<name>_force`` to its ``_push`` for that).

Pins: ``<name>_row0`` … hold a row of cells each, four bits a cell, the first cell lowest: -7 … 7 in two's complement, as firmware writes them
into a word of 32 bits (so at most eight columns); ``<name>_volts`` is the supply.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

TELLS = (("top", "mm"), ("force", "N"), ("pressure", "kPa"), ("power", "W"))
PUMP = 1.5                                                       # mm: how thick, and so how much liquid it has
FINGER, PAD = 8.0, 20.0                                          # mm, kPa/mm
NU = 0.5
DEEPEST = -0.6                                                   # mm: how far a cell can be sucked in
DOTS = 24                                                        # pixels of the picture for a cell


def packed(row: Any) -> int:
    """A row of cells, each -7 … 7, as the word that a pin takes."""
    word = 0
    for k, v in enumerate(row):
        word |= (max(-7, min(7, round(float(v)))) & 15) << (4 * k)
    return word


def unpacked(word: float, columns: int) -> np.ndarray:
    whole = int(word) & 0xFFFFFFFF if math.isfinite(word) else 0
    nibbles = np.array([(whole >> (4 * k)) & 15 for k in range(columns)], dtype=float)
    return np.clip(np.where(nibbles > 7, nibbles - 16, nibbles) / 7, -1, 1)


def inputs(row: dict[str, Any]) -> list[tuple[str, str]]:
    return [*((f"row{k}", "") for k in range(row["rows"])), ("volts", "V")]


class Cells:
    def __init__(self, row: dict[str, Any]) -> None:
        self.row = row
        self.area = math.pi / 4 * row["spot"] ** 2               # mm2
        self.free = self.area * PUMP / row["fill"]               # mm3/s at the full voltage and no pressure
        a, t = row["spot"] / 2, row["film"]
        self.plate = row["soft"] * 1000 * (t / a) ** 4 / (1 - NU ** 2)          # kPa
        self.across, self.down = ((np.arange(n) + 0.5) * row[k] / n for n, k in ((row["columns"], "wide"), (row["rows"], "deep")))
        self.width, self.height = row["columns"] * DOTS, row["rows"] * DOTS
        self.clear()

    def clear(self) -> None:
        self.tall = np.zeros((self.row["rows"], self.row["columns"]))           # mm, in the middle of each cell
        self.last: tuple[float, ...] | None = None
        self.sums, self.dirty, self.taken, self.frame = [0.0] * len(TELLS), True, 0, 0
        self.shown = self.tall.copy()
        self.rgb: np.ndarray | None = None

    def film(self, tall: np.ndarray) -> np.ndarray:
        """kPa under the film that holds it at this height."""
        w = tall / self.row["film"]
        return self.plate * (5.33 * w + 2.6 * w ** 3)

    def pressed(self, tall: np.ndarray, tip: tuple[float, float, float]) -> np.ndarray:
        """kPa of the finger on each cell; its tip is y above the flat panel."""
        away = (self.across[None, :] - tip[0]) ** 2 + (self.down[:, None] - tip[2]) ** 2
        return PAD * np.clip(tall - (tip[1] + away / (2 * FINGER)), 0, None) * (away < FINGER ** 2)

    def go(self, t: float, x: float, y: float, z: float, pins: list[float]) -> None:
        before, self.last = self.last, (t,)
        share = pins[-1] / self.row["volts"]
        drive = np.array([unpacked(w, self.row["columns"]) for w in pins[:-1]]) * max(-1.5, min(1.5, share))
        if before is not None:
            most = 2 * PUMP                                      # all its liquid under the film
            count = max(1, min(200, math.ceil((t - before[0]) / 0.004)))
            step = (t - before[0]) / count
            for _ in range(count):                               # implicit in the pressure: a stiff film does not shake
                under = self.film(self.tall) + self.pressed(self.tall, (x, y, z))
                a_bit = 1e-3
                rise = (self.film(self.tall + a_bit) + self.pressed(self.tall + a_bit, (x, y, z)) - under) / a_bit
                leak = self.free / self.row["pressure"]
                grows = (drive * self.free - under * leak) * step / (self.area / 2 + rise * leak * step)
                self.tall = np.clip(self.tall + grows, DEEPEST, most)
        on = self.pressed(self.tall, (x, y, z))
        self.sums = [float(self.tall.max()), float(on.sum()) * self.area * 1e-3, float(np.abs(self.film(self.tall) + on).max()), float((drive ** 2).sum()) * self.row["watts"]]
        if np.abs(self.tall - self.shown).max() > 0.02:
            self.dirty = True

    def drawn(self) -> np.ndarray:
        """From above: grey is flat, orange stands out, blue is sucked in. The red of a cell's middle is its height (scene3d.js reads it)."""
        self.shown = self.tall.copy()
        at = (np.arange(DOTS) + 0.5) / DOTS * 2 - 1
        round_ = np.hypot(*np.meshgrid(at, at))
        size = min(1.0, self.row["spot"] / max(self.row["wide"] / self.row["columns"], self.row["deep"] / self.row["rows"]))
        dome = np.clip(1 - (round_ / size) ** 2, 0, 1)
        part = np.kron(self.tall / HIGH, np.ones((DOTS, DOTS)))[..., None]
        inside, shape = np.tile(round_ < size, self.tall.shape)[..., None], np.tile(dome, self.tall.shape)[..., None]
        light = 1 + 0.25 * np.tile(np.meshgrid(at, at)[0] + np.meshgrid(at, at)[1], self.tall.shape)[..., None] * -part * inside
        up, down = np.clip(part, 0, 1), np.clip(-part * 3, 0, 1)
        rgb = np.where(inside, np.array([64, 68, 74.0]) + up * np.array([190, 70, -34.0]) * (0.4 + 0.6 * shape) + down * np.array([-34, 10, 130.0]), np.array([38, 40, 44.0]))
        return np.clip(rgb * light, 0, 255).astype(np.uint8)


HIGH = 3.0                                                       # mm: as bright as it gets
