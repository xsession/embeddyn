"""Exact 3-D boards: the bare board cut from its outline and holes, its faces painted from the copper, mask, silk
and finish, and the parts as KiCad 3-D models or generated bodies, from Gerber/drill/placement files or a
.kicad_pcb. ``scene`` builds it, ``glb`` writes it for Blender, ``render`` draws a picture without a browser; the
Lab draws it live (gui/static/exact3d.js). See docs/guides/pcb-files.md."""
from __future__ import annotations

from typing import Any

__all__ = ["Look", "Scene", "from_files", "from_kicad", "link", "payload", "to_json"]


def __getattr__(name: str) -> Any:                         # on demand: geometry and vrml work without Pillow, scene does not
    if name in __all__:
        from . import scene
        return getattr(scene, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
