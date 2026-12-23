"""The pin configurator's board builder and the Lab's boards, kept the same.

A plan file (``.zpinproj``) holds the builder's drawing: the parts around the chip, and at which pin each of their
signals is. A board of the Lab holds the same as parts with roles. :func:`sync` compares the two with what they had in
common the last time (``pins.json`` beside the board): what only one side changed goes to the other; where both changed
the same thing, the side that was saved last wins and that is told. What only one side knows (a part without a model, the
place of a wire in the drawing, a colour on the board) stays there, untouched.
"""
from __future__ import annotations

import copy
import functools
import json
import os
import re
from pathlib import Path
from typing import Any

import yaml

from .. import lvglkit
from ..boardkit import displays, library, sensors, spec
from ..boardkit.kinds import KINDS
from . import boards, lvglscreens, pinlink, pins

LINK = "pins.json"                                          # beside board.yaml: {"plan": path, "synced": {part: fields}}
BUSES = ("i2c", "spi", "uart", "bus")
MARKED = ("address", "width", "height")                     # options that both sides have


# --- the parts both sides know ----------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def _catalogue() -> list[dict[str, Any]]:
    home = pins.home()
    file = home / "web" / "board-parts.json" if home else None
    return json.loads(file.read_text(encoding="utf-8")) if file and file.is_file() else []


def _model(device: dict[str, Any]) -> dict[str, Any] | None:
    """What the device is in the Lab: {kind, roles: {signal: role}, options}, or None when it has no model of it."""
    lab = device.get("lab")
    if not lab:
        same = [p for p in _catalogue() if p.get("lab") and device.get("compatible") and p["compatible"] == device["compatible"]]
        lab = next((p["lab"] for p in same if p["bus_family"] == device.get("bus_family")), same[0]["lab"] if same else None)
    if not lab:
        name = str(device.get("compatible") or "").split(",")[-1].replace("-", "").upper()
        lab = {"kind": "sensor", "options": {"chip": name}} if name and name in sensors.table() else None
    if not lab or lab.get("kind") not in KINDS:
        return None
    return {"kind": lab["kind"], "roles": {k.upper(): v for k, v in (lab.get("roles") or {}).items()}, "options": dict(lab.get("options") or {})}


def _number(value: Any) -> int | None:
    try:
        return int(str(value), 0)
    except (TypeError, ValueError):
        return None


def _marked(kind: str) -> set[str]:
    names = {o.name for o in KINDS[kind].options} | {r.name for r in KINDS[kind].roles}
    return {name for name in MARKED if name in names}


def _bus_role(kind: str) -> str:
    return next((r.name for r in KINDS[kind].roles if r.what in BUSES), "")


def _of_device(device: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    """The part as the drawing has it, field by field."""
    at, fields = device.get("at") or {}, {}
    for signal, role in model["roles"].items():
        fields[f"pin {role}"] = at.get(signal) or None
    if _bus_role(model["kind"]):
        fields["bus"] = str(device.get("bus") or "").lower() or None
    for name in _marked(model["kind"]):
        fields[name] = _number(device.get(name))
    return fields


def _of_part(part: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    """The same fields as the Lab's board has them."""
    kind, own, fields = model["kind"], part.get("pins") or {}, {}
    first = KINDS[kind].roles[0].name if KINDS[kind].roles else ""
    for role in model["roles"].values():
        fields[f"pin {role}"] = str(own.get(role) or (part.get("pin") if role == first else "") or "") or None
    if role := _bus_role(kind):
        fields["bus"] = str(own.get(role) or part.get(role) or "").lower() or None
    for name in _marked(kind):
        fields[name] = _number(own.get(name) or part.get(name))
    return fields


def _bare(pin: Any) -> str:
    """ "PA13/SWDIO", "PA13-SWDIO" and "PA13" are one pin."""
    return re.split(r"[-/ (]", str(pin or "").upper())[0]


def _same(field: str, one: Any, other: Any) -> bool:
    return _bare(one) == _bare(other) if field.startswith("pin ") else one == other


def _write_part(part: dict[str, Any], kind: str, field: str, value: Any) -> None:
    if field.startswith("pin ") or field == "bus":
        role = field[4:] if field.startswith("pin ") else _bus_role(kind)
        first = KINDS[kind].roles[0].name == role
        if role == "pin" or (first and "pin" in part):
            part.pop("pin", None)
            if value:
                part["pin"] = value
            return
        own = part.setdefault("pins", {})
        own.pop(role, None)
        if value:
            own[role] = value
        if not own:
            del part["pins"]
    elif value is None:
        part.pop(field, None)
    else:
        part[field] = f"0x{value:02X}" if field == "address" else value


def _write_device(device: dict[str, Any], model: dict[str, Any], field: str, value: Any) -> None:
    if field.startswith("pin "):
        signal = next(s for s, role in model["roles"].items() if role == field[4:])
        at = device.setdefault("at", {})
        at.pop(signal, None)
        if value:
            at[signal] = value
    elif field == "address":
        device["address"] = "" if value is None else f"0x{value:02x}"
    elif field == "bus":
        device["bus"] = value or ""
    elif value:
        device[field] = value


def _new_part(device: dict[str, Any], model: dict[str, Any], fields: dict[str, Any]) -> dict[str, Any]:
    part: dict[str, Any] = {"id": device["id"], "kind": model["kind"], "label": str(device.get("display") or device["id"]), **copy.deepcopy(model["options"])}
    for field, value in fields.items():
        if value is not None:
            _write_part(part, model["kind"], field, value)
    return part


def _new_device(part: dict[str, Any], taken: set[str]) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """A part that was added in the Lab, as the builder's device: the known part of its kind (and chip)."""
    bus = str((part.get("pins") or {}).get(_bus_role(part["kind"])) or "").lower()
    fits = [p for p in _catalogue() if (p.get("lab") or {}).get("kind") == part["kind"]
            and ("chip" not in (p["lab"].get("options") or {}) or str(p["lab"]["options"]["chip"]).upper() == str(part.get("chip") or "").upper())]
    fits.sort(key=lambda p: not (p["bus_family"] and re.sub(r"^lp|^us", "u", bus).startswith(p["bus_family"][:3])))
    if not fits or part["id"] in taken:
        return None
    entry = copy.deepcopy(fits[0])
    signals = list(entry["required_signals"])
    supply = [s for s in ("VCC", "GND") if s not in signals]
    device = {**entry, "id": part["id"], "display": str(part.get("label") or entry["display"]), "bus": "", "required_signals": signals,
              "pins": [s.upper() for s in signals] + supply, "at": {}, "fresh": True}
    model = _model(device)
    if model is None:
        return None
    for field, value in _of_part(part, model).items():
        if value is not None:
            _write_device(device, model, field, value)
    return device, model


# --- merging ----------------------------------------------------------------------------------------------------------
def merge(plan: dict[str, Any], raw: dict[str, Any], synced: dict[str, Any], side: str) -> dict[str, Any]:
    """Bring the drawing in ``plan`` and the board ``raw`` together (both are changed). ``side``: whose word counts where
    both changed the same thing, ``plan`` or ``board``. Returns {synced, plan, board: whether each changed, notes}."""
    displays.register()
    drawing = plan.setdefault("builder", {})
    devices = drawing.setdefault("external_devices", [])
    parts = raw.setdefault("parts", [])
    models = {str(d["id"]): m for d in devices if (m := _model(d))}
    notes, common, changed = [], {}, {"plan": False, "board": False}
    by_part = {str(p.get("id")): p for p in parts}

    for device in [d for d in devices if str(d["id"]) in models]:
        name, model = str(device["id"]), models[str(device["id"])]
        here, part, was = _of_device(device, model), by_part.get(name), synced.get(name)
        if part is not None and part.get("kind") != model["kind"]:
            notes.append(f"{name}: the Lab's board has another part of that name, left alone")
            continue
        if part is None:
            if was is not None:                             # taken away in the Lab
                devices.remove(device)
                (plan.get("external_device_states") or {}).pop(name, None)
                drawing["manual_connections"] = [w for w in drawing.get("manual_connections") or [] if w.get("device_id") != name]
                changed["plan"] = True
                notes.append(f"{device.get('display') or name} was removed in the Lab")
                continue
            missing = [r.title or r.name for r in KINDS[model["kind"]].roles if r.required and r.name in {*model["roles"].values(), _bus_role(model["kind"])}
                       and not here.get("bus" if r.name == _bus_role(model["kind"]) else f"pin {r.name}")]
            if missing:
                notes.append(f"{device.get('display') or name} comes to the Lab once it is wired ({', '.join(missing)})")
                continue
            parts.append(_new_part(device, model, here))
            changed["board"] = True
            common[name] = here
            continue
        there, both = _of_part(part, model), {}
        for field in here:
            mine, theirs = here[field], there[field]
            if _same(field, mine, theirs):
                both[field] = mine
                continue
            if field in MARKED and was is None and (mine is None or theirs is None):
                both[field] = mine if theirs is None else theirs          # one side has only never said it
            elif was is not None and _same(field, mine, was.get(field)):
                both[field] = theirs
            elif was is not None and _same(field, theirs, was.get(field)):
                both[field] = mine
            else:
                both[field] = mine if side == "plan" else theirs
                notes.append(f"{name} {field.removeprefix('pin ')}: {mine or 'open'} in the pin plan, {theirs or 'open'} in the Lab; now {both[field] or 'open'}")
            if not _same(field, both[field], theirs):
                _write_part(part, model["kind"], field, both[field])
                changed["board"] = True
            if not _same(field, both[field], mine):
                _write_device(device, model, field, both[field])
                if field == "bus":
                    plan.setdefault("external_device_states", {})[name] = {"selected": True, "bus": both[field] or ""}
                changed["plan"] = True
        common[name] = both

    known = {str(d["id"]) for d in [*devices, *(drawing.get("mcu_modules") or [])]}
    for part in list(parts):
        name = str(part.get("id"))
        if name in known or part.get("kind") not in KINDS:
            continue
        if name in synced:                                  # taken away in the builder
            parts.remove(part)
            changed["board"] = True
            notes.append(f"{part.get('label') or name} was removed in the board builder")
            continue
        made = _new_device(part, known)
        if made is None:
            notes.append(f"{part.get('label') or name} ({KINDS[part['kind']].title}) is only on the Lab's board: the builder has no such part")
            continue
        device, model = made
        devices.append(device)
        plan.setdefault("external_device_states", {})[name] = {"selected": True, "bus": device["bus"]}
        common[name] = _of_part(part, model)
        changed["plan"] = True
    for device in devices:
        if str(device["id"]) not in models and str(device["id"]) not in common:
            notes.append(f"{device.get('display') or device['id']} has no model in the Lab: it stays in the pin plan only")
    if changed["plan"]:
        drawing["from"] = "lab"                             # the builder draws the wires from the pin names
    return {"synced": common, **changed, "notes": notes}


# --- files ------------------------------------------------------------------------------------------------------------
def _link(folder: Path) -> dict[str, Any]:
    try:
        return json.loads((folder / LINK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _keep(folder: Path, plan: Path, synced: dict[str, Any]) -> None:
    fresh = folder / (LINK + ".new")
    fresh.write_text(json.dumps({"plan": str(plan), "synced": synced}, indent=1) + "\n", encoding="utf-8")
    os.replace(fresh, folder / LINK)


def _raw(folder: Path) -> dict[str, Any]:
    return yaml.safe_load((folder / spec.FILE).read_text(encoding="utf-8")) or {}


def _own_folder(board_id: str) -> Path | None:
    """The folder of a board that is the user's to change."""
    row = next((r for r in library.listing() if r["id"] == board_id and r["mine"]), None)
    return Path(row["folder"]) if row else None


def _linked(plan_path: Path) -> Path | None:
    """The board that belongs to a plan file."""
    for folder in library.folders():
        named = _link(folder).get("plan")
        if named and Path(named).resolve() == plan_path.resolve() and (folder / spec.FILE).is_file() and library.owner_of(folder) is not None:
            return folder
    return None


def _free_id(name: str) -> str:
    from ..devboards import BY_ID
    wanted = spec.identifier(name)
    wanted = wanted if wanted[0].isalpha() else f"b_{wanted}"
    taken = {r["id"] for r in library.listing()} | set(BY_ID)
    return wanted if wanted not in taken else next(f"{wanted}_{n}" for n in range(2, 1000) if f"{wanted}_{n}" not in taken)


def _answer(folder: Path, plan_path: Path, result: dict[str, Any], **more: Any) -> dict[str, Any]:
    raw = _raw(folder)
    return {"board": str(raw.get("id")), "part": f"devboard_{raw.get('id')}", "name": str(raw.get("name") or raw.get("id")), "folder": str(folder),
            "plan": str(plan_path), "notes": result["notes"], "board_changed": result["board"], "plan_changed": result["plan"], **more}


def _bring(folder: Path, raw: dict[str, Any], plan_path: Path, plan: dict[str, Any], side: str, synced: dict[str, Any], new: bool = False) -> dict[str, Any]:
    result = merge(plan, raw, synced, side)
    if result["board"] or new:
        library.save(raw, folder=folder)                    # refuses what the Lab could not build, before anything is written
    if result["plan"] or new:
        pinlink.save_plan(plan_path, plan)
    if result["synced"] != synced or new or _link(folder).get("plan") != str(plan_path):
        _keep(folder, plan_path, result["synced"])
    return result


# --- what the pages ask for -------------------------------------------------------------------------------------------
def to_lab(body: dict[str, Any], designer: Any = None) -> dict[str, Any]:
    """The builder's board as a board of the Lab, made or brought up to date. With ``part`` the screens of that display
    are opened in the UI designer (:func:`design`)."""
    document = dict(body["document"])
    drawing = document.setdefault("builder", {})
    path = Path(str(body["path"])).expanduser() if body.get("path") else None
    folder = (_linked(path) if path else None) or (_own_folder(str(drawing["board"])) if drawing.get("board") else None)
    if path is None and folder is not None:
        drawing.pop("board", None)                          # a drawing without a file is a new board, never one that exists
        folder = None
    new = folder is None
    if new:
        name = str(drawing.get("name") or document.get("board_id") or "Board")
        board_id = _free_id(name)
        folder = library.home() / board_id
        raw: dict[str, Any] = {"id": board_id, "name": name, "mcu": str(document.get("soc") or ""), "parts": []}
        path = path or folder / "pins.zpinproj"
        synced: dict[str, Any] = {}
    else:
        raw, synced = _raw(folder), _link(folder).get("synced") or {}
    plan = (pinlink.load_plan(path) if path.is_file() else None) or document
    plan.setdefault("builder", drawing)["board"] = raw["id"]
    result = _bring(folder, raw, path, plan, "plan", synced, new)
    answer = _answer(folder, path, result, made=new)
    if body.get("part"):
        answer["screen"] = design(folder, plan, str(body["part"]), designer)
    return answer


def boards_stamp() -> str:
    """Changes when a board of the user's folder is made, changed or removed, by whatever program."""
    try:
        return ";".join(f"{f.parent.name}:{f.stat().st_mtime_ns}" for f in sorted(library.home().glob("*/board.y*ml")))
    except OSError:
        return ""


def saved_plan(path: str) -> dict[str, Any]:
    """The configurator saved a plan: its board follows. {"linked": False} for a plan without a board."""
    file = Path(path).expanduser()
    folder = _linked(file)
    plan = pinlink.load_plan(file) if folder else None
    if folder is None or plan is None:
        return {"linked": False}
    result = _bring(folder, _raw(folder), file, plan, "plan", _link(folder).get("synced") or {})
    return {"linked": True, **_answer(folder, file, result)}


def saved_board(folder: str) -> dict[str, Any] | None:
    """The board editor saved a board: its pin plan follows. None for a board without a plan."""
    home = Path(folder)
    link = _link(home)
    plan_path = Path(str(link.get("plan") or ""))
    if not link.get("plan") or not plan_path.is_file():
        return None
    raw, plan = _raw(home), pinlink.load_plan(plan_path)
    return _answer(home, plan_path, _bring(home, raw, plan_path, plan or {}, "board", link.get("synced") or {}))


def open_plan(board_id: str, package: str = "") -> dict[str, Any]:
    """The pin plan of a board: the one it has, or one made from its parts for ``package``."""
    folder = _own_folder(board_id)
    if folder is None:
        raise ValueError(f"{board_id} is not one of your own boards: save it under a name of your own first")
    link = _link(folder)
    if link.get("plan") and Path(link["plan"]).is_file():
        return {"plan": link["plan"], "made": False, "notes": []}
    if not package:
        raise ValueError("the pin configurator has no package of this chip: make one from its data sheet (Packages)")
    raw = _raw(folder)
    plan = {"version": 3, "board_id": package, "pin_states": {}, "builder": {"name": str(raw.get("name") or board_id), "base": package, "board": raw["id"]}}
    path = folder / "pins.zpinproj"
    result = _bring(folder, raw, path, plan, "board", {}, True)
    return {"plan": str(path), "made": True, "notes": result["notes"]}


# --- the screens of a display in the builder --------------------------------------------------------------------------
def design(folder: Path, plan: dict[str, Any], part: str, designer: Any) -> dict[str, Any]:
    """Open the UI designer on a display of the drawing, at the pixels it has there. A display that the Lab has no
    model of (or not in that size) is designed all the same; it only cannot be run on the emulated board."""
    device = next((d for d in plan["builder"].get("external_devices") or [] if d["id"] == part), None)
    if device is None:
        raise ValueError(f"the board has no display {part}")
    width, height = _number(device.get("width")) or 0, _number(device.get("height")) or 0
    raw = _raw(folder)
    try:
        setup = lvglkit.setup_of(raw, part)
        has = (setup["width"], setup["height"])
        if width and height and has != (width, height):
            setup["firmware"] = [f"the Lab's {device.get('display') or setup['controller']} has {has[0]} x {has[1]} pixels, this one {width} x {height}", *setup["firmware"]]
        setup["width"], setup["height"] = width or has[0], height or has[1]
    except lvglkit.LvglError:
        if not width or not height:
            raise ValueError(f"{device.get('display') or part}: give its pixels first (Pixels, in its settings)") from None
        setup = {"title": str(device.get("display") or part), "board": str(raw["id"]), "part": part, "mcu": str(raw.get("mcu") or ""), "platform": "",
                 "controller": str(device.get("compatible") or "display").split(",")[-1], "width": width, "height": height,
                 "mono": bool(re.search(r"mono|e-?paper", f"{device.get('notes')} {device.get('display')}", re.I)), "bus": str(device.get("bus") or ""), "address": 0,
                 "cs": "", "dc": "", "rst": "", "light": None, "touch": None, "firmware": ["the Lab has no model of this display"]}
    return lvglscreens.open_screen(raw, part, str(folder), {}, setup, designer)


def use_firmware(board_id: str, part: str, firmware: str) -> dict[str, Any]:
    """The firmware built for a screen becomes the firmware of its board."""
    folder, elf = _own_folder(board_id), Path(firmware)
    if folder is None or not elf.is_file():
        raise ValueError(f"no board {board_id}, or its firmware is not built")
    raw, name = _raw(folder), f"{spec.identifier(part)}-screen.elf"
    raw["firmware"] = name
    library.save(raw, {name: elf}, folder=folder)
    return {"board": board_id, "part": f"devboard_{board_id}", "firmware": name}


def main() -> int:
    """``python -m embeddyn.mechatronics.gui.boardlink``: {"document", "path"} on stdin, the made board on stdout. For the
    pin configurator outside the Lab ("Generate embeddyn board"); a Lab that runs sees the board by itself."""
    import contextlib
    import sys

    from . import labsettings
    try:
        with contextlib.redirect_stdout(sys.stderr):        # what the libraries print is not the answer
            labsettings.apply()                             # the folders chosen in the Lab's settings
            done = to_lab(json.load(sys.stdin))
        answer = {"ok": True, **{k: done.get(k) for k in ("board", "name", "part", "plan", "made", "notes")}}
    except Exception as error:                              # noqa: BLE001 - the page shows it
        answer = {"ok": False, "error": str(error)}
    json.dump(answer, sys.stdout)
    return 0 if answer["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
