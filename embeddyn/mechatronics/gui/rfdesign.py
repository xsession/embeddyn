"""The Lab's RF design page (rfdesign.js): designs kept as ``<id>.rf.yaml`` in your own folder (``$EMBEDDYN_RF_DIR``, else ``rf/`` in the
Studio's data folder), and the examples that come with embeddyn. The computing is done by :mod:`embeddyn.rf.design.service`."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

from ...rf.design import library, service, synth
from ...rf.design import system as rfsystem

SUFFIX = ".rf.yaml"
EXAMPLES = Path(service.__file__).parent / "examples"
_ID = re.compile(r"^[a-z0-9][a-z0-9_]*$")
_FILE = re.compile(r"^[^/\\\x00-\x1f.][^/\\\x00-\x1f]*\.s[1-8]p$", re.I)
KEEP = ("name", "text", "z0", "temperature", "substrate", "sweep", "variables", "tolerance", "distribution", "ports", "parts", "goals", "files", "budget", "layout")


def folder() -> Path:
    configured = os.environ.get("EMBEDDYN_RF_DIR")
    if configured:
        return Path(configured).expanduser()
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir / "rf"


def files() -> dict[str, Path]:
    """Id → file; your own hide an example of the same name."""
    out: dict[str, Path] = {}
    for place in (folder(), EXAMPLES):
        for path in sorted(place.glob(f"*{SUFFIX}")) if place.is_dir() else ():
            out.setdefault(path.name[: -len(SUFFIX)], path)
    return out


def mine(path: Path) -> bool:
    return path.resolve().parent == folder().resolve()


def read(path: Path) -> dict[str, Any]:
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise ValueError(f"{path}: {error}") from error
    if not isinstance(doc, dict):
        raise ValueError(f"{path}: not an RF design")
    return {**doc, "id": path.name[: -len(SUFFIX)]}


def shelf() -> Path:
    """Your own S-parameter files of parts, for every design."""
    return folder() / "parts"


def kept() -> list[str]:
    return sorted(p.name for p in shelf().iterdir() if p.is_file() and _FILE.match(p.name)) if shelf().is_dir() else []


def part_file(name: str) -> dict[str, Any]:
    if name not in kept():
        raise ValueError(f"no part file {name!r}")
    return {"name": name, "text": (shelf() / name).read_text(encoding="utf-8", errors="replace")}


def keep(body: dict[str, Any]) -> dict[str, Any]:
    name, text = str(body.get("name") or ""), str(body.get("text") or "")
    if not _FILE.match(name):
        raise ValueError(f"{name!r}: a part file ends with .s1p to .s8p and has no folder in its name")
    service.tool("file", {"name": name, "text": text})                    # refuse what cannot be read back
    if name in kept() and not body.get("replace") and part_file(name)["text"] != text:
        return {"exists": name}
    shelf().mkdir(parents=True, exist_ok=True)
    (shelf() / name).write_text(text, encoding="utf-8")
    return {"library": kept()}


def status() -> dict[str, Any]:
    rows = []
    for key, path in files().items():
        row = {"id": key, "name": key, "file": str(path), "mine": mine(path)}
        try:
            row["name"] = str(read(path).get("name") or key)
        except ValueError as error:
            row["error"] = str(error)
        rows.append(row)
    return {"designs": rows, "folder": str(folder()), "parts": service.PARTS, "shapes": list(synth.SHAPES), "bands": list(synth.BANDS),
            "series": list(synth.E_SERIES), "schemes": list(rfsystem.CONSTELLATIONS), "chips": list(library.CHIPS), "standards": library.STANDARDS, "library": kept()}


def open_design(key: str) -> dict[str, Any]:
    path = files().get(key)
    if path is None:
        raise ValueError(f"no RF design {key!r}")
    return {"doc": read(path), "file": str(path), "mine": mine(path)}


def run(body: dict[str, Any]) -> dict[str, Any]:
    f = body.get("f")
    return service.simulate(body.get("doc") or {}, float(f) if f else None)


def act(body: dict[str, Any]) -> dict[str, Any]:
    return service.act(str(body.get("action")), body.get("doc") or {}, body.get("args") or {})


def tool(body: dict[str, Any]) -> dict[str, Any]:
    return service.tool(str(body.get("tool")), body.get("args") or {})


def save(body: dict[str, Any]) -> dict[str, Any]:
    doc = dict(body.get("doc") or {})
    key = str(doc.get("id") or "").strip()
    if not _ID.match(key):
        raise ValueError(f"the id {key!r}: small letters, digits and _")
    service.Circuit(doc)                                      # refuse what cannot be read back
    place = folder()
    place.mkdir(parents=True, exist_ok=True)
    path = place / f"{key}{SUFFIX}"
    if path.exists() and not body.get("replace"):
        return {"exists": str(path)}
    text = "# An RF design of embeddyn (RF / EMC workspace, Design).\n" + yaml.safe_dump({k: doc[k] for k in KEEP if doc.get(k) not in (None, "", [], {})}, sort_keys=False, allow_unicode=True)
    fresh = path.with_suffix(".tmp")
    fresh.write_text(text, encoding="utf-8")
    fresh.replace(path)
    return {"saved": str(path), "id": key, **status()}


def delete(body: dict[str, Any]) -> dict[str, Any]:
    path = files().get(str(body.get("id") or ""))
    if path is None:
        raise ValueError("no such design")
    if not mine(path):
        raise ValueError("it comes with embeddyn: it is not deleted here")
    path.unlink()
    return {"deleted": str(path), **status()}
