"""Several Labs side by side: which ones run, and what tells them apart.

Every Lab that starts writes a small card into ``<data dir>/instances/<pid>.json``: its number, name, colour, port, and
the project it has open. A Lab reads the cards of the others to

* take a port of its own when the usual one (8710) is taken (:func:`free_port`),
* take a number and a colour nobody else has (``Lab``, ``Lab 2``, ``Lab 3`` …), so that a window says which Lab it
  belongs to: a workspace opened in a window of its own carries the name and colour of its parent,
* list the other Labs in its "Windows" menu.

A card whose process is gone is removed by whoever reads it next. The cards hold no token and nothing secret.
"""
from __future__ import annotations

import json
import os
import socket
import time
from pathlib import Path
from typing import Any

DEFAULT_PORT = 8710
#: one colour per Lab number, told apart on the dark and on the light look
COLORS = ["#3fa7d6", "#e3a12f", "#4caf6a", "#d65db1", "#a78bfa", "#2dd4bf", "#f97316", "#e5484d"]


def folder() -> Path:
    from . import labsettings
    return labsettings.path().parent / "instances"


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":                                     # no signal 0 there: ask for the process
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)       # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        ctypes.windll.kernel32.CloseHandle(handle)
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:                                 # runs, as somebody else
        return True
    return True


def _listening(card: dict[str, Any]) -> bool:
    """Whether something answers on the card's port. A process number is given out again (after a restart of the
    computer at the latest), so a card whose process "runs" may be left over from a Lab that was killed."""
    host = str(card.get("host") or "127.0.0.1")
    host = {"0.0.0.0": "127.0.0.1", "::": "::1", "": "127.0.0.1"}.get(host, host)
    try:
        with socket.create_connection((host, int(card["port"])), timeout=0.5):
            return True
    except OSError:
        return False


def running() -> list[dict[str, Any]]:
    """The cards of the Labs that run, by number. Cards of Labs that are gone are removed."""
    cards = []
    try:
        files = sorted(folder().glob("*.json"))
    except OSError:
        return []
    for file in files:
        try:
            card = json.loads(file.read_text(encoding="utf-8"))
            pid = int(card["pid"])
            int(card["port"]), int(card["number"])
        except (OSError, ValueError, KeyError, TypeError):
            card, pid = None, 0
        if card is None or not _alive(pid) or (pid != os.getpid() and not _listening(card)):
            try:
                file.unlink()
            except OSError:
                pass
            continue
        cards.append(card)
    return sorted(cards, key=lambda c: (c["number"], c["pid"]))


def free_port(host: str = "127.0.0.1", first: int = DEFAULT_PORT, tries: int = 40) -> int:
    """`first` when nothing listens there, else the next port that is free (8711, 8712 …)."""
    for port in range(first, first + tries):
        with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM) as probe:
            if os.name != "nt":                             # as the server binds: a port just closed counts as free
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)     # (on Windows this would also take a port in use)
            try:
                probe.bind((host, port))
            except OSError:
                continue
            return port
    return 0                                                # the system picks one


class _Turn:
    """One Lab at a time reads the cards and writes its own, so that two Labs started together do not take the same
    number. A lock file made with O_EXCL; one left by a Lab that died is taken over after a few seconds."""

    def __init__(self, patience: float = 8.0, stale: float = 5.0) -> None:
        self.file = folder() / ".taking-a-number"
        self.patience, self.stale, self.held = patience, stale, False

    def __enter__(self) -> "_Turn":
        until = time.monotonic() + self.patience
        while True:
            try:
                os.close(os.open(self.file, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                self.held = True
                return self
            except FileExistsError:
                try:
                    if time.time() - self.file.stat().st_mtime > self.stale:
                        self.file.unlink()
                        continue
                except OSError:
                    continue                                # gone meanwhile: try again
                if time.monotonic() > until:
                    return self                             # rather a doubled number than a Lab that does not start
                time.sleep(0.02)
            except OSError:
                return self                                 # a folder that cannot be written: no card either

    def __exit__(self, *exc: object) -> None:
        if self.held:
            try:
                self.file.unlink()
            except OSError:
                pass


class Instance:
    """This Lab's card. `register` takes a number and writes the card, `close` removes it."""

    def __init__(self, port: int, host: str = "127.0.0.1", name: str | None = None, project: Path | str | None = None) -> None:
        self.port, self.host, self.pid = int(port), host, os.getpid()
        self.started = time.time()
        self.project = str(project) if project else ""
        self.file: Path | None = None
        self._wanted = name
        self._number_name(name)

    def _number_name(self, name: str | None) -> None:
        others = [card for card in running() if not (card["pid"] == self.pid and card["port"] == self.port)]   # a card left by an earlier run on this port is not another Lab
        taken = {card["number"] for card in others}
        self.number = next(n for n in range(1, len(taken) + 2) if n not in taken)
        names = {str(card.get("name", "")).casefold() for card in others}
        wanted = (name or "").strip()[:40]
        if not wanted:
            wanted = "Lab" if self.number == 1 else f"Lab {self.number}"
        base, count = wanted, 2
        while wanted.casefold() in names:                   # two Labs started with the same --name
            wanted, count = f"{base} ({count})", count + 1
        self.name = wanted
        self.color = COLORS[(self.number - 1) % len(COLORS)]

    def card(self) -> dict[str, Any]:
        return {"pid": self.pid, "port": self.port, "host": self.host, "number": self.number, "name": self.name,
                "color": self.color, "project": self.project, "started": self.started}

    def register(self) -> "Instance":
        try:
            folder().mkdir(parents=True, exist_ok=True)
            with _Turn():                                   # number and card in one go: see _Turn
                self._number_name(self._wanted)
                self.file = folder() / f"{self.pid}-{self.port}.json"
                self._write()
        except OSError:                                     # a read-only data folder: the Lab runs, unlisted
            self.file = None
        return self

    def _write(self) -> None:
        if self.file is None:
            return
        scratch = self.file.with_suffix(".tmp")
        scratch.write_text(json.dumps(self.card()), encoding="utf-8")
        os.replace(scratch, self.file)

    def set_project(self, project: str) -> None:
        project = str(project or "")[:1000]
        if project != self.project:
            self.project = project
            try:
                self._write()
            except OSError:
                pass

    def close(self) -> None:
        if self.file is not None:
            try:
                self.file.unlink()
            except OSError:
                pass
            self.file = None

    def info(self) -> dict[str, Any]:
        """This Lab and the others, for the page."""
        shown = "127.0.0.1" if self.host in {"0.0.0.0", "::", ""} else self.host
        others = [{"number": c["number"], "name": c["name"], "color": c.get("color", COLORS[0]), "port": c["port"],
                   "project": c.get("project", ""),
                   "url": f"http://{'127.0.0.1' if c.get('host') in {'0.0.0.0', '::', '', None} else c['host']}:{c['port']}/"}
                  for c in running() if not (c["pid"] == self.pid and c["port"] == self.port)]
        return {**self.card(), "host": shown, "others": others}


# -- the program changed while it ran ---------------------------------------------------------------------------------------
# The pages are read from the disk at every visit, the Python code once at the start. After an update a Lab that still runs
# serves new pages from old code: what is new in them fails. The page asks for `outdated` and offers a restart.
def _newest() -> float:
    """The latest date of the Lab's Python files."""
    package = Path(__file__).resolve().parents[1]
    try:
        return max(entry.stat().st_mtime for folder in (package, *(f.path for f in os.scandir(package) if f.is_dir()))
                   for entry in os.scandir(folder) if entry.name.endswith(".py"))
    except (OSError, ValueError):
        return 0.0


LOADED = _newest()                                        # compared with later, not with the clock: files from a ZIP may lie in the future
_seen = [0.0, False]                                      # when it was looked at, and what was found


def outdated() -> bool:
    """Whether the Lab's Python files were changed after it started."""
    import sys
    if getattr(sys, "frozen", False) or _seen[1]:
        return _seen[1]
    if time.time() - _seen[0] > 15:
        newest = _newest()
        _seen[:] = [time.time(), bool(newest) and newest != LOADED]
    return _seen[1]


_pages = [0.0, 0.0]


def pages() -> float:
    """When the pages were last changed. A window that loaded before that shows an old page, and offers to load it again."""
    if time.time() - _pages[0] > 5:
        try:
            _pages[:] = [time.time(), max(entry.stat().st_mtime for entry in os.scandir(Path(__file__).with_name("static")))]
        except (OSError, ValueError):
            pass
    return _pages[1]


def _drives_out() -> None:
    """The emulated drives leave the system before the program is replaced, with all that was copied to them."""
    import sys
    for name, what in (("discs", "unshare"), ("floppies", "disconnect")):
        page = sys.modules.get(f"{__package__}.{name}")
        if page:
            try:
                page.do({"do": what, "force": True})
            except (OSError, ValueError, RuntimeError):
                pass


def start_again(port: int, environment: dict[str, str]) -> None:
    """This process, from the start: the same command on the same port, so that the page only has to load again."""
    import sys
    arguments, given = [], list(sys.orig_argv[1:])
    while given:
        word = given.pop(0)
        if word == "--port":
            given[:1] = []
        elif word != "--open" and not word.startswith("--port="):
            arguments.append(word)
    if any(word in ("lab", "gui") for word in arguments):
        arguments += ["--port", str(port)]
    os.environ.update(environment)
    _drives_out()
    os.execv(sys.executable, [sys.executable, *arguments])
