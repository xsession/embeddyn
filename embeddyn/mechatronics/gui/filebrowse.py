"""The Lab's file and folder picker: directory listings for the Browse buttons next to path fields.

The Lab reads and writes files on the computer it runs on, so its path fields take paths on that computer, which a
browser's own file dialog cannot give (it hands over a copy, never the path). ``GET /api/fs`` lists one folder:

    /api/fs?path=/home/me/project&kind=file&ext=.elf,.hex&hidden=0

``path`` empty: the user's home folder. ``kind`` ``dir`` lists folders only. ``ext`` keeps files with those endings
(folders always show). The answer has the folder, its parent, the home folder, the roots (drive letters on Windows)
and the entries, folders first. A folder that cannot be read answers with an error and its nearest readable parent.
"""
from __future__ import annotations

import os
import string
from pathlib import Path
from typing import Any

LIMIT = 5000          # entries per folder; the rest are counted, not listed


def roots() -> list[str]:
    if os.name == "nt":
        return [f"{letter}:\\" for letter in string.ascii_uppercase if Path(f"{letter}:\\").exists()]
    return ["/"]


def _readable_parent(path: Path) -> Path:
    for candidate in (path, *path.parents):
        if candidate.is_dir() and os.access(candidate, os.R_OK | os.X_OK):
            return candidate
    return Path.home()


def listing(path: str = "", kind: str = "file", ext: str = "", hidden: bool = False) -> dict[str, Any]:
    """One folder's entries for the picker. A file path lists its folder and names the file as ``selected``."""
    home = Path.home()
    target = Path(os.path.expandvars(os.path.expanduser(path.strip()))) if path.strip() else home
    if not target.is_absolute():
        target = home / target
    selected = ""
    if target.is_file():
        selected, target = target.name, target.parent
    error = ""
    if not target.is_dir():
        error = f"no folder {target}"
        target = _readable_parent(target.parent)
    endings = tuple(e.strip().lower() if e.strip().startswith(".") else "." + e.strip().lower()
                    for e in ext.split(",") if e.strip())
    entries: list[dict[str, Any]] = []
    more = 0
    try:
        with os.scandir(target) as scan:
            for item in scan:
                if not hidden and item.name.startswith("."):
                    continue
                try:
                    folder = item.is_dir()
                except OSError:
                    continue
                if not folder and (kind == "dir" or (endings and not item.name.lower().endswith(endings))):
                    continue
                if len(entries) >= LIMIT:
                    more += 1
                    continue
                size = 0
                if not folder:
                    try:
                        size = item.stat().st_size
                    except OSError:
                        pass
                entries.append({"name": item.name, "dir": folder, "size": size})
    except OSError as problem:
        error = f"{target}: {problem.strerror or problem}"
    entries.sort(key=lambda e: (not e["dir"], e["name"].lower()))
    resolved = target.resolve()
    parent = str(resolved.parent) if resolved.parent != resolved else ""
    return {"path": str(resolved), "parent": parent, "home": str(home), "roots": roots(), "sep": os.sep,
            "entries": entries, "more": more, "selected": selected, "error": error}
