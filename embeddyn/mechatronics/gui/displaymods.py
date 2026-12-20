"""The Lab's display editor ("+ Display", displaybuilder.js): a display module by hand, its controller chip, the parts on
it, its connector and its 3-D look, saved as a ``<id>.display.yaml`` that boards use as the part kind ``display:<id>``
(boardkit/displays.py)."""
from __future__ import annotations

import base64
import binascii
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from ..boardkit import displays
from ..boardkit.kinds import KINDS
from .boards import library_list

_work: tempfile.TemporaryDirectory | None = None


def _uploads() -> Path:
    """Model files chosen in the editor and not saved yet."""
    global _work
    if _work is None or not Path(_work.name).is_dir():
        _work = tempfile.TemporaryDirectory(prefix="embeddyn-displays-")
    return Path(_work.name)


def _kinds() -> dict[str, list[dict[str, Any]]]:
    usable = [k for k in KINDS.values() if not k.id.startswith(displays.PREFIX)]
    return {"controllers": [k.as_dict() for k in usable if k.group == "Displays" and k.id != "platform_display"],
            "parts": [k.as_dict() for k in usable if k.group != "Displays" and k.id != "picture"]}


def status() -> dict[str, Any]:
    displays.register()
    return {"displays": displays.listing(), "folder": str(displays.displays_dir()), "libraries": library_list(), **_kinds(),
            "models": list(displays.MODELS)}


def _where(body: dict[str, Any]) -> tuple[Path | None, str]:
    """The folder a module's model file is in (an upload, else beside the saved module) and the address that serves it."""
    doc = displays.normal(body.get("doc") or {})
    model, upload = doc.get("model"), str(body.get("upload") or "")
    if not model:
        return None, ""
    query: dict[str, Any] = {"scale": model["scale"], "rotate": ",".join(f"{v:g}" for v in model["rotate"]),
                             "offset": ",".join(f"{v:g}" for v in model["offset"])}
    if upload and (_uploads() / Path(upload).name).is_file():
        return _uploads(), "/api/display-model?" + urlencode({"upload": Path(upload).name, **query})
    saved = displays.path_of(str(body.get("id") or doc["id"]))
    if saved is not None and (saved.parent / model["file"]).is_file():
        return saved.parent, "/api/display-model?" + urlencode({"id": saved.name[: -len(displays.SUFFIX)], **query})
    return saved.parent if saved else None, ""


def open_module(display_id: str) -> dict[str, Any]:
    displays.register()
    path = displays.path_of(display_id)
    if path is None:
        raise ValueError(f"no display module {display_id!r}")
    doc = displays.read(path)
    folder, url = _where({"doc": doc, "id": display_id})
    return {"doc": doc, "file": str(path), "mine": displays.owner_of(path) is not None, **displays.preview(doc, folder, url)}


def preview(body: dict[str, Any]) -> dict[str, Any]:
    displays.register()
    folder, url = _where(body)
    return displays.preview(body.get("doc") or {}, folder, url)


def upload(body: dict[str, Any]) -> dict[str, Any]:
    """{name, data (base64)}: a model file for the module being edited, read once to see that embeddyn can draw it."""
    name = Path(str(body.get("name") or "")).name
    if not name.lower().endswith((*displays.MODELS, ".zip")):
        raise ValueError(f"{name or 'the file'}: embeddyn reads {', '.join(displays.MODELS)} (STEP: export VRML or STL from the CAD program)")
    try:
        data = base64.b64decode(str(body.get("data") or ""), validate=True)
    except binascii.Error:
        raise ValueError("the file did not arrive whole") from None
    if name.lower().endswith(".zip"):                     # a zipped model: the model inside it
        import io
        import zipfile
        with zipfile.ZipFile(io.BytesIO(data)) as packed:
            inner = next((n for n in packed.namelist() if n.lower().endswith(displays.MODELS)), None)
            if inner is None:
                raise ValueError(f"{name}: no model file inside")
            name, data = Path(inner).name, packed.read(inner)
    scene = displays.mesh_scene(displays.read_model(name, data), displays.default_scale(name), [0, 0, 0], [0, 0, 0])
    (_uploads() / name).write_bytes(data)
    return {"upload": name, "scale": displays.default_scale(name), "box": scene["box"], "triangles": scene["triangles"]}


def model(query: dict[str, str]) -> dict[str, Any]:
    """The model for the 3-D views: of a saved module (id) or an upload, turned and scaled as the query says."""
    def numbers(text: str | None) -> list[float] | None:
        return [float(v) for v in text.split(",")] if text else None

    doc: dict[str, Any] = {}
    if query.get("upload"):
        folder, name = _uploads(), Path(query["upload"]).name
    else:
        path = displays.path_of(query.get("id", ""))
        if path is None:
            raise ValueError(f"no display module {query.get('id', '')!r}")
        doc = displays.read(path)
        if not doc.get("model"):
            raise ValueError(f"{doc['id']} has no model file")
        folder, name = path.parent, doc["model"]["file"]
    given = doc.get("model") or {}
    setting = {"file": name, "scale": float(query.get("scale") or given.get("scale") or displays.default_scale(name)),
               "rotate": numbers(query.get("rotate")) or given.get("rotate") or [0, 0, 0],
               "offset": numbers(query.get("offset")) or given.get("offset") or [0, 0, 0]}
    return displays.load_model({"model": setting}, folder)


def save(body: dict[str, Any]) -> dict[str, Any]:
    upload = str(body.get("upload") or "")
    data = None
    if upload and (_uploads() / Path(upload).name).is_file():
        data = (Path(upload).name, (_uploads() / Path(upload).name).read_bytes())
    library = body.get("library")
    path = displays.save(body.get("doc") or {}, None if library is None else str(library), data)
    return {"saved": str(path), "id": path.name[: -len(displays.SUFFIX)], **status()}


def delete(body: dict[str, Any]) -> dict[str, Any]:
    path = displays.delete(str(body.get("id") or ""))
    return {"deleted": str(path), **status()}
