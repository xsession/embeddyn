"""The Lab's Floppy workspace (static/floppies.js): floppies, their files, their tracks under the head, and the drive for programs, virtual
machines and the desktop (mechatronics/floppy/)."""
from __future__ import annotations

import math
import threading
from pathlib import Path
from typing import Any

from ..discs import usb
from ..floppy import disk as disks, drive, fat, serve, show
from ..floppy.disk import DEFECTS, Disk, number
from ..floppy.media import MEDIA, FloppyError

_set: dict[str, Any] = {"speed": 0.0, "align": 0.0, "paced": False}
_net: dict[str, Any] = {}                                        # the drive with a floppy in it
_drives: dict[int, drive.Drive] = {}                             # one that reads those that lie on the table
_works: dict[str, dict[str, Any]] = {}
_seen: dict[int, tuple[Any, dict[str, Any]]] = {}
_lock = threading.RLock()


def _drive(one: Disk) -> drive.Drive:
    if _net and _net["drive"].disk is one:
        return _net["drive"]
    if one.mark not in _drives:
        if len(_drives) > 6:
            _drives.clear()
        _drives[one.mark] = drive.Drive(one, speed=_set["speed"], align=_set["align"])
    return _drives[one.mark]


def _held() -> str:
    return _net["drive"].disk.name if _net and _net["drive"].disk else ""


def _card(name: str) -> dict[str, Any]:
    try:
        one = disks.find(name)
    except FloppyError as error:
        return {"name": name, "problem": str(error)}
    return {"name": name, "medium": one.medium.key, "kind": one.medium.name, "bytes": one.medium.bytes, "protect": one.protect, "blank": not one.info, "inside": _held() == name}


def _cards() -> list[dict[str, Any]]:
    return [_card(n) for n in disks.names()]


def _known() -> dict[str, Any]:
    return {"media": [{"key": m.key, "name": m.name, "inches": m.inches, "tracks": m.tracks, "sectors": m.sectors, "bytes": m.bytes, "rpm": m.rpm, "rate": m.rate, "first": m.first, "pitch": m.pitch, "inward": m.inward, "head": m.head, "cells": m.cells} for m in MEDIA.values()],
            "defects": DEFECTS, "settings": dict(_set), "folder": str(disks.folder())}


def _inside(one: Disk) -> dict[str, Any]:
    """Its files, what each sector is used for, and where the sectors lie; worked out again when the disk or the drive has changed."""
    d = _drive(one)
    key = (one.version, d.speed, d.align)
    held = _seen.get(one.mark)
    if held and held[0] == key:
        return held[1]
    out: dict[str, Any] = {"files": [], "free": None, "use": "", "lost": [], "why": "", "sectors": drive.layout(one)}
    if one.info:
        data, lost = drive.image(one, d)
        out["lost"] = lost
        try:
            v = fat.Volume(data)
            use = bytearray(b"0" * one.medium.total)
            use[:v.data // 512] = b"1" * (v.data // 512)
            gone = set(lost)
            for f in v.files():
                its = v.sectors(f)
                for s in its:
                    if s < len(use):
                        use[s] = 50
                out["files"].append({"name": f["name"], "size": f["size"], "when": f["when"], "folder": f["folder"], "sector": its[0] if its else None, "bad": bool(gone & set(its))})
            out.update(free=v.free, use=use.decode())
        except FloppyError as error:
            out["why"] = "The first sector cannot be read" if 0 in lost else str(error)
        except (IndexError, ValueError, RecursionError):
            out["why"] = "The file system of this floppy is damaged"
    else:
        out["why"] = "Nothing was ever written on this floppy: format it"
    if len(_seen) > 8:
        _seen.clear()
    _seen[one.mark] = ((one.version, d.speed, d.align), out)
    return out


def _about(one: Disk) -> dict[str, Any]:
    return {**_card(one.name), "defects": one.defects, **_inside(one), "folder": show.shown(one), "work": _frame(one.name)}


def _frame(name: str, since: int = 0) -> dict[str, Any] | None:
    job = _works.get(name)
    return job and {"done": job["done"], "part": job["part"], "problem": job["problem"], "rows": job["rows"][since:]}


def _idle(one: Disk) -> Disk:
    job = _works.get(one.name)
    if job and not job["done"]:
        raise FloppyError(f"{one.name} is being tested")
    return one


# -- changes ---------------------------------------------------------------------------------------------------------------------------------------
def _files(one: Disk, change: Any) -> None:
    """Read the disk, let ``change`` work on its file system, and write what differs."""
    if one.protect:
        raise FloppyError("the floppy is write-protected")
    _own(one)
    d = _drive(_idle(one))
    with d.lock:
        old, lost = drive.image(one, d)
        new = bytearray(old)
        v = fat.Volume(new)
        if any(s < v.data // 512 for s in lost):
            raise FloppyError("the table of files cannot be read any more, so nothing can be written safely")
        change(v)
        try:
            drive.update(d, bytes(old), bytes(new))
        except drive.Unreadable as error:
            raise FloppyError(f"not all could be written: {error}") from None
        finally:
            one.save()


def _format(one: Disk, body: dict[str, Any]) -> None:
    if one.protect:
        raise FloppyError("the floppy is write-protected")
    d, m = _drive(_idle(one)), one.medium
    new = fat.blank(m, str(body.get("label") or ""))
    with d.lock:
        if body.get("quick"):
            old, lost = drive.image(one, d)
            head = fat.Volume(new).data
            if not one.info or any(s < head // 512 for s in lost):
                raise FloppyError("the first tracks cannot be read: format the whole floppy")
            drive.update(d, bytes(old[:head]), bytes(new[:head]))
        else:
            cells = int(m.cells / (1 + d.speed / 100))
            for c in range(m.tracks):
                for h in range(2):
                    first = (c * 2 + h) * m.sectors
                    one.lay(c, h, drive.mfm.track(m, c, h, [bytes(new[k * 512:k * 512 + 512]) for k in range(first, first + m.sectors)], cells), d.align, m.pre)
            d.kept.clear()
        d.stamp += 1
        one.save()


def _import(body: dict[str, Any]) -> Disk:
    path = Path(str(body.get("path") or ""))
    if not path.is_file():
        raise FloppyError("choose an image first")
    size = path.stat().st_size
    kind = next((m for m in MEDIA.values() if m.bytes == size), None)
    if kind is None:
        raise FloppyError(f"{path.name} has {size:,} bytes, and no floppy holds just that: {', '.join(f'{m.bytes:,} ({m.name})' for m in MEDIA.values())}")
    name = str(body.get("name") or "") or path.stem
    one = disks.create(name, kind.key, formatted=False)
    disks.fill(one, path.read_bytes())
    one.save()
    return one


def _scan(one: Disk) -> None:
    if not one.info:
        raise FloppyError("nothing was ever written on this floppy")
    job: dict[str, Any] = {"done": False, "part": 0.0, "problem": "", "rows": [], "stop": False}
    speed, align = _set["speed"], _set["align"]

    def go() -> None:
        def step(part: float, row: dict[str, Any]) -> None:
            job["part"] = part
            job["rows"].append(row)
        try:
            drive.scan(one, speed, align, step, lambda: job["stop"])
        except Exception as error:                              # noqa: BLE001 - the page has to hear of it
            job["problem"] = str(error) or type(error).__name__
        finally:
            job["done"] = True
    with _lock:
        _idle(one)
        _works[one.name] = job
    threading.Thread(target=go, daemon=True, name="floppy test").start()


# -- looking --------------------------------------------------------------------------------------------------------------------------------------------
def _look(one: Disk, body: dict[str, Any]) -> dict[str, Any]:
    side = int(number(body.get("side", 0), "the side", 0, 1))
    x, y, wide, tall = (number(body.get(k), k, *limit) for k, limit in (("x", (-70, 70)), ("y", (-70, 70)), ("wide", (0.001, 30)), ("tall", (0.001, 30))))
    out = drive.look(one, x, y, wide, tall, side)
    for t in out["tracks"]:
        many = t["cells"]
        near = lambda at: at + round((t["from"] + (t["to"] - t["from"]) / 2 - at) / many) * many      # noqa: B023, E731 - the turn that lies in the window
        t["parts"], t["bytes"] = [], []
        for f in one.fields(t["c"], side):
            at = near(f["at"])
            if at < t["to"] and at + 160 > t["from"]:
                t["parts"].append([at, at + 160, f"Sector {f['r']}: its address"])
            if f["data_at"] is None:
                continue
            at = near(f["data_at"])
            end = at + len(f["data"]) * 16
            if at - 64 < t["to"] and end + 32 > t["from"]:
                t["parts"].append([at - 64, end + 32, f"Track {t['c']}, side {side}, sector {f['r']}"])
                if t["to"] - t["from"] < 4000:
                    a, b = max(0, (t["from"] - at) // 16), min(len(f["data"]), (t["to"] - at) // 16 + 1)
                    t["bytes"] += [[at + k * 16, f["data"][k]] for k in range(a, b)]
    return out


def _bytes(one: Disk, body: dict[str, Any]) -> dict[str, Any]:
    m = one.medium
    if body.get("track") is not None:                              # what lies under a place that was clicked on
        c, h, at = int(body["track"]), int(body.get("side", 0)), number(body.get("cell"), "the place", -1e7, 1e7) % one.info[int(body["track"]), int(body.get("side", 0))]["cells"]
        found = [f for f in one.fields(c, h) if f["id_ok"]]
        if not found or not 1 <= (r := max(found, key=lambda f: (f["at"] <= at, f["at"]))["r"]) <= m.sectors:
            raise FloppyError("no sector lies there")
        n = (c * 2 + h) * m.sectors + r - 1
    else:
        n = int(number(body.get("sector", 0), "the sector", 0, m.total - 1))
    track, r = divmod(n, m.sectors)
    d = _drive(one)
    data, lost = d.read(n, 1)
    written = next((f for f in one.fields(track // 2, track % 2) if f["r"] == r + 1), None)
    here = _inside(one)
    use, text = here["use"][n:n + 1], ""
    if use == "1":
        text = "start sector" if n == 0 else "table of files (FAT)" if n < 1 + 2 * m.fat else "first folder"
    elif use == "2":
        image, _ = drive.image(one, d)
        v = fat.Volume(image)
        text = next((f["name"] for f in v.files() if n in v.sectors(f)), "")
    else:
        text = "free" if use else ""
    lines = [[f"{k:03x}", " ".join(f"{b:02x}" for b in data[k:k + 16]), "".join(chr(b) if 32 <= b < 127 else "·" for b in data[k:k + 16])] for k in range(0, 512, 16)]
    angle = 2 * math.pi * ((written["data_at"] or written["at"]) + 40) / one.info[track // 2, track % 2]["cells"] if written else 0
    return {"sector": n, "track": track // 2, "side": track % 2, "number": r + 1, "text": text, "good": not lost, "written": bool(written), "lines": lines if not lost else [], "x": m.radius(track // 2, track % 2) * math.cos(angle), "y": m.radius(track // 2, track % 2) * math.sin(angle)}


# -- the drive --------------------------------------------------------------------------------------------------------------------------------------------
def _state() -> dict[str, Any]:
    if not _net:
        return {"on": False, "why": show.possible()}
    plug = _net.get("plug")
    desk = plug if plug and not plug.state()["failed"] else _net.get("desk")
    return {"on": True, "name": _held(), **_net["server"].about(), **_net["drive"].state(), "ways": _net["ways"], "program": _net["program"].state() if _net.get("program") else None, "desk": {"folder": desk.folder, "note": desk.note} if desk else None, "system": plug.state() if plug else None, "no_system": usb.possible()}


def _insert(body: dict[str, Any]) -> None:
    one = _idle(disks.find(str(body.get("name") or "")))
    with _lock:
        if not _net:
            d = drive.Drive(None, bool(_set["paced"]), speed=_set["speed"], align=_set["align"])
            server = serve.Server(d, int(number(body.get("port", serve.PORT), "the port", 0, 65535)), int(number(body.get("nbd", serve.NBD_PORT), "the port", 0, 65535)))
            _net.update(drive=d, server=server, ways=serve.ways(server.about()))
            if body.get("desktop", True) and not show.possible():
                _net["desk"] = show.Desktop(d)
        if _net.get("plug") and _net["drive"].disk is not one:
            _net["plug"].release()
        if _net.get("desk") and _net["drive"].disk is not one:
            _net["desk"].eject()                                       # with what was copied to the one that was in it
        _net["drive"].load(one)
        if _net.get("plug"):
            _net["plug"].again()
        _drives.pop(one.mark, None)


def _system(force: bool) -> dict[str, Any]:
    """The drive becomes one of this computer's own, at /dev/sd…, as USB floppy drives do."""
    with _lock:
        if not _net:
            raise FloppyError("put a floppy into the drive first")
        if _net.get("plug") and not _net["plug"].state()["failed"]:
            return {}
        if why := usb.possible():
            raise FloppyError(why)
        if _net.get("desk"):                                       # the system itself brings the floppy to the desktop from now on
            try:
                _net["desk"].stop(force)
            except show.InUse as error:
                return _asks(error)
            _net.pop("desk")
        d, unit = _net["drive"], _net["server"].unit

        def fails() -> None:
            with _lock:
                if _net.get("drive") is d and not _net.get("desk") and not show.possible():
                    _net["desk"] = show.Desktop(d, opened=False)
        _net["plug"] = usb.Plug(unit, "floppy", lambda: d.disk and d.disk.name, fails=fails)
    return {}


def _own(one: Disk) -> None:
    """While the system has the floppy, only the system may change its files: it remembers what it has read."""
    if _net.get("plug") and not _net["plug"].state()["failed"] and _held() == one.name:
        raise FloppyError("this system uses the floppy now: change its files in the file browser, or eject it first")


def _asks(error: show.InUse) -> dict[str, Any]:
    """Nothing was done: the page asks whether to go on by force."""
    return {"held": f"{' and '.join(error.by) or 'A program'} still uses files of this floppy. What it has not saved yet is lost."}


def _eject(force: bool) -> dict[str, Any]:
    """The floppy comes out; the drive stays, empty, for the programs and machines that are connected."""
    with _lock:
        if _net:
            try:
                if _net.get("plug"):
                    _net["plug"].release(force)
                _net["desk"].eject(force) if _net.get("desk") else _net["drive"].load(None)
            except show.InUse as error:
                return _asks(error)
    return {}


def _clear(one: Disk, new: bool, force: bool) -> dict[str, Any]:
    """All files of a floppy go, and it is formatted; with ``new`` its damage goes too. One that is in the drive comes out for it, and goes in again."""
    with _lock:
        _idle(one)
        if one.protect and not new:
            raise FloppyError("the floppy is write-protected")
        inside = _net and _net["drive"].disk is one
        if inside and _net.get("program") and _net["program"].state()["running"]:
            raise FloppyError("a program works with this floppy now: stop it first")
        if inside and (said := _eject(force)):
            return said
        try:
            if new:
                one.damage([])
                one.protect = False
                disks.fill(one, bytes(fat.blank(one.medium, "")))
                one.save()
            else:
                _format(one, {})
        finally:
            _drives.pop(one.mark, None)
            _works.pop(one.name, None)
            if inside:
                _net["server"].unit.known = False                      # the computer hears that the floppy was changed
                _net["drive"].load(one)
                if _net.get("plug"):
                    _net["plug"].again()
    return {}


def _disconnect(force: bool) -> dict[str, Any]:
    """The drive goes, with its floppy: off the desktop, and away from every program and machine."""
    with _lock:
        if _net:
            for kept in ("plug", "desk"):
                try:
                    if _net.get(kept):
                        _net[kept].stop(force)
                except show.InUse as error:
                    return _asks(error)
            if _net.get("program"):
                _net["program"].stop()
            _net["server"].stop()
            _net["drive"].load(None)
            _net.clear()
    return {}


def _settings(body: dict[str, Any]) -> None:
    speed, align = number(body.get("speed", _set["speed"]), "the speed error", -15, 15), number(body.get("align", _set["align"]), "the place of the head", -300, 300)
    _set.update(speed=speed, align=align, paced=bool(body.get("paced", _set["paced"])))
    for d in [*_drives.values(), *([_net["drive"]] if _net else [])]:
        d.speed, d.align = speed, align
    if _net:
        _net["drive"].paced = _set["paced"]


def do(body: dict[str, Any]) -> dict[str, Any]:
    what, name = str(body.get("do") or "list"), str(body.get("name") or "")
    if what == "list":
        return {**_known(), "disks": _cards(), "drive": _state()}
    if what == "drive":
        return {"drive": _state()}
    if what == "new":
        return {"disk": _about(disks.create(name, str(body.get("medium") or "3.5-hd"), bool(body.get("formatted", True)), str(body.get("label") or ""))), "disks": _cards()}
    if what == "import":
        return {"disk": _about(_import(body)), "disks": _cards()}
    if what in ("eject", "disconnect", "system"):
        said = {"eject": _eject, "disconnect": _disconnect, "system": _system}[what](bool(body.get("force")))
        return {**said, "drive": _state(), "disks": _cards()}
    if what == "insert":
        _insert(body)
        return {"drive": _state(), "disks": _cards()}
    if what == "start":
        with _lock:
            if not _net:
                raise FloppyError("put a floppy into the drive first")
            if _net.get("program") and _net["program"].state()["running"]:
                raise FloppyError("a program runs with the drive already: stop it first")
            _net["program"] = serve.program(str(body.get("line") or ""), _net["server"].programs.port, _net["plug"].device if _net.get("plug") else "")
        return {"drive": _state()}
    if what == "end":
        if _net.get("program"):
            _net["program"].stop()
        return {"drive": _state()}
    if what == "browse":
        folder = show.shown(disks.find(name))
        if not folder:
            raise FloppyError("put the floppy into the drive first")
        show.browse(folder)
        return {}
    if what == "settings":
        _settings(body)
        return {"settings": dict(_set), **({"disk": _about(disks.find(name))} if name else {})}
    one = disks.find(name)
    if what == "open":
        return {"disk": _about(one)}
    if what in ("erase", "reset"):
        return {**_clear(one, what == "reset", bool(body.get("force"))), "disk": _about(one), "disks": _cards(), "drive": _state()}
    if what == "frame":
        return {"work": _frame(name, int(body.get("since") or 0))}
    if what == "remove":
        if _held() == name:
            raise FloppyError("take the floppy out of the drive first")
        _idle(one)
        disks.remove(name)
        _works.pop(name, None)
        return {"disks": _cards()}
    if what == "protect":
        _own(one)
        one.protect = bool(body.get("on"))
        one.save()
    elif what == "defects":
        with _drive(one).lock:
            one.damage(list(body.get("defects") or []))
            one.save()
    elif what == "format":
        _own(one)
        _format(one, body)
    elif what == "add":
        paths = [Path(str(p)) for p in body.get("paths") or []]
        if not paths:
            raise FloppyError("choose files or folders first")
        _files(one, lambda v: [v.add(p) for p in paths])
    elif what == "delete":
        _files(one, lambda v: v.delete(v.find(str(body.get("file") or ""))))
    elif what == "save":
        data, lost = drive.image(one, _drive(one))
        to = Path(str(body.get("path") or ""))
        if body.get("file"):
            v = fat.Volume(data)
            f = v.find(str(body["file"]))
            data, lost = bytearray(v.read(f)), [s for s in lost if s in set(v.sectors(f))]
        to.write_bytes(data)
        return {"path": str(to), "lost": len(lost)}
    elif what == "scan":
        _scan(one)
    elif what == "stop":
        if name in _works:
            _works[name]["stop"] = True
    elif what == "signal":
        return drive.signal(one, int(number(body.get("track", 0), "the track", 0, one.medium.tracks - 1)), int(number(body.get("side", 0), "the side", 0, 1)), _set["speed"], _set["align"], number(body.get("at", 0), "the place", 0, 1))
    elif what == "look":
        return _look(one, body)
    elif what == "bytes":
        return _bytes(one, body)
    else:
        raise FloppyError(f"the Floppy workspace cannot {what!r}")
    return {"disk": _about(one), "disks": _cards()}
