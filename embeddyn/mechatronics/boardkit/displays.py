"""Display modules described by hand: the glass and its controller chip, what else sits on the module (a touch panel,
the backlight, buttons), its connector, and how it looks in 3-D (drawn from its sizes, or from a model file of its own).

A module is one file, ``<id>.display.yaml``, in a ``displays/`` folder: beside the open project, your own
(``$EMBEDDYN_DISPLAYS_DIR``, else ``displays/`` in the Studio's data folder), in a private library, or the ones that come
with embeddyn (examples/mechatronics/displays). The first of an id wins. A model file sits beside the yaml.

    id: tft28_touch
    name: 2.8 in TFT 240 x 320 with capacitive touch
    controller: {kind: tft_ili9341, options: {}}          # any part kind of the group Displays
    peripherals:                                          # more parts on the module, any kind but a display
      - {id: touch, kind: touch_ft6206, options: {width: 240, height: 320}}
      - {id: light, kind: led, options: {color: white}}
    module: {size: [50, 86], thickness: 1.6, color: "#1b4f9c", stand: 0}
    glass: {at: [3.4, 6], size: [43.2, 57.6], bezel: 1.2, rotate: 0}   # at: the active area's top left, mm
    connector: {at: [7.6, 82], pitch: 2.54, direction: right, style: pins}
    pins:                                                 # the connector, first pin first
      - {name: VCC, to: power}
      - {name: GND, to: ground}
      - {name: CS, to: screen.cs}
      - {name: SCK, to: screen.bus}
      - {name: T_IRQ, to: touch.int}
      - {name: LED, to: light.pin}
    model: {file: tft28.wrl, scale: 2.54, rotate: [0, 0, 0], offset: [0, 0, 0], glass: 4.2}

A board uses it as the part kind ``display:<id>``. Its roles are the module's signals: ``cs``, ``bus`` ... for the
screen's, ``touch_int`` and so on for the other parts' (pins that carry the same signals are one role, so an I2C OLED
and its I2C touch panel on the same SDA/SCL pins ask for one bus). The connector's pin names may stand for the roles.
"""
from __future__ import annotations

import io
import json
import math
import os
import re
import struct
import threading
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .. import libraries
from ..devboards import EXAMPLES
from .kinds import KINDS, Kind, PartError, PartView, Role, Wiring

SUFFIX = ".display.yaml"
PREFIX = "display:"
SCREEN = "screen"
POWER = ("power", "ground", "nc")
MODELS = (".wrl", ".wrl.gz", ".vrml", ".stl", ".obj", ".glb")
MAX_TRIANGLES = 400_000
_ID = re.compile(r"^[a-z][a-z0-9_]*$")
_lock = threading.RLock()
_registered: tuple = ()


class DisplayError(ValueError):
    pass


# --- where they are ---------------------------------------------------------------------------------------------------

def displays_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_DISPLAYS_DIR")
    if configured:
        return Path(configured).expanduser()
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir / "displays"


def home(library: str | None = None) -> Path:
    """Where a new module goes: the named library, "" your own displays folder, None the default one of the two."""
    chosen = libraries.default() if library is None else libraries.find(library) if library else None
    return chosen.folder("displays") if chosen else displays_dir()


def folders() -> list[Path]:
    from . import library
    places = [*(p / "displays" for p in library._projects), displays_dir(), *(x.folder("displays") for x in libraries.libraries()),
              EXAMPLES / "displays"]
    out: list[Path] = []
    for place in places:
        if place not in out:
            out.append(place)
    return out


def files() -> list[Path]:
    """Every module file, the first of an id first."""
    out, seen = [], set()
    for place in folders():
        try:
            found = sorted(place.glob(f"*{SUFFIX}"))
        except OSError:
            continue
        for path in found:
            key = path.name[: -len(SUFFIX)]
            if key not in seen:
                seen.add(key)
                out.append(path)
    return out


def path_of(display_id: str) -> Path | None:
    return next((p for p in files() if p.name[: -len(SUFFIX)] == display_id), None)


def owner_of(path: Path) -> str | None:
    """"" for a module of your own, a library's id, None for one that is not yours to change here."""
    place = Path(path).resolve().parent
    if place == displays_dir().resolve():
        return ""
    return next((x.id for x in libraries.libraries(plugins=False) if x.folder("displays").resolve() == place), None)


def stamp() -> tuple:
    """Changes when any module (or hand-made actuator, actuators.py) changes: boards that use one are built again."""
    from . import actuators
    out = list(actuators.stamp())
    for path in files():
        try:
            out.append((str(path), path.stat().st_mtime_ns))
        except OSError:
            pass
    return tuple(out)


# --- the description ---------------------------------------------------------------------------------------------------

def _pair(value: Any, default: tuple[float, float]) -> list[float]:
    try:
        a, b = value
        return [float(a), float(b)]
    except (TypeError, ValueError):
        return list(default)


def _triple(value: Any, default: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> list[float]:
    try:
        a, b, c = value
        return [float(a), float(b), float(c)]
    except (TypeError, ValueError):
        return list(default)


def _targets(value: Any) -> list[str]:
    items = value if isinstance(value, list) else re.split(r"[,\s]+", str(value or ""))
    return [str(x).strip().lower() if str(x).strip().lower() in POWER else str(x).strip() for x in items if str(x).strip()]


def normal(raw: dict[str, Any]) -> dict[str, Any]:
    """The description with every field there and in its form."""
    if not isinstance(raw, dict):
        raise DisplayError("a display module is a mapping (id, name, controller, ...)")
    controller = raw.get("controller") or {}
    if isinstance(controller, str):
        controller = {"kind": controller}
    module, glass, connector, model = (dict(raw.get(k) or {}) for k in ("module", "glass", "connector", "model"))
    size = _pair(module.get("size"), (40.0, 30.0))
    out = {
        "id": str(raw.get("id") or "").strip(),
        "name": str(raw.get("name") or raw.get("id") or "").strip(),
        "text": str(raw.get("text") or ""),
        "controller": {"kind": str(controller.get("kind") or ""), "options": dict(controller.get("options") or {})},
        "peripherals": [{"id": str(p.get("id") or ""), "kind": str(p.get("kind") or ""), "options": dict(p.get("options") or {}),
                         **({"at": _pair(p["at"], (0, 0))} if p.get("at") else {})}
                        for p in raw.get("peripherals") or [] if isinstance(p, dict)],
        "module": {"size": size, "thickness": float(module.get("thickness") or 1.6), "color": str(module.get("color") or "#1d3f8f"),
                   "stand": float(module.get("stand") or 0.0)},
        "glass": {"at": _pair(glass.get("at"), (2.0, 2.0)), "size": _pair(glass.get("size"), (size[0] - 4, size[1] - 8)),
                  "bezel": float(glass.get("bezel", 1.0) or 0.0), "rotate": int(glass.get("rotate") or 0)},
        "connector": {"at": _pair(connector.get("at"), (size[0] / 2, size[1] - 2)), "pitch": float(connector.get("pitch") or 2.54),
                      "direction": "down" if connector.get("direction") == "down" else "right",
                      "style": connector.get("style") if connector.get("style") in ("pins", "holes", "socket") else "pins"},
        "pins": [{"name": str(p.get("name") or ""), "to": _targets(p.get("to"))} for p in raw.get("pins") or [] if isinstance(p, dict)],
    }
    if model.get("file"):
        out["model"] = {"file": str(model["file"]), "scale": float(model.get("scale") or default_scale(str(model["file"]))),
                        "rotate": _triple(model.get("rotate")), "offset": _triple(model.get("offset")),
                        **({"glass": float(model["glass"])} if model.get("glass") not in (None, "") else {})}
    return out


def default_scale(name: str) -> float:
    """Millimetres a unit of the file: KiCad's VRML counts tenths of an inch, glTF metres, STL and OBJ usually mm."""
    lower = name.lower()
    return 2.54 if lower.endswith((".wrl", ".wrl.gz", ".vrml")) else 1000.0 if lower.endswith(".glb") else 1.0


def read(path: Path) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as error:
        raise DisplayError(f"{Path(path).name}: {error}") from None
    raw.setdefault("id", Path(path).name[: -len(SUFFIX)])
    return normal(raw)


class _Dumper(yaml.SafeDumper):
    """Short lists and small mappings on one line, as one writes them by hand."""


def _flat(value: Any) -> bool:
    return not isinstance(value, (dict, list)) or (isinstance(value, list) and all(not isinstance(v, (dict, list)) for v in value))


_Dumper.add_representer(list, lambda d, v: d.represent_sequence("tag:yaml.org,2002:seq", v, flow_style=all(_flat(x) for x in v) and len(v) <= 6))
_Dumper.add_representer(dict, lambda d, v: d.represent_mapping("tag:yaml.org,2002:map", v.items(),
                                                               flow_style=all(_flat(x) for x in v.values()) and len(v) <= 6))


def dump(doc: dict[str, Any]) -> str:
    doc = normal(doc)
    compact = {k: v for k, v in doc.items() if v not in ("", [], {})}
    text = yaml.dump(compact, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=130)
    return text


def parts_of(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """The screen and the other parts, each {id, kind, options, at?}."""
    return [{"id": SCREEN, **doc["controller"]}, *doc["peripherals"]]


@dataclass
class Signal:
    """A role of the module on a board: the pins that carry it and the parts' roles behind them."""
    name: str
    title: str
    required: bool
    what: str
    pins: list[str]
    targets: list[tuple[str, str]]


def signals(doc: dict[str, Any]) -> list[Signal]:
    """The module's roles, in the order of the connector. Targets on the same pins are one role."""
    kinds = {p["id"]: KINDS.get(p["kind"]) for p in parts_of(doc)}
    pins_of: dict[tuple[str, str], list[str]] = {}
    for pin in doc["pins"]:
        for target in pin["to"]:
            if target in POWER or "." not in target:
                continue
            part, role = target.split(".", 1)
            pins_of.setdefault((part, role), []).append(pin["name"])
    out: list[Signal] = []
    for (part, role), pins in pins_of.items():
        same = next((s for s in out if s.pins == pins), None)
        kind = kinds.get(part)
        known = next((r for r in kind.roles if r.name == role), None) if kind else None
        if same:
            same.targets.append((part, role))
            same.required = same.required or bool(known and known.required)
            continue
        name = role if part == SCREEN else f"{part}_{role}"
        what = known.what if known else "pin"
        title = "/".join(pins) + (f" ({known.title})" if known and known.title.lower() != "/".join(pins).lower() else "")
        out.append(Signal(name, title, bool(known and known.required), what, pins, [(part, role)]))
    return out


def check(doc: dict[str, Any], folder: Path | None = None) -> list[dict[str, str]]:
    """What is wrong or missing: [{level, part, message}]."""
    found: list[dict[str, str]] = []

    def note(level: str, message: str, part: str = "") -> None:
        found.append({"level": level, "part": part, "message": message})

    if not _ID.match(doc["id"]):
        note("error", f"the id {doc['id']!r}: use small letters, digits and _, starting with a letter")
    controller = KINDS.get(doc["controller"]["kind"])
    if controller is None or controller.group != "Displays" or controller.id.startswith(PREFIX):
        note("error", "choose the controller chip (a display part kind)", SCREEN)
    ids = [SCREEN]
    for part in doc["peripherals"]:
        kind = KINDS.get(part["kind"])
        if not _ID.match(part["id"]) or part["id"] in ids:
            note("error", f"part id {part['id']!r}: small letters, digits and _, and each one once", part["id"])
        ids.append(part["id"])
        if kind is None or kind.id.startswith(PREFIX):
            note("error", f"{part['id']}: unknown part kind {part['kind']!r}", part["id"])
        elif kind.group == "Displays":
            note("error", f"{part['id']}: a module has one display, its controller", part["id"])
        elif kind.id.startswith("touch_") and part["options"].get("screen") not in (None, "", SCREEN):
            note("warning", f"{part['id']}: on a module a touch panel lies on the module's own screen", part["id"])
    kinds = {p["id"]: KINDS.get(p["kind"]) for p in parts_of(doc)}
    names = [p["name"] for p in doc["pins"]]
    for name in {n for n in names if names.count(n) > 1 and n}:
        note("warning", f"two connector pins are called {name}")
    used: set[tuple[str, str]] = set()
    for pin in doc["pins"]:
        if not pin["name"]:
            note("error", "a connector pin has no name")
        for target in pin["to"]:
            if target in POWER:
                continue
            part, _, role = target.partition(".")
            kind = kinds.get(part)
            if kind is None:
                note("error", f"pin {pin['name']}: there is no part {part!r} on the module")
            elif role not in {r.name for r in kind.roles}:
                note("error", f"pin {pin['name']}: {part} has no {role!r} (it has {', '.join(r.name for r in kind.roles) or 'no pins'})", part)
            used.add((part, role))
    for part, kind in kinds.items():
        if kind is None:
            continue
        for role in kind.roles:
            if role.required and (part, role.name) not in used:
                note("error" if doc["pins"] else "info", f"{part}: no connector pin carries its {role.title} ({part}.{role.name})", part)
    for signal in signals(doc):
        buses = {r.what for p, r_name in signal.targets for r in (kinds[p].roles if kinds.get(p) else ()) if r.name == r_name}
        if {"i2c", "spi"} <= buses:
            note("error", f"pins {signal.title}: one part takes them as I2C, another as SPI")
    w, h = doc["module"]["size"]
    (gx, gy), (gw, gh) = doc["glass"]["at"], doc["glass"]["size"]
    if w <= 0 or h <= 0 or gw <= 0 or gh <= 0:
        note("error", "the module and its glass need a width and a height")
    elif gx < -0.01 or gy < -0.01 or gx + gw > w + 0.01 or gy + gh > h + 0.01:
        note("warning", "the glass reaches past the module's edge")
    model = doc.get("model")
    if model:
        place = (folder / model["file"]) if folder else None
        if not model["file"].lower().endswith(MODELS):
            note("error", f"model {model['file']}: embeddyn reads {', '.join(MODELS)} (STEP: export VRML or STL from the CAD program)")
        elif place is not None and not place.is_file():
            note("error", f"model {model['file']}: no such file beside the module")
    return found


# --- the part kind a board uses -----------------------------------------------------------------------------------------

def _placed(doc: dict[str, Any], p: PartView, x: float, y: float) -> list[float]:
    """A point of the module (mm from its top left) on the board, where the part sits turned by its turn."""
    w, h = doc["module"]["size"]
    cx, cy = p.raw.get("at") or (0, 0)
    turn = math.radians(float(p.raw.get("turn") or 0))
    dx, dy = x - w / 2, y - h / 2
    return [round(float(cx) + dx * math.cos(turn) - dy * math.sin(turn), 3), round(float(cy) + dx * math.sin(turn) + dy * math.cos(turn), 3)]


def pin_places(doc: dict[str, Any]) -> list[list[float]]:
    """Each connector pin's middle, mm from the module's top left."""
    (x, y), pitch = doc["connector"]["at"], doc["connector"]["pitch"]
    down = doc["connector"]["direction"] == "down"
    return [[round(x + (0 if down else k * pitch), 3), round(y + (k * pitch if down else 0), 3)] for k in range(len(doc["pins"]))]


def module_shape(doc: dict[str, Any], p: PartView | None = None, model_url: str = "") -> dict[str, Any]:
    """The module's own drawing: its board, connector and holes (the glass is the screen part's display shape)."""
    w, h = doc["module"]["size"]
    at = p.raw.get("at") if p is not None else None
    x, y = (float(at[0]), float(at[1])) if at else (w / 2, h / 2)
    shape = {"type": "module", "x": x, "y": y, "w": w, "h": h, "color": doc["module"]["color"], "z": doc["module"]["thickness"],
             "lift": doc["module"]["stand"], "pitch": doc["connector"]["pitch"], "style": doc["connector"]["style"],
             "pins": [[round(px - w / 2, 3), round(py - h / 2, 3), pin["name"]] for (px, py), pin in zip(pin_places(doc), doc["pins"])],
             "label": doc["name"]}
    if p is not None:
        shape["part"] = p.id
        if p.raw.get("turn"):
            shape["turn"] = float(p.raw["turn"])
    if model_url and doc.get("model"):
        shape["model"] = model_url
    return shape


def glass_height(doc: dict[str, Any], folder: Path | None) -> float:
    """How high the glass is over the module's foot: the model's, else board, bezel and glass."""
    model = doc.get("model")
    if model and "glass" in model:
        return float(model["glass"])
    if model and folder is not None:
        try:
            return round(load_model(doc, folder)["box"][1] * 1.0, 3)
        except (DisplayError, OSError):
            pass
    return doc["module"]["thickness"] + 2.0


def _builder(doc: dict[str, Any], folder: Path, url: str) -> Any:
    def build(b: Wiring, p: PartView) -> None:
        given = {k: str(v) for k, v in (p.raw.get("pins") or {}).items() if v not in (None, "")}
        by_pin = {pin: s.name for s in signals(doc) for pin in s.pins}
        for name, value in list(given.items()):           # a connector pin's name stands for its role
            if name not in {s.name for s in signals(doc)} and name in by_pin:
                given.setdefault(by_pin[name], value)
        if p.raw.get("bus") and "bus" not in given:
            given["bus"] = str(p.raw["bus"])
        w, h = doc["module"]["size"]
        lift = doc["module"]["stand"] + doc["module"]["thickness"]
        before = len(b.shapes)
        b.shapes.append(module_shape(doc, p, url))
        for part in parts_of(doc):
            kind = KINDS.get(part["kind"])
            if kind is None:
                raise PartError(f"{p.id}: the module's {part['id']} is of an unknown kind {part['kind']!r}")
            pins = {role: given[s.name] for s in signals(doc) for (owner, role) in s.targets if owner == part["id"] and s.name in given}
            raw: dict[str, Any] = {**part["options"], "id": p.id if part["id"] == SCREEN else f"{p.id}_{part['id']}",
                                   "label": p.label if part["id"] == SCREEN else f"{p.label} {part['id']}", "kind": kind.id, "pins": pins}
            if part["id"] == SCREEN:
                (gx, gy), (gw, gh) = doc["glass"]["at"], doc["glass"]["size"]
                raw.update(at=_placed(doc, p, gx + gw / 2, gy + gh / 2), size=[gw, gh], rotate=doc["glass"]["rotate"])
            elif part.get("at"):
                raw["at"] = _placed(doc, p, *part["at"])
            if p.raw.get("turn"):
                raw["turn"] = p.raw["turn"]
            if kind.id.startswith("touch_"):
                raw["screen"] = p.id
            start = len(b.shapes)
            try:
                kind.build(b, PartView(raw, kind, p.chip, folder))
            except PartError as error:
                raise PartError(f"{p.id} ({part['id']}): {str(error).split(': ', 1)[-1]}") from None
            made, keep = b.shapes[start:], []
            for shape in made:                               # what the part draws goes onto the module
                if shape.get("type") == "touch" or (part["id"] == SCREEN and shape.get("type") == "display"):
                    keep.append({**shape, "lift": lift, **({"top": glass_height(doc, folder) - lift} if doc.get("model") else {})}
                                if shape.get("type") == "display" else shape)
                elif part.get("at"):
                    keep.append({**shape, "lift": lift})
            del b.shapes[start:]
            b.shapes += keep
        if not any(s.get("type") == "display" for s in b.shapes[before:]):
            raise PartError(f"{p.id}: the module's controller drew no screen")
    return build


def kind_of(doc: dict[str, Any], path: Path) -> Kind:
    roles = tuple(Role(s.name, s.title, s.required, s.what) for s in signals(doc))
    controller = KINDS.get(doc["controller"]["kind"])
    extras = [KINDS[p["kind"]].title for p in doc["peripherals"] if p["kind"] in KINDS]
    text = " + ".join([controller.title if controller else doc["controller"]["kind"], *extras])
    url = f"/api/display-model?id={doc['id']}&v={_mtime(path.parent / doc['model']['file'])}" if doc.get("model") else ""
    return Kind(f"{PREFIX}{doc['id']}", doc["name"] or doc["id"], "Displays", roles, (), tuple(doc["module"]["size"]),
                _builder(doc, path.parent, url), offboard=True, text=f"display module: {text}")


def _mtime(path: Path) -> int:
    try:
        return int(path.stat().st_mtime)
    except OSError:
        return 0


def register() -> None:
    """Brings KINDS up to date with the module files: one kind ``display:<id>`` a module."""
    global _registered
    from . import actuators
    actuators.register()                                 # the hand-made actuators come along: actuator:<id>
    now = stamp()
    with _lock:
        if now == _registered:
            return
        for key in [k for k in KINDS if k.startswith(PREFIX)]:
            del KINDS[key]
        for path in files():
            try:
                doc = read(path)
                if not any(f["level"] == "error" for f in check(doc, path.parent) if not f["message"].startswith("model ")):
                    KINDS[f"{PREFIX}{doc['id']}"] = kind_of(doc, path)
            except (DisplayError, OSError, KeyError, TypeError, ValueError):
                continue
        _registered = now


def listing() -> list[dict[str, Any]]:
    out = []
    for path in files():
        owner = owner_of(path)
        row: dict[str, Any] = {"id": path.name[: -len(SUFFIX)], "name": path.name, "file": str(path), "mine": owner is not None,
                               "library": owner or "", "error": ""}
        try:
            doc = read(path)
            errors = [f["message"] for f in check(doc, path.parent) if f["level"] == "error"]
            row.update(id=doc["id"], name=doc["name"], controller=doc["controller"]["kind"], peripherals=[p["kind"] for p in doc["peripherals"]],
                       error=errors[0] if errors else "")
        except DisplayError as error:
            row["error"] = str(error)
        out.append(row)
    return out


def save(doc: dict[str, Any], library: str | None = None, model: tuple[str, bytes] | None = None) -> Path:
    """Writes the module into your displays folder (or a library's), with its model file when one is given."""
    doc = normal(doc)
    if not _ID.match(doc["id"]):
        raise DisplayError(f"the id {doc['id']!r}: use small letters, digits and _, starting with a letter")
    existing = path_of(doc["id"])
    place = existing.parent if existing is not None and owner_of(existing) is not None and library is None else home(library)
    place.mkdir(parents=True, exist_ok=True)
    if model is not None:
        name = Path(model[0]).name
        if not name.lower().endswith(MODELS):
            raise DisplayError(f"{name}: embeddyn reads {', '.join(MODELS)}")
        (place / name).write_bytes(model[1])
        given = dict(doc.get("model") or {})
        if given.get("file") != name:
            given.pop("scale", None) if not given.get("scale") else None
        doc = normal({**doc, "model": {**given, "file": name}})
    errors = [f for f in check(doc, place) if f["level"] == "error"]
    if errors:
        raise DisplayError(errors[0]["message"])
    path = place / f"{doc['id']}{SUFFIX}"
    path.write_text(dump(doc), encoding="utf-8")
    register()
    return path


def delete(display_id: str) -> Path:
    path = path_of(display_id)
    if path is None:
        raise DisplayError(f"no display module {display_id!r}")
    if owner_of(path) is None:
        raise DisplayError(f"{display_id} comes with embeddyn or the project: it is not deleted here")
    path.unlink()
    register()
    return path


# --- the model file -----------------------------------------------------------------------------------------------------

def _stl(data: bytes) -> list[dict[str, Any]]:
    import numpy as np
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if 84 + count * 50 == len(data):
            rows = np.frombuffer(data, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), count=count, offset=84)
            return [{"positions": rows["v"].reshape(-1, 3).astype(float), "color": (0.55, 0.57, 0.6)}]
    out = []
    for block in re.split(rb"(?m)^\s*(?=solid\b)", data):      # a text STL may hold several solids, each with its name
        numbers = re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", block)
        if numbers:
            name = re.match(rb"solid[ \t]*([^\r\n]*)", block)
            out.append({"positions": np.array(numbers, dtype=float).reshape(-1, 3), "color": (0.55, 0.57, 0.6),
                        "part": name[1].decode("latin-1").strip() if name else ""})
    if not out:
        raise DisplayError("this STL has no triangles")
    return out


def _obj(data: bytes) -> list[dict[str, Any]]:
    import numpy as np
    points, groups, color, part = [], {}, "default", ""
    for line in data.decode("latin-1").splitlines():
        word = line.split()
        if not word:
            continue
        if word[0] == "v" and len(word) >= 4:
            points.append([float(v) for v in word[1:4]])
        elif word[0] == "usemtl" and len(word) > 1:
            color = word[1]
        elif word[0] in ("o", "g") and len(word) > 1:
            part = " ".join(word[1:])
        elif word[0] == "f" and len(word) >= 4:
            index = [int(v.split("/")[0]) for v in word[1:]]
            index = [k - 1 if k > 0 else len(points) + k for k in index]
            for k in range(1, len(index) - 1):
                groups.setdefault((part, color), []).extend((points[index[0]], points[index[k]], points[index[k + 1]]))
    if not groups:
        raise DisplayError("this OBJ has no faces")
    shades = [(0.55, 0.57, 0.6), (0.12, 0.13, 0.15), (0.75, 0.6, 0.25), (0.2, 0.35, 0.7)]
    colors = list(dict.fromkeys(color for _, color in groups))
    return [{"positions": np.array(rows, dtype=float), "color": shades[colors.index(color) % len(shades)], "part": part} for (part, color), rows in groups.items()]


def _glb(data: bytes) -> list[dict[str, Any]]:
    """The triangles of a binary glTF, with the nodes' transforms and the materials' base colours; y-up made z-up."""
    import numpy as np
    if data[:4] != b"glTF":
        raise DisplayError("not a binary glTF (.glb)")
    length, kind = struct.unpack_from("<II", data, 12)
    gltf = json.loads(data[20:20 + length].decode("utf-8"))
    blob = b""
    at = 20 + length
    if at + 8 <= len(data):
        size, _ = struct.unpack_from("<II", data, at)
        blob = data[at + 8: at + 8 + size]
    types = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
    widths = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

    def accessor(k: int) -> Any:
        a = gltf["accessors"][k]
        view = gltf["bufferViews"][a["bufferView"]]
        dtype, n = np.dtype(types[a["componentType"]]), widths[a["type"]]
        start = view.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = view.get("byteStride") or dtype.itemsize * n
        rows = np.ndarray((a["count"], n), dtype=dtype, buffer=blob, offset=start, strides=(stride, dtype.itemsize))
        return rows.astype(float)

    def local(node: dict[str, Any]) -> Any:
        if "matrix" in node:
            return np.array(node["matrix"], dtype=float).reshape(4, 4).T
        x, y, z, w = node.get("rotation", [0, 0, 0, 1])
        r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                      [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                      [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        m = np.eye(4)
        m[:3, :3] = r * np.array(node.get("scale", [1, 1, 1]))
        m[:3, 3] = node.get("translation", [0, 0, 0])
        return m

    out: list[dict[str, Any]] = []
    seen: list[int] = []                                  # the nodes with a mesh so far: one node, one part

    def walk(k: int, parent: Any, depth: int = 0) -> None:
        node = gltf["nodes"][k]
        m = parent @ local(node)
        if "mesh" in node:
            for prim in gltf["meshes"][node["mesh"]].get("primitives", []):
                if prim.get("mode", 4) != 4 or "POSITION" not in prim.get("attributes", {}):
                    continue
                p = accessor(prim["attributes"]["POSITION"])
                p = (np.c_[p, np.ones(len(p))] @ m.T)[:, :3]
                index = accessor(prim["indices"]).astype(int).reshape(-1) if "indices" in prim else np.arange(len(p))
                material = gltf.get("materials", [{}])[prim["material"]] if "material" in prim else {}
                color = material.get("pbrMetallicRoughness", {}).get("baseColorFactor", [0.6, 0.6, 0.62, 1])
                out.append({"positions": p[index], "color": tuple(color[:3]), "alpha": float(color[3]),
                            "part": str(node.get("name") or gltf["meshes"][node["mesh"]].get("name") or ""), "node": len(seen)})
            seen.append(k)
        if depth < 64:
            for child in node.get("children", []):
                walk(child, m, depth + 1)

    scene = gltf.get("scenes", [{}])[gltf.get("scene", 0)] if gltf.get("scenes") else {"nodes": list(range(len(gltf.get("nodes", []))))}
    for k in scene.get("nodes", []):
        walk(k, np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=float))   # glTF's y up -> z up
    if not out:
        raise DisplayError("this glTF has no triangles")
    return out


def _vrml(data: bytes) -> list[dict[str, Any]]:
    from ..exact3d import vrml
    if data[:2] == b"\x1f\x8b":
        import gzip
        data = gzip.decompress(data)
    try:
        model = vrml.read(data.decode("latin-1"), unit=1.0)
    except vrml.VrmlError as error:
        raise DisplayError(f"VRML: {error}") from None
    return [{"positions": m.positions[m.triangles.reshape(-1)], "color": tuple(m.color), "alpha": m.alpha, "metal": m.metal} for m in model.meshes]


def read_model(name: str, data: bytes) -> list[dict[str, Any]]:
    """Triangles (three rows of positions a triangle) and colours of a model file, in its own units, z up."""
    lower = name.lower()
    if lower.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as packed:
            inner = next((n for n in packed.namelist() if n.lower().endswith(MODELS)), None)
            if inner is None:
                raise DisplayError(f"{name}: no model file inside")
            return read_model(inner, packed.read(inner))
    if lower.endswith(".stl"):
        return _stl(data)
    if lower.endswith(".obj"):
        return _obj(data)
    if lower.endswith(".glb"):
        return _glb(data)
    if lower.endswith((".wrl", ".wrl.gz", ".vrml")):
        return _vrml(data)
    raise DisplayError(f"{name}: embeddyn reads {', '.join(MODELS)} (STEP: export VRML or STL from the CAD program)")


def _turn(rx: float, ry: float, rz: float) -> Any:
    import numpy as np
    a, b, c = (math.radians(v) for v in (rx, ry, rz))
    x = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    y = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    z = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return z @ y @ x


def mesh_scene(meshes: list[dict[str, Any]], scale: float, rotate: list[float], offset: list[float]) -> dict[str, Any]:
    """The model ready for the Lab's 3-D views: centred over the module's middle, its foot at 0, in the viewers' frame
    (x across, y up, z down the board), mm. {meshes: [{mesh, color, alpha}], box: [w, height, d], triangles}."""
    import numpy as np
    from ..exact3d.scene import _hex, _mesh_json
    count = sum(len(m["positions"]) // 3 for m in meshes)
    if count > MAX_TRIANGLES:
        raise DisplayError(f"the model has {count} triangles; embeddyn draws at most {MAX_TRIANGLES}: export it coarser")
    turn = _turn(*rotate)
    moved = [np.asarray(m["positions"], dtype=float) * scale @ turn.T for m in meshes]
    every = np.concatenate([p for p in moved if len(p)]) if any(len(p) for p in moved) else np.zeros((1, 3))
    low, high = every.min(axis=0), every.max(axis=0)
    shift = np.array([-(low[0] + high[0]) / 2, -(low[1] + high[1]) / 2, -low[2]]) + np.array(offset)
    out = []
    for m, p in zip(meshes, moved):
        if not len(p):
            continue
        q = p + shift
        viewer = np.c_[q[:, 0], q[:, 2], -q[:, 1]]                # z up, y north -> y up, z south
        tri = viewer.reshape(-1, 3, 3)
        normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
        normals = np.repeat(normal, 3, axis=0)
        out.append({"mesh": _mesh_json(viewer.astype(np.float32), normals, np.arange(len(viewer)).reshape(-1, 3)),
                    "color": _hex(m.get("color", (0.6, 0.6, 0.6))), "alpha": float(m.get("alpha", 1.0)), "metal": bool(m.get("metal", False))})
    size = high - low
    return {"meshes": out, "box": [round(float(size[0]), 3), round(float(size[2]), 3), round(float(size[1]), 3)], "triangles": count}


def load_model(doc: dict[str, Any], folder: Path, data: tuple[str, bytes] | None = None) -> dict[str, Any]:
    """The module's model file (or ``data``: a file not saved yet) for the viewers."""
    model = doc.get("model") or {}
    if data is None:
        if not model.get("file"):
            raise DisplayError("the module has no model file")
        path = Path(folder) / model["file"]
        if not path.is_file():
            raise DisplayError(f"model {model['file']}: no such file beside the module")
        data = (path.name, path.read_bytes())
    return mesh_scene(read_model(*data), float(model.get("scale") or default_scale(data[0])), _triple(model.get("rotate")),
                      _triple(model.get("offset")))


# --- what the editor shows ------------------------------------------------------------------------------------------------

def preview(doc: dict[str, Any], folder: Path | None = None, model_url: str = "") -> dict[str, Any]:
    """The module alone as a board picture (boardpanel.js) and its pieces (board3d.js), its roles and findings."""
    from . import solid
    doc = normal(doc)
    findings = check(doc, folder)
    w, h = doc["module"]["size"]
    (gx, gy), (gw, gh) = doc["glass"]["at"], doc["glass"]["size"]
    lift = doc["module"]["thickness"]
    shapes = [module_shape(doc, None, model_url),
              {"type": "display", "x": gx + gw / 2, "y": gy + gh / 2, "w": gw, "h": gh, "bezel": doc["glass"]["bezel"] > 0, "signal": "screen",
               "label": doc["name"], "rotate": doc["glass"]["rotate"], "lift": lift,
               **({"top": glass_height(doc, folder) - lift} if doc.get("model") and folder else {})}]
    for part in doc["peripherals"]:
        kind = KINDS.get(part["kind"])
        if kind is not None and part.get("at"):
            pw, ph = kind.size
            shapes.append({"type": "body", "x": part["at"][0], "y": part["at"][1], "w": pw, "h": ph, "label": part["id"], "lift": lift})
    margin = 1.0
    panel = {"name": doc["name"], "width": w + margin, "height": h + margin, "board": [w, h], "color": "rgba(0,0,0,0)", "shapes": shapes,
             "labels": False, "module": True}
    return {"panel": panel, "solid": solid.model({**panel, "color": "#000000", "bare": True}), "findings": findings,
            "signals": [s.__dict__ for s in signals(doc)], "doc": doc, "yaml": dump(doc)}
