"""The Lab's Drone workspace (static/drone.js): flights that go on with the page's pictures, tracks, builds, records (mechatronics/drones/)."""
from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from typing import Any

from .. import drones
from ..drones import lessons, links, parts, tracks, world
from ..drones.flight import Flight
from ..drones.parts import DroneError

MOST, IDLE_S = 6, 600.0
RIVALS = {"easy": 0.35, "medium": 0.5, "hard": 0.65}
_flights: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()
_ghosts: dict[str, dict[str, Any]] = {}


def _key(track: dict[str, Any]) -> str:
    """A track that is changed has records of its own."""
    return hashlib.sha256(json.dumps([track["gates"], track["things"], track["start"], track["laps"]]).encode()).hexdigest()[:12]


def _scene(track: dict[str, Any]) -> dict[str, Any]:
    """What the 3-D view and the map draw of a track."""
    return {**track, "bars": [world.bars(g) for g in track["gates"]], "openings": [world.opening(g) for g in track["gates"]]}


def _build(given: Any) -> dict[str, Any]:
    return parts.checked(given) if isinstance(given, dict) else drones.find("drones", str(given or "trainer"))


def _track(given: Any) -> dict[str, Any]:
    return world.checked(given) if isinstance(given, dict) else drones.find("tracks", str(given or "field"))


def _telemetry() -> dict[str, Any]:
    try:
        return {"on": False, "EndPoint": "127.0.0.1:9001", "StreamFormat": links.ALL, **json.loads((drones.folder() / "telemetry.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {"on": False, "EndPoint": "127.0.0.1:9001", "StreamFormat": links.ALL}


def _run(track: dict[str, Any], build: dict[str, Any], pace: float) -> dict[str, Any]:
    """The autopilot's race on a track: {time, laps, trace} or {problem}. A few seconds of work."""
    key = json.dumps([_key(track), build["frame"], build["motor"], build["prop"], build["battery"], build["payload"], build["tune"], build["rates"], pace])
    if key not in _ghosts:
        flight = Flight(build, track, "race", auto=pace)
        until = time.monotonic() + 45
        while not flight.over and not flight.crash and not flight.pilot.done and time.monotonic() < until:
            flight.advance(0.05, [0, 0, 0, 0])
        if flight.over:
            _ghosts[key] = {**flight.result, "trace": flight.trace}
        else:
            _ghosts[key] = {"problem": f"{flight.crash or 'It missed a gate'}. It was on its way to gate {flight.next + 1} of lap {flight.lap + 1}"}
        while len(_ghosts) > 40:
            _ghosts.pop(next(iter(_ghosts)))
    return _ghosts[key]


def _close(one: dict[str, Any]) -> None:
    for name in ("telemetry", "link"):
        if one.get(name):
            one[name].close()


def start(body: dict[str, Any]) -> dict[str, Any]:
    build, kind = _build(body.get("drone")), str(body.get("kind") or "free")
    options = body.get("options") or {}
    track = lessons.lesson(str(body.get("lesson")))["track"] if kind == "lesson" else _track(body.get("track"))
    if body.get("laps") and kind == "race":
        track["laps"] = int(parts.number(body["laps"], "laps", 1, 50))
    auto = parts.number(options.get("auto") or 0, "the autopilot's pace", 0, 1)
    ghost, rival, stands = None, str(options.get("rival") or ""), f"race/{_key(track)}"
    if kind == "race" and rival:
        if rival in RIVALS:
            found = _run(track, build, RIVALS[rival])
            ghost = {"name": f"autopilot, {rival}", **found} if "trace" in found else None
        elif rival == "best":
            best = drones.records().get(stands)
            ghost = {"name": "your best", "time": best["time"], "trace": best["trace"]} if best else None
    with _lock:
        now = time.monotonic()
        for key in [k for k, v in _flights.items() if now - v["seen"] > IDLE_S]:
            _close(_flights.pop(key))
        if body.get("instead_of") in _flights:                      # first, for it may hold the same ports
            _close(_flights.pop(body["instead_of"]))
        while len(_flights) >= MOST:
            _close(_flights.pop(min(_flights, key=lambda k: _flights[k]["seen"])))
        telemetry, link = _telemetry(), None
        stream = links.Telemetry(telemetry) if telemetry["on"] else None
        try:
            if options.get("betaflight") is not None:
                link = links.Betaflight(int(options["betaflight"]))
                if stream and stream.to == ("127.0.0.1", links.Betaflight.MOTORS + link.more):
                    raise DroneError(f"telemetry goes to port {stream.to[1]}, where Betaflight's motors come in: give one of them another port")
            flight = Flight(build, track, kind, str(body.get("lesson") or ""), endless=bool(options.get("endless")), unbreakable=bool(options.get("unbreakable")), auto=auto, link=link)
        except Exception:
            _close({"telemetry": stream, "link": link})
            raise
        key = uuid.uuid4().hex[:12]
        counts = not auto and not options.get("unbreakable")
        _flights[key] = {"flight": flight, "lock": threading.Lock(), "seen": now, "telemetry": stream, "link": link, "counts": counts, "stands": stands, "drone": build["name"]}
    p = flight.craft.p
    return {"id": key, "kind": kind, "track": _scene(track), "drone": {**build, "arm": p["arm"], "radius": p["radius"], "body": parts.FRAMES[build["frame"]]["body"], "ducts": p["ducts"], "tough": p["tough"]},
            "hover": parts.summary(build)["hover"], "ghost": ghost, "counts": counts, "frame": flight.frame()}


def _finished(one: dict[str, Any], flight: Flight) -> bool:
    """Keep a result. True: the best so far."""
    result, when = flight.result, time.strftime("%Y-%m-%d")
    if not one["counts"]:
        return False
    if flight.kind == "race":
        return drones.record(one["stands"], {**result, "drone": one["drone"], "track": flight.track["name"], "when": when, "trace": flight.trace}, "time")
    if flight.kind == "freestyle":
        return drones.record(f"freestyle/{flight.track['id'] or flight.track['name']}", {**result, "drone": one["drone"], "track": flight.track["name"], "when": when}, "score", low=False)
    old = drones.records().get(f"lesson/{flight.lesson['id']}")
    if old and old["stars"] >= result["stars"]:
        return False
    return drones.record(f"lesson/{flight.lesson['id']}", {**result, "when": when}, "stars", low=False)


def frame(body: dict[str, Any]) -> dict[str, Any]:
    one = _flights.get(str(body.get("id")))
    if one is None:
        raise LookupError("this flight is over: start a new one")
    with one["lock"]:
        flight, one["seen"] = one["flight"], time.monotonic()
        if body.get("reset"):
            flight.reset()
            one["kept"] = False
        flight.advance(float(body.get("dt") or 0), body.get("sticks") or [0, 0, 0, 0], str(body.get("mode") or "acro"), bool(body.get("arm")))
        out = flight.frame()
        if flight.result and not one.get("kept"):
            one["kept"] = True
            out["record"] = _finished(one, flight)
        if one["telemetry"]:
            one["telemetry"].send(flight.craft, flight.sticks)
        if one["link"]:
            out["linked"] = one["link"].heard
        return out


def _cards() -> dict[str, Any]:
    kept = drones.records()
    all_tracks = [tracks.ready(k) for k in tracks.READY] + drones.own("tracks")
    for t in all_tracks:
        if "problem" in t:
            continue
        best, free = kept.get(f"race/{_key(t)}"), kept.get(f"freestyle/{t['id']}")
        t.update(best={k: best[k] for k in ("time", "drone", "when", "best")} if best else None, score=free["score"] if free else None)
    school = [{**{k: q[k] for k in ("id", "name", "text", "mode", "par")}, "steps": len(q["steps"]), "stars": kept.get(f"lesson/{q['id']}", {}).get("stars", 0)} for q in lessons.LESSONS]
    return {"tracks": all_tracks, "drones": [parts.ready(k) for k in parts.READY] + drones.own("drones"), "lessons": school}


def do(body: dict[str, Any]) -> dict[str, Any]:
    what = body.get("do")
    if what == "frame":
        return frame(body)
    if what == "list":
        return {**_cards(), "parts": {"frame": parts.FRAMES, "motor": parts.MOTORS, "prop": parts.PROPS, "battery": parts.BATTERIES}, "telemetry": _telemetry(), "fields": links.ALL, "folder": str(drones.folder()), "rivals": list(RIVALS)}
    if what == "start":
        return start(body)
    if what == "stop":
        with _lock:
            one = _flights.pop(str(body.get("id")), None)
        if one:
            with one["lock"]:
                _close(one)
        return {}
    if what == "build":                                              # a drone while it is put together
        made = parts.checked(body.get("drone"))
        from ..drones.control import rate
        return {"drone": made, "about": parts.summary(made), "curve": [[round(rate(k / 40, axis, made["rates"]), 1) for k in range(41)] for axis in range(3)]}
    if what == "look":                                               # a track while it is drawn
        return {"track": _scene(_track(body.get("track")))}
    if what == "prove":                                              # can it be flown?
        track = _track(body.get("track"))
        if not track["gates"]:
            raise DroneError("put a gate on the track first")
        found = _run({**track, "laps": min(track["laps"], 2)}, _build(body.get("drone") or track["drone"]), parts.number(body.get("pace") or 0.5, "pace", 0.2, 1))
        return {k: v for k, v in found.items() if k != "trace"} | {"way": [p[:3] for p in found.get("trace", [])[::2]]}
    if what == "save":
        kind = "tracks" if "track" in body else "drones"
        return {"saved": drones.save(kind, body.get("track") or body.get("drone")), **_cards()}
    if what == "remove":
        kind = "tracks" if "track" in body else "drones"
        drones.remove(kind, str(body.get("track") or body.get("drone")))
        return _cards()
    if what == "telemetry":
        given = body.get("telemetry") or {}
        made = {"on": bool(given.get("on")), "EndPoint": str(given.get("EndPoint") or "127.0.0.1:9001"), "StreamFormat": given.get("StreamFormat") or links.ALL}
        links.Telemetry(made).close()                                # says what is wrong with it
        drones._write(drones.folder() / "telemetry.json", made)
        return {"telemetry": made}
    raise ValueError(f"unknown: {what!r}")
