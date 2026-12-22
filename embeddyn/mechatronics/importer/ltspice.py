"""LTspice drawings (``.asc``) as SPICE netlists.

    made = netlist(Path("amp.asc"))
    made.text       # the netlist, with the drawing's directives
    made.notes      # what a person should look at: pins that touch nothing, models that are not there

Pins come from the symbol's ``.asy`` file when one is found (beside the drawing, in ``symbols`` folders, in an LTspice
installation of this computer); the usual parts are known without it. LTspice's own model library is not part of this
program: a part that names a model from it needs that model, or gets one of ours with the same name.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .spice_lab import LabError, join, read_text


class LtspiceError(LabError):
    pass


@dataclass
class Symbol:
    pins: list[tuple[int, int]]                         # in the order of the netlist
    prefix: str
    value: str = ""
    names: list[str] = field(default_factory=list)
    attributes: dict[str, str] = field(default_factory=dict)
    block: bool = False


_TWO = [(16, 0), (16, 64)]
_DIODE = Symbol(_TWO, "D", "D")
_MOS, _BIPOLAR = [(48, 0), (0, 80), (48, 96)], [(64, 0), (0, 48), (64, 96)]
#: the usual symbols, for drawings that come without LTspice's library
KNOWN: dict[str, Symbol] = {
    "res": Symbol([(16, 16), (16, 96)], "R", "R"), "res2": Symbol(_TWO, "R", "R"), "cap": Symbol(_TWO, "C", "C"), "polcap": Symbol(_TWO, "C", "C"),
    "ind": Symbol([(16, 16), (16, 96)], "L", "L"), "ind2": Symbol([(16, 16), (16, 96)], "L", "L"),
    "diode": _DIODE, "zener": _DIODE, "schottky": _DIODE, "led": _DIODE, "varactor": _DIODE,
    "voltage": Symbol([(0, 16), (0, 96)], "V", "V"), "current": Symbol([(0, 0), (0, 80)], "I", "I"),
    "bv": Symbol([(0, 16), (0, 96)], "B", "V=0"), "bi": Symbol([(0, 0), (0, 80)], "B", "I=0"),
    "nmos": Symbol(_MOS, "MN", "NMOS"), "pmos": Symbol(_MOS, "MP", "PMOS"), "npn": Symbol(_BIPOLAR, "QN", "NPN"), "pnp": Symbol(_BIPOLAR, "QP", "PNP"),
    "njf": Symbol([(48, 0), (0, 64), (48, 96)], "JN", "NJF"), "e": Symbol([(0, 16), (0, 96), (-48, 32), (-48, 80)], "E", "E"),
    "sw": Symbol([(0, 16), (0, 96), (-48, 80), (-48, 32)], "S", "SW"), "tline": Symbol([(-48, -16), (-48, 16), (48, -16), (48, 16)], "T", "Td=50n Z0=50"),
    "opamp": Symbol([(-32, 48), (-32, 80), (32, 64)], "X", "opamp"), "opamp2": Symbol([(-32, 80), (-32, 48), (0, 32), (0, 96), (32, 64)], "X", "opamp2"),
}
_DEFAULTS = {"D": ".model D D", "NPN": ".model NPN NPN", "PNP": ".model PNP PNP", "NMOS": ".model NMOS NMOS", "PMOS": ".model PMOS PMOS", "NJF": ".model NJF NJF", "PJF": ".model PJF PJF"}
#: an ideal amplifier with one pole, for the symbol that LTspice's opamp.sub serves
_OPAMP = """.subckt opamp inm inp out params: Aol=100k GBW=10meg
G1 0 x inp inm {Aol*1m}
R1 x 0 1k
C1 x 0 {Aol/GBW/6283.185307}
E1 out 0 x 0 1
.ends opamp"""


@dataclass
class Made:
    text: str
    notes: list[str]
    places: dict[str, tuple[int, int]]                  # part -> where the drawing has it


def libraries(near: Path) -> list[Path]:
    home = Path.home()
    given = [Path(p) for p in os.environ.get("LTSPICE_SYMBOLS", "").split(os.pathsep) if p]
    places = [near, near / "sym", near / "symbols", *given, home / "Documents/LTspiceXVII/lib/sym", home / "Documents/LTspice/lib/sym", home / "AppData/Local/LTspice/lib/sym",
              home / "Library/Application Support/LTspice/lib/sym", *sorted(home.glob(".wine/drive_c/users/*/Documents/LTspiceXVII/lib/sym")), *sorted(home.glob(".wine/drive_c/users/*/AppData/Local/LTspice/lib/sym"))]
    return [p for p in places if p.is_dir()]


def _find(name: str, folders: list[Path], suffix: str) -> Path | None:
    parts = re.split(r"[\\/]+", name.lower())
    for folder in folders:
        here = [folder]
        for index, part in enumerate(parts):
            wanted = part + (suffix if index == len(parts) - 1 else "")
            here = [f for place in here if place.is_dir() for f in place.iterdir() if f.name.lower() == wanted]
        if here and here[0].is_file():
            return here[0]
    return None


def read_symbol(text: str) -> Symbol:
    pins: list[dict[str, Any]] = []
    attributes: dict[str, str] = {}
    block = False
    for line in text.splitlines():
        words = line.split(None, 2)
        if not words:
            continue
        if words[0] == "PIN":
            numbers = line.split()
            pins.append({"at": (int(numbers[1]), int(numbers[2])), "order": len(pins) + 1, "name": ""})
        elif words[0] == "PINATTR" and pins and len(words) > 2:
            if words[1] == "SpiceOrder":
                pins[-1]["order"] = int(words[2])
            elif words[1] == "PinName":
                pins[-1]["name"] = words[2].strip()
        elif words[0] == "SYMATTR" and len(words) > 1:
            attributes[words[1]] = words[2].strip() if len(words) > 2 else ""
        elif words[0] == "SymbolType":
            block = words[1].upper() == "BLOCK"
    pins.sort(key=lambda p: p["order"])
    return Symbol([p["at"] for p in pins], attributes.get("Prefix", "X"), attributes.get("Value", ""), [p["name"] for p in pins], attributes, block and "Prefix" not in attributes)


def turned(point: tuple[int, int], how: str) -> tuple[int, int]:
    """A pin of a symbol placed with R0…R270 or mirrored M0…M270."""
    x, y = point
    if how[0].upper() == "M":
        x = -x
    for _ in range(int(how[1:]) // 90 % 4):
        x, y = -y, x
    return x, y


class _Joined:
    def __init__(self) -> None:
        self.of: dict[Any, Any] = {}

    def find(self, a: Any) -> Any:
        self.of.setdefault(a, a)
        while self.of[a] != a:
            self.of[a] = self.of[self.of[a]]
            a = self.of[a]
        return a

    def join(self, a: Any, b: Any) -> None:
        self.of[self.find(a)] = self.find(b)


def _on(point: tuple[int, int], wire: tuple[int, int, int, int]) -> bool:
    x, y = point
    x1, y1, x2, y2 = wire
    return min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2) and (x2 - x1) * (y - y1) == (y2 - y1) * (x - x1)


def _sheet(path: Path, depth: int = 0) -> tuple[list[str], list[str], dict[str, tuple[int, int]], dict[tuple[str, ...], list[str]], set[str]]:
    if depth > 8:
        raise LtspiceError(f"{path.name}: the blocks contain each other")
    text = read_text(path)
    if not re.match(r"\s*Version\s+\d", text):
        raise LtspiceError(f"{path.name} is not an LTspice drawing (it does not begin with Version)")
    wires: list[tuple[int, int, int, int]] = []
    flags: list[tuple[tuple[int, int], str]] = []
    symbols: list[dict[str, Any]] = []
    directives: list[str] = []
    notes: list[str] = []
    for line in text.splitlines():
        words = line.split()
        if not words:
            continue
        if words[0] == "WIRE":
            wires.append(tuple(int(w) for w in words[1:5]))                         # type: ignore[arg-type]
        elif words[0] == "FLAG":
            flags.append(((int(words[1]), int(words[2])), " ".join(words[3:])))
        elif words[0] == "SYMBOL":
            symbols.append({"name": " ".join(words[1:-3]), "at": (int(words[-3]), int(words[-2])), "turn": words[-1], "attr": {}})
        elif words[0] == "SYMATTR" and symbols:
            symbols[-1]["attr"][words[1]] = line.split(None, 2)[2].strip() if len(words) > 2 else ""
        elif words[0] == "TEXT":
            found = re.match(r"TEXT\s+-?\d+\s+-?\d+\s+\S+\s+\S+\s+([!;])(.*)$", line)
            if found and found[1] == "!":
                directives += [part for part in re.split(r"\\n", found[2]) if part.strip()]
        elif words[0] == "BUSTAP":
            notes.append(f"{path.name}: buses are not read")
    folders = libraries(path.parent)
    joined = _Joined()
    for index, wire in enumerate(wires):
        for end in (wire[:2], wire[2:]):
            joined.join(("w", index), end)
            for other, there in enumerate(wires):
                if other != index and _on(end, there):
                    joined.join(("w", index), ("w", other))
    flagged = {point for point, _ in flags}

    def touch(point: tuple[int, int]) -> bool:
        hits = [i for i, wire in enumerate(wires) if _on(point, wire)]
        for i in hits:
            joined.join(point, ("w", i))
        return bool(hits) or point in flagged
    for point, _ in flags:
        touch(point)
    pins_at: dict[tuple[int, int], int] = {}
    blocks: dict[tuple[str, ...], list[str]] = {}
    missing: set[str] = set()
    for part in symbols:
        key = re.split(r"[\\/]+", part["name"].lower())[-1]
        file = _find(part["name"], folders, ".asy")
        symbol = read_symbol(read_text(file)) if file else KNOWN.get(key)
        if symbol is None:
            raise LtspiceError(f"The symbol {part['name']} is not known. Put its file {key}.asy beside {path.name}, or name LTspice's lib/sym folder in LTSPICE_SYMBOLS.")
        part["symbol"], part["key"] = symbol, key
        part["pins"] = []
        for pin in symbol.pins:
            x, y = turned(pin, part["turn"])
            at = (part["at"][0] + x, part["at"][1] + y)
            part["pins"].append(at)
            pins_at[at] = pins_at.get(at, 0) + 1
            part.setdefault("touching", []).append(touch(at))
    # names: ground, then what flags say, then numbers as LTspice gives them
    names: dict[Any, str] = {}
    by_name: dict[str, Any] = {}
    for point, name in flags:
        name = "0" if name.upper() in ("0", "GND") else name
        if name.lower() in by_name:
            joined.join(point, by_name[name.lower()])
        by_name.setdefault(name.lower(), point)
    for point, name in flags:
        name = "0" if name.upper() in ("0", "GND") else re.sub(r"\s+", "_", name)
        root = joined.find(point)
        if names.get(root) != "0":
            names[root] = name if name == "0" else names.get(root, name)
    count = 0

    def node(point: tuple[int, int]) -> str:
        nonlocal count
        root = joined.find(point)
        while root not in names:
            count += 1
            if f"n{count:03d}" not in by_name:
                names[root] = f"N{count:03d}"
        return names[root]
    cards: list[str] = []
    places: dict[str, tuple[int, int]] = {}
    for part in symbols:
        symbol, attr = part["symbol"], part["attr"]
        inst = attr.get("InstName") or f"{symbol.prefix[0]}{len(cards) + 1}"
        merged = {**{k: v for k, v in symbol.attributes.items() if k in ("Value2", "SpiceModel", "SpiceLine", "SpiceLine2", "ModelFile")}, **{k: v for k, v in attr.items() if v}}
        for pin, (at, touching) in enumerate(zip(part["pins"], part["touching"])):
            if not touching and pins_at[at] < 2:
                name = symbol.names[pin] if pin < len(symbol.names) and symbol.names[pin] else str(pin + 1)
                notes.append(f"{inst}: pin {name} touches no wire")
        nodes = [node(at) for at in part["pins"]]
        places[inst] = part["at"]
        prefix = merged.get("Prefix") or symbol.prefix
        ref = inst if inst[0].upper() == prefix[0].upper() else f"{prefix[0]}{inst}"
        ref = re.sub(r"\s+", "_", ref)
        if symbol.block:
            below = _find(part["name"], [path.parent], ".asc")
            if not below:
                raise LtspiceError(f"{inst}: the drawing of the block {part['name']} is missing")
            inner = _sheet(below, depth + 1)
            sub = re.sub(r"\W", "_", part["key"])
            blocks[(sub, *symbol.names)] = [*inner[0], *inner[1]]
            blocks.update(inner[3])
            notes += [f"{part['key']}: {note}" for note in inner[4]]
            cards.append(" ".join([ref, *nodes, sub, merged.get("SpiceLine", "")]).strip())
            continue
        value = merged.get("Value", symbol.value)
        if prefix.upper() in ("MN", "MP") and len(nodes) == 3:
            nodes.append(nodes[2])                      # the body is on the source
        if prefix[0].upper() == "X" and merged.get("SpiceModel") and not re.search(r"\.(lib|sub|mod|cir)$", merged["SpiceModel"], re.I):
            value = merged["SpiceModel"] if value in ("", symbol.value) else f"{value} {merged['SpiceModel']}"
        file = next((merged[k] for k in ("ModelFile", "SpiceModel") if re.search(r"\.(lib|sub|mod|cir)$", merged.get(k, ""), re.I)), "")
        if file:
            directives.append(f".lib {file}")
        extra = " ".join(merged[k] for k in ("Value2", "SpiceLine", "SpiceLine2") if merged.get(k))
        if prefix[0].upper() in "RCL" and value in ("R", "C", "L"):
            missing.add(f"{inst} has no value")
        if part["key"] in ("e", "e2") and value == "E":
            value = "1"
        cards.append(" ".join(word for word in (ref, *nodes, value.strip('"'), extra) if word))
    return cards, directives, places, blocks, {*notes, *missing}


def netlist(path: Path, folder: Path | None = None) -> Made:
    """``folder``: where the netlist will be kept, when not beside the drawing; the files it includes are named from there."""
    path = Path(path)
    cards, directives, places, blocks, told = _sheet(path)
    notes = sorted(told)
    lines = [f"* {path.stem}: from the LTspice drawing {path.name}", *cards]
    for (name, *pins), body in blocks.items():
        lines += [f".subckt {name} {' '.join(pins)}", *[c for c in body if not re.match(r"\.(tran|ac|dc|op|noise|tf|end)\b", c, re.I)], f".ends {name}"]
    lines += directives
    used = {word.lower() for card in [*cards, *(c for body in blocks.values() for c in body)] for word in card.split() if not card.startswith(".")}
    kept: list[str] = []
    folders = [path.parent, *(p.parent / "sub" for p in libraries(path.parent)), *(p.parent / "cmp" for p in libraries(path.parent))]
    from .spice_lab import _definitions
    for line in lines:
        if line.lower().startswith((".lib", ".inc")) and len(line.split()) > 1:
            name = line.split(None, 1)[1].strip("\"'")
            file = Path(name) if Path(name).is_absolute() and Path(name).is_file() else next((found for f in folders if f.is_dir() and (found := _find(name, [f], ""))), None)
            if not file:
                if name.lower() not in ("opamp.sub",):
                    notes.append(f"the library {name} was not found; its line is commented out")
                kept.append(f"* missing: {line}")
                continue
            line = f".include {file}" if folder not in (None, path.parent) or not file.is_relative_to(path.parent) else f".include {file.relative_to(path.parent)}"
        kept.append(line)
    lines = kept
    subs, models = _definitions(join("\n".join(lines))[1:], path.parent)
    have = {*subs, *models}
    if "opamp" in used - have:
        lines += _OPAMP.splitlines()
        have.add("opamp")
    for name, card in _DEFAULTS.items():
        if name.lower() in used - have and any(re.match(r"[DQMJ]", c) and re.search(rf"\s{name}(\s|$)", c, re.I) for c in cards):
            lines.append(card)
            have.add(name.lower())
    # a model of LTspice's library that we have under the same number
    ours = _our_models()
    for card in list(cards):
        if card[0].upper() not in "DQMJX":
            continue
        count = {"D": 3, "Q": 4, "M": 5, "J": 4}.get(card[0].upper())
        words = [w for w in card.split() if "=" not in w]
        name = words[count] if count and len(words) > count else words[-1]
        if name.lower() in have:
            continue
        other = next((k for k in ours if name.lower() in (k, k[1:])), None)
        have.add(name.lower())
        if other and card[0].upper() != "X":
            lines.append(re.sub(r"(?i)^(\.model\s+)\S+", lambda m: m[1] + name, ours[other], count=1))
            notes.append(f"{name} is the Lab's own model of that part, not LTspice's")
        else:
            notes.append(f"{words[0]}: the model {name} is missing. Add it as a .model or .subckt, or a .include line with its file")
    return Made("\n".join([*lines, ".end"]) + "\n", notes, places)


def _our_models() -> dict[str, str]:
    from ..gui.breadboard import PALETTE
    return {card.split()[1].lower(): card for entry in PALETTE.values() if (card := entry.get("card") or "").lower().startswith(".model")}
