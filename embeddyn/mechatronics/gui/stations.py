"""Other computers of the private network in the Hardware and Bench workspaces: their list, ports here for what is plugged in there, flashing,
and this computer as a station for others. The page never gets a key, but for the pairing line of this computer when somebody shares it."""
from __future__ import annotations

import base64
import binascii
import threading
from collections import deque
from typing import Any

from ..stations import agent, client

_own: agent.Station | None = None
_lines: list[str] = []
_said: deque[str] = deque(maxlen=30)
_lock = threading.Lock()


def now() -> dict[str, Any]:
    return {"stations": client.known(), "forwards": [f.as_dict() for f in list(client.forwards.values()) if f.what != "bench"],
            "sharing": {"on": _own is not None, "pairing": list(_lines), "firewall": agent.firewall([s.getsockname()[0] for s in _own.listeners], agent.PORT) if _own else "", "said": list(_said), "users": dict(_own.users) if _own else {}}}


def share(on: bool, fresh: bool = False) -> None:
    global _own
    with _lock:
        if _own is not None:
            _own.close()
            _own = None
            _lines.clear()
        if on:
            _own, lines = client.serve(fresh=fresh, say=_said.append)
            _lines.extend(lines)


def stop_all() -> None:
    share(False)
    client.close_all()


def do(body: dict[str, Any]) -> dict[str, Any]:
    what, name, device = str(body.get("do") or "state"), str(body.get("station") or ""), str(body.get("device") or "")
    try:
        if what == "state":
            return now()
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
        if what == "close":
            if (f := client.forwards.get(str(body.get("id")))) is not None:
                f.close()
            return now()
        if what == "flash":
            data = base64.b64decode(str(body.get("data") or ""), validate=True)
            return client.flash(name, str(body.get("file") or ""), data, chip=str(body.get("chip") or ""), probe=device, board=str(body.get("board") or ""),
                                offset=str(body.get("offset") or ""), keep=bool(body.get("keep")))
        if what == "share":
            share(bool(body.get("on")), bool(body.get("fresh")))
            return now()
    except client.StationError as error:
        raise ValueError(str(error)) from error
    except binascii.Error as error:
        raise ValueError("the file did not arrive whole") from error
    raise ValueError(f"no such thing to do: {what!r}")
