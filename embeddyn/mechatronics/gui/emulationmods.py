"""The Lab's emulation assigner ("+ Emulation…", emulationbuilder.js): a Renode platform, its firmware and which of its
pins, analog inputs, variables and consoles are a component's signals, saved as ``<id>.emulation.yaml``
(boardkit/emulations.py). The schematic uses it as the part ``emulation_<id>`` (parts.py)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..boardkit import chips, emulations
from .boards import library_list


def status() -> dict[str, Any]:
    return {"emulations": emulations.listing(), "folder": str(emulations.emulations_dir()), "libraries": library_list(),
            "whats": [{"id": k, **v} for k, v in emulations.WHATS.items()], "formats": list(emulations.FORMATS),
            "renode": chips.platforms_root() is not None}


def platforms() -> dict[str, Any]:
    """Every chip and board Renode can run, for the platform search."""
    return {"platforms": chips.library()}


def _doc(body: dict[str, Any]) -> dict[str, Any]:
    doc = dict(body.get("doc") or {})
    if body.get("folder"):
        doc["_folder"] = str(body["folder"])
    return doc


def open_emulation(emulation_id: str) -> dict[str, Any]:
    path = emulations.path_of(emulation_id)
    if path is None:
        raise ValueError(f"no emulation {emulation_id!r}")
    doc = emulations.read(path)
    return {"file": str(path), "folder": str(path.parent), "mine": emulations.owner_of(path) is not None, **emulations.preview(doc)}


def preview(body: dict[str, Any]) -> dict[str, Any]:
    return emulations.preview(_doc(body))


def trial(body: dict[str, Any]) -> dict[str, Any]:
    return emulations.trial(_doc(body), float(body.get("seconds") or 0.5))


def save(body: dict[str, Any]) -> dict[str, Any]:
    library = body.get("library")
    path = emulations.save(_doc(body), None if library is None else str(library))
    return {"saved": str(path), "id": path.name[: -len(emulations.SUFFIX)], "folder": str(path.parent), **status()}


def delete(body: dict[str, Any]) -> dict[str, Any]:
    path = emulations.delete(str(body.get("id") or ""))
    return {"deleted": str(path), **status()}


def node(body: dict[str, Any]) -> dict[str, Any]:
    """A schematic instance of the emulation made again from its file (after an edit): {spec, ports, signals}."""
    from .document import instance_ports
    from .parts import EMULATION_PART, instantiate_part
    made = instantiate_part(EMULATION_PART + str(body.get("id") or ""), str(body.get("node") or "x"),
                            Path(str(body.get("root") or ".")), dict(body.get("signals") or {}))
    return {"spec": made["node"]["spec"], "ports": made["node"]["ports"], "signals": made["signals"]}
