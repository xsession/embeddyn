"""Large data of a run (raw data, event lists, images) beside the signals: one binary file of blocks and its index.

``<name>.bin`` has the numbers of all blocks one after another, little endian, rows first. ``<name>.jsonl`` has a line for each::

    {"block": 0, "file": "raw.bin", "offset": 0, "bytes": 49152, "dtype": "<u2", "shape": [2, 96, 128], "sha256": "...", ...}

The same line is what a part publishes as its event. Nothing in it depends on the computer or the time of day: the same run
gives the same files.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Iterator

import numpy as np


class BlockError(ValueError):
    """A block that is not there, or not as it was written."""


def _plain(array: np.ndarray) -> np.ndarray:
    array = np.ascontiguousarray(array)
    if array.dtype.hasobject:
        raise BlockError("a block has numbers only")
    return array.astype(array.dtype.newbyteorder("<"), copy=False)


class BlockWriter:
    def __init__(self, folder: Path, name: str = "raw") -> None:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.name = name
        self._data = (folder / f"{name}.bin").open("wb")
        self._index = (folder / f"{name}.jsonl").open("w", encoding="utf-8")
        self.count = self.offset = 0
        self._all = hashlib.sha256()

    def append(self, array: np.ndarray, **about: Any) -> dict[str, Any]:
        """Write a block; gives its line of the index. ``about``: short facts, such as the view it belongs to."""
        array = _plain(array)
        data = array.tobytes()
        row = {**about, "block": self.count, "file": f"{self.name}.bin", "offset": self.offset, "bytes": len(data),
               "dtype": array.dtype.str if array.dtype.names is None else [list(field) for field in array.dtype.descr],
               "shape": list(array.shape), "sha256": hashlib.sha256(data).hexdigest()}
        self._data.write(data)
        self._data.flush()                                     # the event may be read before the run ends
        self._index.write(json.dumps(row, separators=(",", ":")) + "\n")
        self._index.flush()
        self._all.update(data)
        self.count += 1
        self.offset += len(data)
        return row

    @property
    def sha256(self) -> str:
        return self._all.hexdigest()

    def close(self) -> None:
        self._data.close()
        self._index.close()


class BlockReader:
    def __init__(self, folder: Path, name: str = "raw") -> None:
        self.folder = Path(folder)
        index = self.folder / f"{name}.jsonl"
        if not index.is_file():
            raise BlockError(f"there are no {name} blocks in {self.folder}")
        self.rows = [json.loads(line) for line in index.read_text(encoding="utf-8").splitlines() if line.strip()]

    def __len__(self) -> int:
        return len(self.rows)

    def read(self, number: int, check: bool = True) -> np.ndarray:
        row = self.rows[number]
        with (self.folder / Path(row["file"]).name).open("rb") as handle:
            handle.seek(row["offset"])
            data = handle.read(row["bytes"])
        if len(data) != row["bytes"]:
            raise BlockError(f"block {number} of {row['file']} is cut off")
        if check and hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise BlockError(f"block {number} of {row['file']} is not as it was written")
        kind = row["dtype"]
        dtype = np.dtype(kind if isinstance(kind, str) else [(f[0], f[1], *(tuple(x) for x in f[2:])) for f in kind])
        return np.frombuffer(data, dtype).reshape(row["shape"])

    def __iter__(self) -> Iterator[np.ndarray]:
        return (self.read(n) for n in range(len(self)))
