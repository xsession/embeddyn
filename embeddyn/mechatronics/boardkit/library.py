"""Where board files live and what is in them.

The Lab lists the boards of three places: your own (``$EMBEDDYN_BOARDS_DIR``, else ``boards/`` in the Studio's data
folder), the ones that come with embeddyn (examples/mechatronics/boards) and the open project's (``boards/`` beside it).
Each board is a folder with its ``board.yaml``."""
from __future__ import annotations

import logging
import os
import re
import shutil
import threading
from pathlib import Path
from typing import Any

from ..devboards import EXAMPLES, DevBoard
from . import spec

log = logging.getLogger(__name__)
_lock = threading.RLock()
_cache: dict[Path, tuple[Any, spec.Built | str]] = {}
_projects: list[Path] = []


def boards_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_BOARDS_DIR")
    if configured:
        return Path(configured).expanduser()
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir / "boards"


def use_project(folder: Path) -> None:
    """The open project's own boards come first."""
    folder = Path(folder).resolve()
    with _lock:
        if folder in _projects:
            _projects.remove(folder)
        _projects.insert(0, folder)
        del _projects[8:]


def folders() -> list[Path]:
    """Every board folder, the first of an id wins."""
    places = [*(p / "boards" for p in _projects), boards_dir(), EXAMPLES / "boards"]
    seen, out = set(), []
    for place in places:
        try:
            files = sorted(place.glob(f"*/{spec.FILE}"))
        except OSError:
            continue
        for path in files:
            folder = path.parent.resolve()
            if folder not in seen:
                seen.add(folder)
                out.append(folder)
    return out


def load(folder: Path, write: bool = True) -> spec.Built:
    """Build a board folder (again when its file or the program it names changed) and write its Renode files."""
    folder = Path(folder).resolve()
    path = folder / spec.FILE
    stamp = (path.stat().st_mtime_ns, path.stat().st_size, os.environ.get("RENODE_BIN"))
    with _lock:
        known = _cache.get(folder)
        if known and known[0] == stamp:
            if isinstance(known[1], str):
                raise spec.BoardError(known[1])
            return known[1]
        try:
            built = spec.build(spec.read(path), folder)
            if write:
                spec.write_scripts(built.board)
        except (spec.BoardError, KeyError, TypeError, ValueError, OSError) as error:
            _cache[folder] = (stamp, str(error))
            raise spec.BoardError(str(error)) from None
        _cache[folder] = (stamp, built)
        return built


def boards() -> list[DevBoard]:
    out: dict[str, DevBoard] = {}
    for folder in folders():
        try:
            board = load(folder).board
        except spec.BoardError as error:
            log.warning("board %s: %s", folder, error)
            continue
        out.setdefault(board.id, board)
    return list(out.values())


def find(board_id: str) -> DevBoard | None:
    return next((b for b in boards() if b.id == board_id), None)


def listing() -> list[dict[str, Any]]:
    """Every board folder for the wizard, also the ones that do not load."""
    out = []
    mine = boards_dir().resolve()
    for folder in folders():
        row: dict[str, Any] = {"folder": str(folder), "id": folder.name, "name": folder.name, "mine": mine in folder.parents, "error": ""}
        try:
            built = load(folder)
            row.update(id=built.board.id, name=built.board.name, mcu=built.board.mcu, problems=len(built.errors))
        except spec.BoardError as error:
            row["error"] = str(error)
        out.append(row)
    return out


def save(raw: dict[str, Any], files: dict[str, Path] | None = None, folder: Path | None = None) -> tuple[Path, spec.Built]:
    """Write a description into the boards folder. ``files``: what it names (photo, firmware), copied in beside it."""
    board_id = str(raw.get("id") or "")
    if not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", board_id):
        raise spec.BoardError(f"the board's id {board_id!r}: use letters, digits and _, starting with a letter")
    from ..devboards import BY_ID
    if board_id in BY_ID:
        raise spec.BoardError(f"embeddyn already has a board called {board_id}: choose another id")
    folder = Path(folder) if folder else boards_dir() / board_id
    raw = spec.arrange(raw)
    spec.build(raw, folder)                                # refuse what would not load
    folder.mkdir(parents=True, exist_ok=True)
    for name, source in (files or {}).items():
        target = folder / Path(name).name
        if Path(source).resolve() != target.resolve():
            shutil.copyfile(source, target)
    temporary = folder / (spec.FILE + ".new")
    temporary.write_text(spec.dump(raw), encoding="utf-8")
    os.replace(temporary, folder / spec.FILE)
    return folder, load(folder)


def delete(board_id: str) -> str:
    """Remove one of the user's own boards (its whole folder)."""
    folder = (boards_dir() / board_id).resolve()
    if folder.parent != boards_dir().resolve() or not (folder / spec.FILE).is_file():
        raise KeyError(board_id)
    shutil.rmtree(folder)
    with _lock:
        _cache.pop(folder, None)
    return board_id
