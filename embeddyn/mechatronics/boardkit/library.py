"""Where board files live and what is in them.

The Lab lists the boards of four places: the open project's (``boards/`` beside it), your own (``$EMBEDDYN_BOARDS_DIR``, else
``boards/`` in the Studio's data folder), those of your private libraries (libraries.py) and the ones that come with embeddyn
(examples/mechatronics/boards).
Each board is a folder with its ``board.yaml``."""
from __future__ import annotations

import logging
import os
import re
import shutil
import threading
from pathlib import Path
from typing import Any

from .. import libraries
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


def home(library: str | None = None) -> Path:
    """Where a new board goes: the named library, "" your own boards folder, None the default one of the two."""
    chosen = libraries.default() if library is None else libraries.find(library) if library else None
    return chosen.folder("boards") if chosen else boards_dir()


def use_project(folder: Path) -> None:
    """The open project's own boards come first."""
    folder = Path(folder).resolve()
    inside = libraries.around(folder)                      # a design of a library: the boards are that library's
    folder = inside.path if inside else folder
    with _lock:
        if folder in _projects:
            _projects.remove(folder)
        _projects.insert(0, folder)
        del _projects[8:]


def folders() -> list[Path]:
    """Every board folder, the first of an id wins."""
    places = [*(p / "boards" for p in _projects), boards_dir(), *(x.folder("boards") for x in libraries.libraries()), EXAMPLES / "boards"]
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
    from . import displays
    stamp = (path.stat().st_mtime_ns, path.stat().st_size, os.environ.get("RENODE_BIN"), displays.stamp())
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
    for folder in folders():
        owner = owner_of(folder)
        row: dict[str, Any] = {"folder": str(folder), "id": folder.name, "name": folder.name, "mine": owner is not None, "library": owner or "", "error": ""}
        try:
            built = load(folder)
            row.update(id=built.board.id, name=built.board.name, mcu=built.board.mcu, problems=len(built.errors))
        except spec.BoardError as error:
            row["error"] = str(error)
        out.append(row)
    return out


def owner_of(folder: Path) -> str | None:
    """"" for a board of your own, the id of the library it is in, None for one that is not yours to change here."""
    place = Path(folder).resolve().parent
    if place == boards_dir().resolve():
        return ""
    return next((x.id for x in libraries.libraries(plugins=False) if x.folder("boards").resolve() == place), None)


def save(raw: dict[str, Any], files: dict[str, Path] | None = None, folder: Path | None = None, library: str | None = None) -> tuple[Path, spec.Built]:
    """Write a description into the boards folder, or that of a library (``home``). ``files``: what it names (photo, firmware), copied in beside it."""
    board_id = str(raw.get("id") or "")
    if not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", board_id):
        raise spec.BoardError(f"the board's id {board_id!r}: use letters, digits and _, starting with a letter")
    from ..devboards import BY_ID
    if board_id in BY_ID:
        raise spec.BoardError(f"embeddyn already has a board called {board_id}: choose another id")
    folder = Path(folder) if folder else home(library) / board_id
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
    from . import spice                                    # the circuit beside it, for electrical and thermal simulations
    try:
        (folder / f"{board_id}.cir").write_text(spice.circuit(raw)["netlist"], encoding="utf-8")
    except spec.BoardError:                                # the editor says what is wrong with it; the board itself is fine
        (folder / f"{board_id}.cir").unlink(missing_ok=True)
    return folder, load(folder)


def delete(board_id: str, library: str = "") -> str:
    """Remove one of the user's own boards or of a library (its whole folder)."""
    place = home(library).resolve()
    folder = (place / board_id).resolve()
    if folder.parent != place or not (folder / spec.FILE).is_file():
        raise KeyError(board_id)
    shutil.rmtree(folder)
    with _lock:
        _cache.pop(folder, None)
    return board_id
