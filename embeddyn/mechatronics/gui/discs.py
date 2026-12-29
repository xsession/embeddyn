"""The Lab's Disc workspace (static/discs.js): discs, burning them, their quality, and the drive as a computer sees it (mechatronics/discs/)."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from ..discs import channel, closeup, connect, disc as discs, show, drive, iscsi, iso, mmc, usb
from ..discs.disc import DEFECTS, Disc, number
from ..discs.media import MEDIA, DiscError

SPEED = {"cd": 8.0, "dvd": 4.0, "bd": 2.0}                     # of a drive that tests a disc
PACES = (1, 10, 30, 60, 200)
OWN = {"needs": "needs", "drift": "drift", "known": "known", "warp": "warp", "off_centre": "off", "imbalance": "sticker", "dust": "dust"}
_works: dict[str, dict[str, Any]] = {}                          # burns and scans by the name of their disc
_net: dict[str, Any] = {}
_lock = threading.RLock()


# -- discs -----------------------------------------------------------------------------------------------------------------------------------------
def _busy(name: str) -> str:
    """Why this disc cannot be touched now."""
    one = _works.get(name)
    if one and not one["done"]:
        return "is being written" if one["kind"] == "burn" else "is being measured"
    if _net.get("name") == name:
        return "is in the shared drive"
    return "is shown in the file browser" if show.shown(discs.find(name)) else ""


def _to_read(name: Any) -> Disc:
    """A disc that is only read: it may be in the file browser meanwhile."""
    one = discs.find(str(name or ""))
    why = _busy(one.name)
    if why and "file browser" not in why:
        raise DiscError(f"{one.name} {why}")
    return one


def _for_drive(name: Any) -> Disc:
    """A disc for the shared drive. One that can only be added to may be shown in the file browser meanwhile."""
    one = discs.find(str(name or ""))
    why = _busy(one.name)
    if why and (one.medium.rewritable or "file browser" not in why):
        raise DiscError(f"{one.name} {why}")
    return one


def _show(body: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        one = discs.find(str(body.get("name") or ""))
        why = _busy(one.name)
        if why and "file browser" not in why and ("drive" not in why or one.medium.rewritable):
            raise DiscError(f"{one.name} {why}")
        if _net.get("name") == one.name and _net["unit"].session:
            raise DiscError("a program is writing this disc")
        folder = show.show(one, int(body.get("track", -1)))
    show.browse(folder)
    return {"disc": _about(one)}


def _hide(body: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        one = discs.find(str(body.get("name") or ""))
        show.hide(one)
    return {"disc": _about(one)}


def _mine(name: Any, change: bool = True) -> Disc:
    one = discs.find(str(name or ""))
    why = _busy(one.name) if change else ""
    if why:
        raise DiscError(f"{one.name} {why}")
    return one


def _card(name: str) -> dict[str, Any]:
    try:
        one = discs.find(name)
    except DiscError as error:
        return {"name": name, "problem": str(error)}
    m = one.medium
    return {"name": name, "medium": m.key, "kind": m.name, "family": m.family.key, "bytes": m.bytes, "used": one.next * 2048, "closed": one.closed, "ruined": one.ruined, "busy": _busy(name)}


def _cards() -> list[dict[str, Any]]:
    return [_card(n) for n in discs.names()]


def _known() -> dict[str, Any]:
    return {"media": [{"key": m.key, "name": m.name, "family": m.family.key, "speeds": m.speeds, "bytes": m.bytes, "layers": m.layers, "rewritable": m.rewritable, "pitch": m.pitch, "cell": m.cell, "spot": round(m.family.wavelength * 1e-3 / m.family.aperture, 3), "mbps": m.family.rate / 1e6} for m in MEDIA.values()],
            "limits": drive.LIMITS, "settings": drive.SETTINGS, "defects": list(DEFECTS), "paces": PACES, "folder": str(discs.folder())}


def _rings(one: Disc) -> list[dict[str, Any]]:
    """The written parts, as radii of each layer; parts that lie side by side and were written alike in one."""
    m, out = one.medium, []
    each = m.sectors // m.layers
    for p in one.written:
        for a, b in ((p["from"], min(p["to"], each)), (max(p["from"], each), p["to"])) if m.layers > 1 else ((p["from"], p["to"]),):
            if b <= a:
                continue
            r = sorted((m.radius(a), m.radius(b)))
            layer = m.layer(a)
            if out and out[-1]["layer"] == layer and abs(out[-1]["speed"] - p["speed"]) < 0.6 and not p.get("link"):
                out[-1].update({"in": min(out[-1]["in"], r[0]), "out": max(out[-1]["out"], r[1])})
            else:
                out.append({"in": r[0], "out": r[1], "layer": layer, "speed": p["speed"], "link": bool(p.get("link"))})
    return out[-600:]


def _seen(one: Disc) -> dict[str, Any]:
    now = show.shown(one)
    return {"on": bool(now), "folder": next((f for _, f in now if f), ""), "why": show.possible()}


def _about(one: Disc) -> dict[str, Any]:
    m = one.medium
    return {**_card(one.name), "inner": m.inner, "outer": m.outer, "layers": m.layers, "rewritable": m.rewritable, "speeds": m.speeds, "free": one.free * 2048, "cycles": one.cycles, "formatted": one.formatted, "spot": round(m.spot_on_surface(), 3),
            "own": {k: getattr(one, a) for k, a in OWN.items()}, "defects": one.defects, "tracks": [{**t, "mb": round((t["to"] - t["from"]) * 2048 / 1e6, 1)} for t in one.tracks], "rings": _rings(one), "shown": _seen(one), "work": _frame(one.name)}


# -- work that goes on by itself ------------------------------------------------------------------------------------------------------------------------
def _begin(name: str, kind: str, work: Any, run: Any) -> None:
    one: dict[str, Any] = {"kind": kind, "work": work, "done": False, "problem": "", "part": 0.0, "stop": False, "rows": [], "pace": 60.0}

    def go() -> None:
        try:
            run(one)
        except Exception as error:                              # noqa: BLE001 - the page has to hear of it, whatever it was
            one["problem"] = str(error) or type(error).__name__
        finally:
            one["done"] = True
    _works[name] = one
    threading.Thread(target=go, name=f"disc-{kind}", daemon=True).start()


def _frame(name: str, since: int = 0) -> dict[str, Any] | None:
    one = _works.get(name)
    if one is None:
        return None
    out = {"kind": one["kind"], "done": one["done"], "problem": one["problem"], "pace": one["pace"]}
    if one["kind"] == "burn":
        return {**out, **one["work"].frame(), "done": one["done"], "trail": one["work"].trail[-900:]}          # without its lock: a step can take a second
    return {**out, "part": round(one["part"], 3), "rows": one["rows"][since:]}


def _source(body: dict[str, Any], one: Disc) -> Any:
    kind = str(body.get("source") or "pattern")
    if kind == "files":
        paths = body.get("paths") or []
        if not paths:
            raise DiscError("choose files or folders to burn first")
        return show.added(one, [str(p) for p in paths], str(body.get("label") or ""))
    if kind == "image":
        if not body.get("path"):
            raise DiscError("choose an image first")
        return drive.FileImage(str(body["path"]))
    mb = number(body.get("megabytes") or one.medium.bytes / 1e6, "the size", 0.01, 60000)
    return drive.Pattern(min(max(one.free, one.medium.family.block), max(1, int(mb * 1e6 / 2048))))


def _burn(body: dict[str, Any]) -> dict[str, Any]:
    one = _mine(body.get("name"))
    pace = number(body.get("pace") or 60, "the pace", 1, 100000)
    source = _source(body, one)
    try:
        work = drive.Burn(one, source, body.get("settings") or {})
    except Exception:
        source.close()
        raise

    def run(job: dict[str, Any]) -> None:
        job["pace"], last = pace, time.monotonic()
        try:
            while not work.done:
                now = time.monotonic()
                work.advance(min(now - last, 0.5) * job["pace"])
                last = now
                time.sleep(0.05)
        finally:
            if not work.done:                                    # a file that went away, for example
                work.stop()
    with _lock:
        if _busy(one.name):
            source.close()
            raise DiscError(f"{one.name} {_busy(one.name)}")
        _begin(one.name, "burn", work, run)
        _works[one.name]["pace"] = pace
    return {"disc": _about(one)}


def _scan(body: dict[str, Any]) -> dict[str, Any]:
    one = _to_read(body.get("name"))
    if not one.written:
        raise DiscError("nothing is written on this disc yet")
    points, speed = int(number(body.get("points") or 24, "the places", 3, 200)), number(body.get("speed") or SPEED[one.medium.family.key], "the reading speed", 0.5, 60)

    def run(job: dict[str, Any]) -> None:
        def step(part: float) -> None:
            job["part"] = part
        job["rows"] = drive.scan(one, points, speed, step, lambda: job["stop"])
    with _lock:
        _mine(one.name)
        _begin(one.name, "scan", None, run)
    return {"disc": _about(one)}


# -- looking closely ---------------------------------------------------------------------------------------------------------------------------------------------
def _signal(body: dict[str, Any]) -> dict[str, Any]:
    """What the drive sees at a place: the eye, the lengths of marks and gaps, and what the codes made of it."""
    one = _mine(body.get("name"), False)
    m, f = one.medium, one.medium.family
    r = number(body.get("radius") or m.inner + 1, "the radius", 10, 60)
    if not one.next:
        raise DiscError("nothing is written on this disc yet")
    low, high = 0, max(0, one.next - 1)
    if m.layers == 1 or one.next <= m.sectors // 2:
        while low < high:                                        # the last sector inside that radius
            mid = (low + high + 1) // 2
            low, high = (mid, high) if m.radius(mid) <= r else (low, mid - 1)
    if body.get("sector") is not None:
        low = int(number(body["sector"], "the sector", 0, m.sectors))
    if one.how(low) is None:
        raise DiscError("nothing is written there")
    speed = number(body.get("speed") or 1, "the reading speed", 0.5, 60)
    b = drive.measure(one, low, speed)
    z = b.read.signal[:16384].astype(np.float64)
    up, n = 8, len(z)
    spectrum = np.fft.rfft(z)
    fine = np.fft.irfft(np.concatenate([spectrum, np.zeros(n * up // 2 + 1 - len(spectrum))]), n * up) * up
    span = 6 * up
    pieces = fine[:n * up // span * span].reshape(-1, span)
    top = float(np.quantile(np.abs(z), 0.995)) * 1.25 or 1.0
    x = np.broadcast_to(np.arange(span), pieces.shape)
    eye, _, _ = np.histogram2d(np.clip(pieces, -top, top).ravel(), x.ravel(), bins=(72, span), range=((-top, top), (0, span)))
    turn = np.flatnonzero((z[1:] > 0) != (z[:-1] > 0))
    at = turn + z[turn] / np.where(z[turn] == z[turn + 1], 1, z[turn] - z[turn + 1])
    longs = np.diff(at)
    lengths = [np.histogram(longs[k::2], bins=130, range=(1.5, 14.5))[0].tolist() for k in (0, 1)]
    how, servo = one.how(b.sector) or {}, drive.servo(one, b.sector, speed)
    return {"sector": b.sector, "radius": round(m.radius(b.sector), 2), "jitter": round(b.jitter, 2), "asymmetry": round(b.asymmetry, 1), "count": round(b.count, 1), "second": b.second, "lost": b.lost, "unit": drive.LIMITS[f.key], "modulation": round(b.read.modulation, 3),
            "eye": eye.astype(int).tolist(), "lengths": lengths, "trace": [round(float(v) / top, 3) for v in fine[:90 * up:2]], "shortest": f.shortest, "longest": f.longest, "written": {k: how.get(k) for k in ("speed", "power")}, "mw": round(float(how.get("power") or 0) * drive.needs(one, b.sector) * channel.best_power(m, float(how.get("speed") or 1)), 1),
            "defocus": round(servo["defocus"], 3), "detrack": round(servo["detrack"], 4), "tilt": round(servo["tilt"], 3), "rpm": round(servo["rpm"])}


def _files(one: Disc, track: int) -> tuple[Any, list[dict[str, Any]], int]:
    if not one.tracks:
        raise DiscError("no track is finished on this disc")
    t = one.tracks[track if 0 <= track < len(one.tracks) else -1]
    reader = drive.Reader(one)

    def raw(sector: int, count: int) -> tuple[bytes, int]:
        data, good = reader.read(sector, count)
        return data, int((~good).sum())
    found, read = show.files(one, t, raw)
    return read, found, t["size"]


_lists: dict[tuple[Any, ...], list[dict[str, Any]]] = {}


def _what(one: Disc, sector: int) -> dict[str, Any]:
    """Which track and which file a sector belongs to."""
    n = next((k for k, t in enumerate(one.tracks) if t["from"] <= sector < t["to"]), None)
    if n is None:
        return {"track": None, "text": "written, but its track is not finished" if one.how(sector) else "nothing is written here"}
    t = one.tracks[n]
    if t.get("pattern"):
        return {"track": n + 1, "text": "test pattern"}
    key = (one.name, one.seed, one.cycles, len(one.written), n)
    if key not in _lists:
        _lists[key] = [f for f in _files(one, n)[1] if not f.get("folder")]
        while len(_lists) > 20:
            _lists.pop(next(iter(_lists)))
    at = sector - (0 if show.absolute(one, t) else t["from"])
    f = next((f for f in _lists[key] if f["at"] <= at < f["at"] + (f["size"] + 2047) // 2048), None)
    if f:
        return {"track": n + 1, "text": f["name"], "from": (at - f["at"]) * 2048, "size": f["size"]}
    return {"track": n + 1, "text": "names and folders of the disc" if _lists[key] and at < min((x["at"] for x in _lists[key] if x["at"] >= at), default=0) else "filling" if sector - t["from"] >= t["size"] else "no file"}


def _zoom(body: dict[str, Any]) -> dict[str, Any]:
    one = discs.find(str(body.get("name") or ""))
    x, y = (number(body.get(k), k, -60, 60) for k in ("x", "y"))
    wide, tall = (number(body.get(k), "the window", 0.5, 2000) for k in ("wide", "tall"))
    layer = int(number(body.get("layer") or 0, "the layer", 0, one.medium.layers - 1))
    out = closeup.look(one, x, y, wide, tall, layer)
    near = min(out["tracks"], key=lambda t: abs(t["off"]), default=None)
    if near and near["sector"] is not None:
        near["what"] = _what(one, near["sector"])["text"]
    return out


def _bytes(body: dict[str, Any]) -> dict[str, Any]:
    """What was written into a sector, as numbers and as text."""
    one = discs.find(str(body.get("name") or ""))
    sector = int(number(body.get("sector"), "the sector", 0, one.medium.sectors - 1))
    how, data = one.how(sector), one.raw(sector, 1)
    lines = [[f"{k:04x}", data[k:k + 16].hex(" "), "".join(chr(c) if 32 <= c < 127 else "·" for c in data[k:k + 16])] for k in range(0, 2048, 16)] if how else []
    return {"sector": sector, "radius": round(one.medium.radius(sector), 3), "layer": one.medium.layer(sector), "how": how, "lines": lines, **_what(one, sector)}


def _to(path: Any) -> Path:
    to = Path(str(path or "")).expanduser()
    if not to.is_absolute() or not to.parent.is_dir():
        raise DiscError("choose a folder that exists")
    return to


def _save(body: dict[str, Any]) -> dict[str, Any]:
    """A file of the disc, or the whole track as an image, read by the drive with its error correction."""
    one, to = _to_read(body.get("name")), _to(body.get("to"))
    if discs.folder() in to.parents:
        raise DiscError("that folder holds the discs themselves: choose another one")
    read, found, size = _files(one, int(body.get("track", -1)))
    if body.get("file"):
        item = next((i for i in found if i["name"] == body["file"] and not i.get("folder")), None)
        if item is None:
            raise DiscError(f"there is no file {body['file']!r} on the disc")
    else:
        item = {"at": 0, "size": size * 2048}
    written, lost = iso.save_file(read, item, to)
    return {"to": str(to), "bytes": written, "lost": lost}


# -- the drive for other programs ----------------------------------------------------------------------------------------------------------------------------------
def _addresses() -> list[str]:
    """This computer's own addresses in private networks."""
    try:
        import ipaddress
        import psutil
        own = {a.address for rows in psutil.net_if_addrs().values() for a in rows if a.family.name == "AF_INET"}
        return sorted(a for a in own if not ipaddress.ip_address(a).is_loopback and (ipaddress.ip_address(a).is_private or ipaddress.ip_address(a) in ipaddress.ip_network("100.64.0.0/10")))
    except ImportError:
        return []


def _on_desktop() -> dict[str, Any] | None:
    if _net.get("plug") and not _net["plug"].state()["failed"]:
        one = _net["unit"].disc
        return {"folder": _net["plug"].folder, "note": _net["plug"].note if not one or one.tracks else "The disc is empty: there is nothing to show yet"}
    if not _net.get("desk"):
        return None
    one = _net["unit"].disc
    return {"folder": next((f for _, f in show.shown(one) if f), "") if one else "", "note": _net["desk"].note}


def _shared() -> dict[str, Any]:
    if not _net:
        return {"on": False, "addresses": _addresses(), "port": iscsi.PORT, "windows": os.name == "nt", "why": show.possible()}
    about = _net["server"].about()
    return {"on": True, **about, "target": about["name"], "name": _net["name"], **_net["unit"].state(), "paced": _net["unit"].paced, "ways": _net["ways"], "program": _net["program"].state() if _net.get("program") else None,
            "desk": _on_desktop(), "system": _net["plug"].state() if _net.get("plug") else None, "no_system": usb.possible()}


def _share(body: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        if _net:
            raise DiscError(f"{_net['name']} is in the shared drive already")
        one = _for_drive(body.get("name"))
        unit = mmc.Unit(one, paced=bool(body.get("paced", True)))
        server = iscsi.Server(unit, str(body.get("host") or "127.0.0.1"), int(number(body.get("port", iscsi.PORT), "the port", 0, 65535)), str(body.get("password") or ""))
        _net.update(name=one.name, unit=unit, server=server, ways=connect.ways(server.about()))
        if body.get("desktop", True) and not show.possible():
            _net["desk"] = show.Desktop(unit)
    return {"drive": _shared()}


def _system(body: dict[str, Any]) -> dict[str, Any]:
    """The drive becomes one of this computer's own, at /dev/sr…, for every program."""
    with _lock:
        if not _net:
            raise DiscError("put a disc into the drive first")
        if _net.get("plug") and not _net["plug"].state()["failed"]:
            return {"drive": _shared()}
        if why := usb.possible():
            raise DiscError(why)
        if _net.get("desk"):                                       # the system itself brings the disc to the desktop from now on
            try:
                _net["desk"].stop(bool(body.get("force")))
            except show.InUse as error:
                return _asks(error)
            _net.pop("desk")
        unit = _net["unit"]

        def fails() -> None:
            with _lock:
                if _net.get("unit") is unit and not _net.get("desk") and not show.possible():
                    _net["desk"] = show.Desktop(unit, opened=False)
        _net["plug"] = usb.Plug(unit, "disc", lambda: None if unit.open or unit.session or not unit.disc or not unit.disc.tracks else (unit.disc.name, len(unit.disc.tracks), unit.disc.cycles), fails=fails)
    return {"drive": _shared()}


def _asks(error: show.InUse) -> dict[str, Any]:
    """Nothing was done: the page asks whether to go on by force."""
    return {"drive": _shared(), "held": f"{' and '.join(error.by) or 'A program'} still uses files of this disc."}


def _eject(body: dict[str, Any]) -> dict[str, Any]:
    """The disc comes out; the drive stays, empty, for the programs that are connected."""
    with _lock:
        if _net:
            unit, force = _net["unit"], bool(body.get("force"))
            if unit.session:
                raise DiscError("a program is writing: the drive does not open. Disconnect the drive to break it off")
            try:
                if _net.get("plug"):
                    _net["plug"].release(force)
                _net["desk"].eject(force) if _net.get("desk") else unit.load(None)
            except show.InUse as error:
                return _asks(error)
            _net["name"] = ""
    return {"drive": _shared()}


def _clear(body: dict[str, Any], new: bool) -> dict[str, Any]:
    """All data of a disc goes; with ``new`` its damage and wear too. One that is in the drive comes out for it, and goes in again."""
    with _lock:
        one = discs.find(str(body.get("name") or ""))
        unit, force = _net["unit"] if _net and _net["name"] == one.name else None, bool(body.get("force"))
        if one.name in _works and not _works[one.name]["done"]:
            raise DiscError(f"{one.name} {_busy(one.name)}")
        if unit and (unit.session or _net.get("program") and _net["program"].state()["running"]):
            raise DiscError("a program works with this disc now: stop it first")
        try:
            if unit and _net.get("plug"):
                _net["plug"].release(force)
            if unit and _net.get("desk"):
                _net["desk"].eject(force)
            show.hide(one, force)
        except show.InUse as error:
            return _asks(error)
        if unit:
            unit.load(None)
        one.clear(new)
        one.save()
        _works.pop(one.name, None)
        _lists.clear()
        if unit:
            unit.load(one)
            if _net.get("plug"):
                _net["plug"].again()
    return {"disc": _about(one), "discs": _cards(), "drive": _shared()}


def _unshare(body: dict[str, Any]) -> dict[str, Any]:
    """The drive goes, with its disc: off the desktop, and away from every program."""
    with _lock:
        if _net:
            force = bool(body.get("force"))
            if _net["unit"].session and not force:
                return {"drive": _shared(), "held": "A program is writing this disc. If you break it off, what it writes is not complete."}
            for kept in ("plug", "desk"):
                try:
                    if _net.get(kept):
                        _net[kept].stop(force)
                except show.InUse as error:
                    return _asks(error)
            if _net.get("program"):
                _net["program"].stop()
            _net["server"].stop()
            _net["unit"].load(None)                              # ends a track that is open, and saves
            _net.clear()
    return {"drive": _shared()}


def _start(body: dict[str, Any]) -> dict[str, Any]:
    """Start a program that finds the drive at connect.DEVICE."""
    with _lock:
        if not _net:
            raise DiscError("put a disc into the drive first")
        if not _net["server"].local:
            raise DiscError("programs of this computer take a drive that only this computer reaches")
        if _net.get("program") and _net["program"].state()["running"]:
            raise DiscError("a program runs with the drive already: stop it first")
        _net["program"] = connect.Program(str(body.get("line") or ""), _net["server"].port, system=_net["plug"].device if _net.get("plug") else "")
    return {"drive": _shared()}


def _insert(body: dict[str, Any]) -> dict[str, Any]:
    """Another disc into the drive that is on, as by hand."""
    with _lock:
        if not _net:
            raise DiscError("the drive is off")
        if _net["unit"].locked and _net["unit"].session:
            raise DiscError("a program is writing: the drive does not open")
        one = _for_drive(body.get("name")) if body.get("name") != _net["name"] else discs.find(_net["name"])
        if _net.get("plug"):
            _net["plug"].release()
        _net["unit"].load(one)
        if _net.get("plug"):
            _net["plug"].again()
        _net["name"] = one.name
    return {"drive": _shared()}


# -- what the page asks for -----------------------------------------------------------------------------------------------------------------------------------------------
def _change(body: dict[str, Any]) -> Disc:
    """New values of a disc's own nature. All are looked at before any is taken."""
    one = _mine(body.get("name"))
    given = {k: v for k, v in (body.get("own") or {}).items() if k in OWN}
    tried = Disc({**one.doc(), **given})
    for k in given:
        setattr(one, OWN[k], getattr(tried, OWN[k]))
    if "defects" in body:
        one.damage(body["defects"])
    one.save()
    return one


def do(body: dict[str, Any]) -> dict[str, Any]:
    what, name = str(body.get("do") or "list"), str(body.get("name") or "")
    if what == "list":
        return {**_known(), "discs": _cards(), "drive": _shared()}
    if what == "new":
        with _lock:
            one = discs.create(name, str(body.get("medium") or "cd-r"), **{k: v for k, v in (body.get("own") or {}).items() if k in OWN})
        return {"disc": _about(one), "discs": _cards()}
    if what == "open":
        return {"disc": _about(discs.find(name))}
    if what == "frame":
        return {"work": _frame(name, int(body.get("since") or 0)), **({"rings": _rings(discs.find(name))} if body.get("rings") else {})}
    if what == "change":
        return {"disc": _about(_change(body))}
    if what == "remove":
        with _lock:
            show.hide(discs.find(name))
            _mine(name)
            discs.remove(name)
            _works.pop(name, None)
        return {"discs": _cards()}
    if what == "blank":
        one = _mine(name)
        one.blank()
        one.save()
        _works.pop(name, None)
        return {"disc": _about(one), "discs": _cards()}
    if what in ("erase", "reset"):
        return _clear(body, what == "reset")
    if what == "burn":
        return _burn(body)
    if what == "scan":
        return _scan(body)
    if what in ("pace", "stop"):
        job = _works.get(name)
        if job is None or job["done"]:
            raise DiscError("nothing is going on with this disc")
        if what == "pace":
            job["pace"] = number(body.get("pace"), "the pace", 1, 100000)
        else:
            job["stop"] = True
            if job["kind"] == "burn":
                job["work"].stop()
        return {"work": _frame(name)}
    if what == "signal":
        return _signal(body)
    if what == "zoom":
        return _zoom(body)
    if what == "bytes":
        return _bytes(body)
    if what == "files":
        one = _mine(name, False)
        return {"files": _files(one, int(body.get("track", -1)))[1]}
    if what == "save":
        return _save(body)
    if what == "share":
        return _share(body)
    if what == "start":
        return _start(body)
    if what == "insert":
        return _insert(body)
    if what == "end":
        if _net.get("program"):
            _net["program"].stop()
        return {"drive": _shared()}
    if what == "show":
        return _show(body)
    if what == "hide":
        return _hide(body)
    if what == "unshare":
        return _unshare(body)
    if what == "system":
        return _system(body)
    if what == "eject":
        return _eject(body)
    if what == "drive":
        return {"drive": _shared()}
    raise DiscError(f"the Disc workspace cannot {what!r}")
