"""Excellon drill reader: holes and routed slots in millimetres (y up), plated or not.

Header: ``M48`` ... ``%``/``M95``, ``INCH``/``METRIC`` with ``LZ``/``TZ`` and an optional ``000.000`` format,
``M71``/``M72``, ``FMAT``, tool table ``T1C0.300`` (also ``T01F00S00C0.0236``), Altium's ``;FILE_FORMAT=4:4`` and
KiCad's X2 comments (``; #@! TF.FileFunction,NonPlated,...``, ``; #@! TA.AperFunction,Plated,PTH,ViaDrill`` before a
tool). Body: tool select, hits, ``G85`` slots, routing ``G00``/``M15``/``G01``.../``M16`` (straight segments; arcs
are taken as their chord), ``G05``, ``M30``.

``LZ`` keeps leading zeros (trailing ones are left out), ``TZ`` keeps trailing zeros (leading ones are left out);
without either, numbers with a decimal point are read as they are and the others as ``TZ``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

INCH = 25.4


@dataclass
class Tool:
    number: int
    diameter: float                     # mm
    plated: bool | None = None          # None: as the file
    via: bool = False


@dataclass
class Hole:
    x: float
    y: float
    diameter: float
    plated: bool
    via: bool = False
    tool: int = 0
    end: tuple[float, float] | None = None       # a slot: the other end


@dataclass
class Drill:
    path: Path
    holes: list[Hole] = field(default_factory=list)
    plated: bool = True
    notes: list[str] = field(default_factory=list)


def _plated_from_name(path: Path) -> bool | None:
    name = path.name.lower()
    if re.search(r"(^|[^a-z])(npth|non[-_ ]?plated|unplated)", name):
        return False
    if re.search(r"(^|[^a-z])(pth|plated)", name):
        return True
    return None


def parse(path: Path, text: str | None = None) -> Drill:
    path = Path(path)
    if text is None:
        text = path.read_text(encoding="latin-1", errors="replace")
    drill = Drill(path)
    file_plated = _plated_from_name(path)
    scale, omit = INCH, None
    int_digits, dec_digits = 2, 4
    format_given = False
    tools: dict[int, Tool] = {}
    pending: dict = {}
    current: Tool | None = None
    x = y = 0.0
    routing = down = False
    header = False

    def number(s: str) -> float:
        if "." in s:
            return float(s) * scale
        sign = -1.0 if s.startswith("-") else 1.0
        digits = s.lstrip("+-")
        if omit == "LZ":                         # leading zeros present, trailing omitted
            digits = digits.ljust(int_digits + dec_digits, "0")
        return sign * int(digits or "0") / 10 ** dec_digits * scale

    def units(word: str, rest: str) -> None:
        nonlocal scale, int_digits, dec_digits, omit, format_given
        scale = INCH if word == "INCH" else 1.0
        if not format_given:
            int_digits, dec_digits = (2, 4) if word == "INCH" else (3, 3)
        if "LZ" in rest:
            omit = "LZ"
        elif "TZ" in rest:
            omit = "TZ"
        m = re.search(r"(0+)\.(0+)", rest)
        if m:
            int_digits, dec_digits, format_given = len(m.group(1)), len(m.group(2)), True

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(";"):
            body = line[1:].strip()
            if body.startswith("#@!"):
                body = body[3:].strip()
                if body.startswith("TF.FileFunction"):
                    if "NonPlated" in body:
                        file_plated = False
                    elif "Plated" in body:
                        file_plated = True
                elif body.startswith("TA.AperFunction"):
                    pending = {"plated": "NonPlated" not in body, "via": "ViaDrill" in body}
            m = re.search(r"FILE_FORMAT\s*=\s*(\d+):(\d+)", body)
            if m:
                int_digits, dec_digits, format_given = int(m.group(1)), int(m.group(2)), True
            if re.search(r"TYPE\s*=\s*NON_PLATED", body, re.I):
                file_plated = False
            elif re.search(r"TYPE\s*=\s*PLATED", body, re.I):
                file_plated = True
            continue
        line = line.split(";")[0].strip().upper()
        if line == "M48":
            header = True
            continue
        if line in ("%", "M95"):
            header = False
            continue
        m = re.match(r"(INCH|METRIC)(.*)$", line)
        if m:
            units(m.group(1), m.group(2))
            continue
        if line in ("M72", "G70"):
            units("INCH", "")
            continue
        if line in ("M71", "G71"):
            units("METRIC", "")
            continue
        m = re.match(r"FMAT,?(\d)", line)
        if m:
            continue
        m = re.match(r"T0*(\d+)((?:[FSBHZ][\d.+-]*)*)C([\d.]+)", line)
        if m:
            tools[int(m.group(1))] = Tool(int(m.group(1)), float(m.group(3)) * scale, pending.get("plated"),
                                          bool(pending.get("via")))
            pending = {}
            if not header:
                current = tools[int(m.group(1))]
            continue
        m = re.fullmatch(r"T0*(\d+)", line)
        if m:
            n = int(m.group(1))
            current = tools.get(n) if n else None
            if n and current is None:
                drill.notes.append(f"{path.name}: tool T{n} not in the tool table")
            continue
        if line in ("M30", "M00"):
            break
        if line.startswith("G05") or line.startswith("G90") or line.startswith("G81"):
            routing = down = False
            continue
        if line == "M15":
            down = True
            continue
        if line in ("M16", "M17"):
            down = False
            continue
        if line.startswith("G85"):
            continue
        g = re.match(r"G0*([0-3])", line)
        slot = re.match(r"(X[+-]?[\d.]+)?(Y[+-]?[\d.]+)?G85(X[+-]?[\d.]+)?(Y[+-]?[\d.]+)?", line)
        if slot and current is not None:
            sx = number(slot.group(1)[1:]) if slot.group(1) else x
            sy = number(slot.group(2)[1:]) if slot.group(2) else y
            ex = number(slot.group(3)[1:]) if slot.group(3) else sx
            ey = number(slot.group(4)[1:]) if slot.group(4) else sy
            drill.holes.append(_hole(current, sx, sy, file_plated, (ex, ey)))
            x, y = ex, ey
            continue
        coords = dict(re.findall(r"([XY])([+-]?[\d.]+)", line))
        if g:
            code = int(g.group(1))
            if code == 0:
                routing, down = True, False
            nx = number(coords["X"]) if "X" in coords else x
            ny = number(coords["Y"]) if "Y" in coords else y
            if code in (1, 2, 3) and routing and down and current is not None and (nx, ny) != (x, y):
                drill.holes.append(_hole(current, x, y, file_plated, (nx, ny)))
            x, y = nx, ny
            continue
        if coords and not header:
            nx = number(coords["X"]) if "X" in coords else x
            ny = number(coords["Y"]) if "Y" in coords else y
            if routing and down and current is not None:
                drill.holes.append(_hole(current, x, y, file_plated, (nx, ny)))
            elif current is not None:
                drill.holes.append(_hole(current, nx, ny, file_plated, None))
            x, y = nx, ny
    drill.plated = file_plated is not False
    if omit is None and any(re.search(r"[XY][+-]?\d+(?![\d.])", ln) and "." not in ln for ln in text.splitlines()
                            if ln[:1] in "XY"):
        drill.notes.append(f"{path.name}: no LZ/TZ given: leading zeros taken as left out (TZ)")
    return drill


def _hole(tool: Tool, x: float, y: float, file_plated: bool | None,
          end: tuple[float, float] | None) -> Hole:
    plated = tool.plated if tool.plated is not None else (file_plated is not False)
    return Hole(x, y, tool.diameter, plated, tool.via, tool.number, end)


def is_excellon(text: str) -> bool:
    head = text[:3000]
    return bool(re.search(r"^\s*M48\s*$", head, re.M)) or (
        bool(re.search(r"^T0*\d+.*C[\d.]+\s*$", head, re.M)) and bool(re.search(r"^X[+-]?[\d.]+Y", text, re.M)))
