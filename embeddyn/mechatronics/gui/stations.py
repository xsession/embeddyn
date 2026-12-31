"""Other computers of the private network in the Hardware and Bench workspaces: their list, ports here for what is plugged in there, flashing,
and this computer as a station for others. The page never gets a key, but for the pairing line of this computer when somebody shares it."""
from __future__ import annotations

import base64
import binascii
import threading
import time
from collections import deque
from typing import Any

from ..stations import agent, client

_own: agent.Station | None = None
_lines: list[str] = []
_said: deque[str] = deque(maxlen=30)
_lock = threading.Lock()


def now() -> dict[str, Any]:
    at = [s.getsockname()[:2] for s in _own.listeners] if _own else []
    return {"stations": client.known(), "forwards": [f.as_dict() for f in list(client.forwards.values()) if f.what != "bench" and not any(p.way is f for p in list(client.plugs.values()))],
            "plugs": [p.as_dict() for p in list(client.plugs.values())],
            "sharing": {"on": _own is not None, "pairing": list(_lines), "at": [f"{host}:{port}" for host, port in at], "settings": client.own_settings(),
                        "firewall": agent.firewall([host for host, _ in at], at[0][1]) if at else "", "said": list(_said), "users": dict(_own.users) if _own else {}}}


def _say(text: str) -> None:
    _said.append(f"{time.strftime('%H:%M:%S')} {text}")


def share(on: bool, fresh: bool = False, settings: dict[str, Any] | None = None) -> None:
    """Starts or ends the station of this computer; with ``fresh`` it starts again with a new key. ``settings`` are kept for the next time."""
    global _own
    with _lock:
        how = client.own_settings(settings) if on else {}            # what is wrong with them is said before anything ends
        if _own is not None:
            _own.close()
            _own = None
            _lines.clear()
            _say("not shared any more")
        if on:
            _own, lines = client.serve(how["listen"], how["port"], client.parse_shared(how["shared"]), fresh, _say)
            _lines.extend(lines)
            _say(f"shared at {', '.join(now()['sharing']['at'])}{' with a new key' if fresh else ''}")


def stop_all() -> None:
    share(False)
    client.close_all()


def do(body: dict[str, Any]) -> dict[str, Any]:
    what, name, device = str(body.get("do") or "state"), str(body.get("station") or ""), str(body.get("device") or "")
    try:
        if what == "state":
            return now()
        if what == "addresses":                                      # of this computer in its VPN; asking for them takes a moment on Windows
            return {"addresses": agent.vpn_addresses()}
        if what == "peers":
            return {"peers": client.peers()}
        if what == "add":
            return {**client.add(str(body.get("name") or ""), str(body.get("where") or ""), str(body.get("python") or "")), **now()}
        if what == "remove":
            client.remove(name)
            return now()
        if what == "forward":
            made = client.forward(name, device, str(body.get("title") or ""), str(body.get("chip") or ""))
            return {"made": [f.as_dict() for f in made], **now()}
        if what == "usb":
            return {**client.whole_usb(name, str(body.get("bus") or "")), **now()}
        if what == "lend":
            return {"bus": client.lend(name, device), "impossible": client.plug_impossible(), **now()}
        if what == "plug":
            return {"plug": client.Plug(name, str(body.get("bus") or ""), device, str(body.get("title") or device)).as_dict(), **now()}
        if what == "unplug":
            client.unplug(str(body.get("id")))
            return now()
        if what == "close":
            if (f := client.forwards.get(str(body.get("id")))) is not None:
                f.close()
            return now()
        if what == "flash":
            data = base64.b64decode(str(body.get("data") or ""), validate=True)
            return client.flash(name, str(body.get("file") or ""), data, chip=str(body.get("chip") or ""), probe=device, board=str(body.get("board") or ""),
                                offset=str(body.get("offset") or ""), keep=bool(body.get("keep")))
        if what == "share":
            share(bool(body.get("on")), bool(body.get("fresh")), body.get("settings"))
            return now()
    except client.StationError as error:
        raise ValueError(str(error)) from error
    except binascii.Error as error:
        raise ValueError("the file did not arrive whole") from error
    raise ValueError(f"no such thing to do: {what!r}")
