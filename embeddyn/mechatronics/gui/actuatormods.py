"""The Lab's actuator designer ("+ Actuator…", actuatorbuilder.js): an actuator from its datasheet values, what drives it
on a board and its wires, saved as ``<id>.actuator.yaml`` (boardkit/actuators.py). Boards use it as the part kind
``actuator:<id>``, the schematic as a part of its own (parts.py)."""
from __future__ import annotations

from typing import Any

from ..boardkit import actuators
from .boards import library_list


def status() -> dict[str, Any]:
    actuators.register()
    return {"actuators": actuators.listing(), "folder": str(actuators.actuators_dir()), "libraries": library_list(),
            "drives": [k.as_dict() for k in actuators.drive_kinds()], "modes": list(actuators.MODES)}


def open_actuator(actuator_id: str) -> dict[str, Any]:
    actuators.register()
    path = actuators.path_of(actuator_id)
    if path is None:
        raise ValueError(f"no actuator {actuator_id!r}")
    doc = actuators.read(path)
    return {"file": str(path), "mine": actuators.owner_of(path) is not None, **actuators.preview(doc)}


def preview(body: dict[str, Any]) -> dict[str, Any]:
    actuators.register()
    return actuators.preview(body.get("doc") or {})


def save(body: dict[str, Any]) -> dict[str, Any]:
    library = body.get("library")
    path = actuators.save(body.get("doc") or {}, None if library is None else str(library))
    return {"saved": str(path), "id": path.name[: -len(actuators.SUFFIX)], **status()}


def delete(body: dict[str, Any]) -> dict[str, Any]:
    path = actuators.delete(str(body.get("id") or ""))
    return {"deleted": str(path), **status()}
