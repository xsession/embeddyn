"""The machine log: what the scanner did in every view, and what its controller believes it did.

One row for each view of each detector head. The columns ``true_*`` come from the mechanics, ``said_*`` from the firmware's own
registers; the rest is what both sides know (counts, times). Raw data may only be made from the true columns, an image only from
the said ones. So that this cannot be mixed up, the reconstruction gets :meth:`MachineLog.reported`, which has no true columns.

Lengths in mm, angles in degrees, times in seconds. The scanner's axis is x; at 0 degrees head 0 is above (+z), head 1 below.
A head sees a point at ``y cos(a) + z sin(a) + centre``: ``centre`` is where the axis of rotation falls on its detector.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from .blocks import BlockReader, BlockWriter

SHARED = ("scan", "view", "head", "start", "end", "exposure", "live", "counts", "status")
POSE = ("angle", "sweep", "radius", "centre")                    # sweep: how far it turned while the view was open
COLUMNS = (*SHARED, *(f"{side}_{name}" for side in ("true", "said") for name in POSE))
DTYPE = np.dtype([(name, "<f8") for name in COLUMNS])
FAULT = 1                                                        # bits of `status`
LATE = 2                                                         # the view was cut short


class Reported:
    """The log as the scanner's own computer has it. Asking it for a true value is an error, not a hidden zero."""

    def __init__(self, rows: np.ndarray, shared: tuple[str, ...] = SHARED, pose: tuple[str, ...] = POSE) -> None:
        self._rows = {**{name: rows[name].copy() for name in shared}, **{name: rows[f"said_{name}"].copy() for name in pose}}

    def __len__(self) -> int:
        return len(self._rows["view"])

    def __getattr__(self, name: str) -> np.ndarray:
        try:
            return self.__dict__["_rows"][name]
        except KeyError:
            raise AttributeError(f"the scanner does not know {name!r}; it reports {', '.join(self.__dict__['_rows'])}") from None


class MachineLog:
    """Another scanner has other columns: it changes `shared` and `pose`."""
    shared, pose = SHARED, POSE

    def __init_subclass__(cls) -> None:
        cls.columns = (*cls.shared, *(f"{side}_{name}" for side in ("true", "said") for name in cls.pose))
        cls.dtype = np.dtype([(name, "<f8") for name in cls.columns])

    columns, dtype = COLUMNS, DTYPE

    def __init__(self, rows: np.ndarray | None = None) -> None:
        self._made: list[tuple[float, ...]] = [] if rows is None else [tuple(row) for row in rows]

    def add(self, **values: Any) -> None:
        missing, more = set(self.columns) - set(values), set(values) - set(self.columns)
        if missing or more:
            raise ValueError(f"a row of the machine log: missing {sorted(missing)}, unknown {sorted(more)}")
        self._made.append(tuple(float(values[name]) for name in self.columns))

    @property
    def rows(self) -> np.ndarray:
        return np.array(self._made, dtype=self.dtype)

    def __len__(self) -> int:
        return len(self._made)

    def reported(self) -> Reported:
        return Reported(self.rows, self.shared, self.pose)

    def errors(self) -> dict[str, np.ndarray]:
        """Said minus true of every row: for the engineer, never for the reconstruction."""
        rows = self.rows
        out = {name: rows[f"said_{name}"] - rows[f"true_{name}"] for name in self.pose}
        out["angle"] = (out["angle"] + 180) % 360 - 180
        return out

    def save(self, folder: Path) -> dict[str, Any]:
        writer = BlockWriter(folder, "machine-log")
        try:
            return writer.append(self.rows)
        finally:
            writer.close()

    @classmethod
    def load(cls, folder: Path) -> "MachineLog":
        rows = BlockReader(folder, "machine-log").read(0)
        if rows.dtype != cls.dtype:
            raise ValueError(f"{folder}: a machine log with other columns: {rows.dtype.names}")
        return cls(rows)
