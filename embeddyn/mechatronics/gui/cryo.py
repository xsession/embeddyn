"""The Lab's Cryo workspace (static/cryo.js): cryostats as files, and what is worked out of them (mechatronics/cryo/).

A design is ``<name>.cryo.yaml`` in ``$EMBEDDYN_CRYO_DIR``, else ``~/.local/share/embeddyn/cryo``."""
from __future__ import annotations

import base64
import os
import re
from pathlib import Path
from typing import Any

import yaml

from ..cryo import build, coolers, drawings, lines, magnet, materials, ready, study, thermal


def folder() -> Path:
    given = os.environ.get("EMBEDDYN_CRYO_DIR")
    return Path(given) if given else Path.home() / ".local" / "share" / "embeddyn" / "cryo"


def path_of(name: Any) -> Path:
    text = str(name or "").strip()
    if not re.fullmatch(r"[^\W_][\w .,+-]{0,79}", text):
        raise ValueError("a design needs a name of letters, digits, spaces and . , + - _")
    return folder() / f"{text}.cryo.yaml"


def names() -> list[str]:
    here = folder()
    return sorted((p.name.removesuffix(".cryo.yaml") for p in here.glob("*.cryo.yaml")), key=str.casefold) if here.is_dir() else []


def read(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise LookupError(f"there is no design {path.name.removesuffix('.cryo.yaml')!r}")
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or "stages" not in doc:
        raise ValueError(f"{path.name} is no cryostat")
    return doc


def written(doc: dict[str, Any]) -> str:
    return yaml.safe_dump({"schema": "embeddyn.cryo/1", **{k: v for k, v in doc.items() if k != "schema"}}, sort_keys=False, allow_unicode=True)


def do(body: dict[str, Any]) -> dict[str, Any]:
    what = body.get("do")
    if what == "list":
        return {"designs": names(), "folder": str(folder()), "ready": ready.cards(), "materials": materials.table(), "surfaces": {k: v[1] for k, v in materials.EMISSIVITY.items()},
                "coolers": {k: {"title": c["title"], "kw": c["kw"], "basis": c["basis"]} for k, c in coolers.COOLERS.items()}, "wires": {k: {f: w.get(f) for f in ("title", "text", "rf", "lead")} for k, w in lines.WIRES.items()},
                "superconductors": {k: w["title"] for k, w in magnet.WIRES.items()}}
    if what == "ready":
        return {"design": ready.design(str(body.get("id")))}
    if what == "open":
        return {"design": read(path_of(body.get("name")))}
    if what == "save":
        doc, path = body.get("design"), path_of(body.get("name"))
        thermal.checked(doc)
        if path.exists() and not body.get("over"):
            return {"exists": True}
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}")
        part.write_text(written(doc), encoding="utf-8")
        part.replace(path)
        return {"saved": str(path)}
    if what == "study":
        return study.study(body.get("design"), bool(body.get("deep")))
    if what == "csv":
        return {"text": build.as_csv(study.study(body.get("design"), False)["parts"])}
    if what == "drawings":
        why = drawings.can(body.get("design") or {})
        return {"none": why} if why else drawings.sheets(body["design"])
    if what == "drawings_zip":
        return {"zip": base64.b64encode(drawings.pack(body.get("design") or {})).decode()}
    raise ValueError(f"unknown: {what!r}")
