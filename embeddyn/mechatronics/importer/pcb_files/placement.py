"""Pick-and-place (centroid / CPL) files and IPC-D-356 netlists.

``read_placement`` takes KiCad ``.pos`` (text) and ``-pos.csv``, Altium "Pick Place" (CSV or text, with a preamble),
JLCPCB CPL and similar files: the header row is found by its names (Designator/Ref, Val/Comment, Package/Footprint,
Mid X/Center-X/PosX/X, Rotation/Rot, Layer/Side/TB) and units come from the header (``(mm)``, ``(mil)``), from
the values (``12.5mm``) or from KiCad's ``## Unit`` line; millimetres otherwise.

``read_ipc356`` reads the fixed-column IPC-D-356(A) test records 317 (through) and 327 (surface) with net, reference,
pin, position, size, drill and side, the ``UNITS`` parameter and long net names given by ``NNAME`` lines. Records
with the reference ``VIA`` are vias.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

INCH = 25.4


@dataclass
class Placed:
    ref: str
    value: str = ""
    package: str = ""
    x: float | None = None                # mm, board coordinates (y up)
    y: float | None = None
    rotation: float = 0.0                 # degrees counter-clockwise
    side: str = "top"
    part_number: str = ""
    extra: dict[str, str] = field(default_factory=dict)


def _norm(text: str) -> str:
    return re.sub(r"[\s_\-.#\"'/]+", "", text.lower())


_COLUMNS = {
    "ref": ("designator", "ref", "reference", "refdes", "partdesignator", "refdesignator", "designators", "name"),
    "value": ("val", "value", "comment", "partvalue"),
    "package": ("package", "footprint", "pattern", "case", "footprintname"),
    "x": ("midx", "centerx", "centrex", "posx", "x", "locationx", "cx", "refx"),
    "y": ("midy", "centery", "centrey", "posy", "y", "locationy", "cy", "refy"),
    "rotation": ("rotation", "rot", "angle", "orientation"),
    "side": ("layer", "side", "tb", "topbottom", "mirror"),
    "part_number": ("mpn", "manufacturerpartnumber", "mfrpartnumber", "partnumber", "mfrpart", "manufacturerpn",
                    "lcscpart", "lcsc", "jlcpcbpart"),
}
_PRIORITY = {"x": ("midx", "centerx", "centrex", "posx", "locationx", "x", "cx", "refx"),
             "y": ("midy", "centery", "centrey", "posy", "locationy", "y", "cy", "refy")}


def _header_unit(name: str) -> float | None:
    m = re.search(r"\((mm|mil|mils|in|inch)\)", name.lower())
    if not m:
        return None
    return {"mm": 1.0, "mil": 0.0254, "mils": 0.0254, "in": INCH, "inch": INCH}[m.group(1)]


def _columns(names: list[str]) -> dict[str, int]:
    found: dict[str, int] = {}
    keys = [_norm(re.sub(r"\(.*?\)", "", n)) for n in names]
    for field_name, synonyms in _COLUMNS.items():
        order = _PRIORITY.get(field_name, synonyms)
        for synonym in order:
            if synonym in keys:
                found[field_name] = keys.index(synonym)
                break
    return found


def _number(text: str, unit: float) -> float | None:
    m = re.match(r"\s*([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?)\s*(mm|mil|mils|in|inch)?\s*$", text)
    if not m:
        return None
    value = float(m.group(1))
    if m.group(2):
        unit = {"mm": 1.0, "mil": 0.0254, "mils": 0.0254, "in": INCH, "inch": INCH}[m.group(2)]
    return value * unit


def _side(text: str) -> str:
    t = text.strip().lower()
    if t in ("b", "bot", "bottom", "back", "bottomlayer", "bottom layer", "bottomside", "mirror", "yes", "1") or \
            t.startswith("bot") or t.startswith("back"):
        return "bottom"
    return "top"


def looks_like_placement(text: str) -> bool:
    for line in text.splitlines()[:60]:
        cells = _split(line.lstrip("#").strip())
        cols = _columns(cells)
        if "ref" in cols and "x" in cols and "y" in cols:
            return True
    return False


def _split(line: str) -> list[str]:
    if "," in line:
        return [c.strip() for c in next(csv.reader([line]))]
    if "\t" in line:
        return [c.strip().strip('"') for c in line.split("\t")]
    return [c.strip('"') for c in line.split()]


def read_placement(path: Path, text: str | None = None) -> tuple[list[Placed], list[str]]:
    path = Path(path)
    if text is None:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    notes: list[str] = []
    lines = text.splitlines()
    default_unit = 1.0
    for line in lines[:20]:
        m = re.search(r"unit\s*=\s*(mm|in|inch|mils?)", line, re.I)
        if m:
            default_unit = {"mm": 1.0, "in": INCH, "inch": INCH, "mil": 0.0254, "mils": 0.0254}[m.group(1).lower()]
        if re.search(r"units?\s+used\s*=\s*mils?", line, re.I):
            default_unit = 0.0254
    header_at, names, cols = None, [], {}
    for k, line in enumerate(lines[:80]):
        cells = _split(line.lstrip("#").strip())
        found = _columns(cells)
        if "ref" in found and "x" in found and "y" in found:
            header_at, names, cols = k, cells, found
            break
    if header_at is None:
        return [], [f"{path.name}: no header row with designator and X/Y columns"]
    unit_x = _header_unit(names[cols["x"]]) or default_unit
    unit_y = _header_unit(names[cols["y"]]) or default_unit
    # KiCad text .pos: fixed width, values may not contain spaces; CSV keeps them
    placed: list[Placed] = []
    for line in lines[header_at + 1:]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        cells = _split(line.strip())
        if len(cells) <= max(cols.values()):
            continue

        def get(name: str) -> str:
            return cells[cols[name]].strip() if name in cols and cols[name] < len(cells) else ""
        x, y = _number(get("x"), unit_x), _number(get("y"), unit_y)
        ref = get("ref")
        if not ref or x is None or y is None:
            continue
        rot = _number(get("rotation"), 1.0) if get("rotation") else 0.0
        extra = {names[i]: cells[i] for i in range(min(len(names), len(cells))) if i not in cols.values()}
        placed.append(Placed(ref=ref, value=get("value"), package=get("package"), x=x, y=y,
                             rotation=float(rot or 0.0) % 360.0, side=_side(get("side")) if "side" in cols else "top",
                             part_number=get("part_number"), extra=extra))
    if not placed:
        notes.append(f"{path.name}: no placements read")
    return placed, notes


# --- IPC-D-356 ------------------------------------------------------------------------------------------------

@dataclass
class TestPoint:
    net: str
    ref: str
    pin: str
    x: float                     # mm
    y: float
    side: str                    # top | bottom | both
    drill: float = 0.0           # mm, 0: surface pad
    plated: bool = True
    width: float = 0.0
    height: float = 0.0
    rotation: float = 0.0
    via: bool = False


_REST = re.compile(r"(?:D(\d+)([PU])?)?\s*A(\d\d)X([+-]?\s*\d+)Y([+-]?\s*\d+)(?:X(\d+))?(?:Y(\d+))?(?:R(\d+))?")


def looks_like_ipc356(text: str) -> bool:
    lines = text.splitlines()[:200]
    return sum(1 for ln in lines if ln[:3] in ("317", "327", "367")) >= 1 and \
        any(ln.startswith(("P ", "C ", "999", "317", "327")) for ln in lines)


def read_ipc356(path: Path, text: str | None = None) -> tuple[list[TestPoint], list[str]]:
    path = Path(path)
    if text is None:
        text = path.read_text(encoding="latin-1", errors="replace")
    notes: list[str] = []
    unit = 0.0001 * INCH              # default: inches, 0.0001
    names: dict[str, str] = {}
    points: list[TestPoint] = []
    for raw in text.splitlines():
        line = raw.rstrip("\r\n")
        if line.startswith("P "):
            m = re.match(r"P\s+UNITS\s+(CUST\s*(\d)|SI|ENGLISH)", line, re.I)
            if m:
                if m.group(1).upper().startswith("SI") or m.group(2) == "1":
                    unit = 0.001
                else:
                    unit = 0.0001 * INCH
            m = re.match(r"P\s+(NNAME\d+)\s+(.+?)\s*$", line)
            if m:
                names[m.group(1)] = m.group(2)
            continue
        code = line[:3]
        if code not in ("317", "327", "367"):
            continue
        net = line[3:17].strip()
        net = names.get(net, net)
        ref = line[20:26].strip()
        pin = line[27:31].strip()
        m = _REST.search(line[32:]) or _REST.search(line[26:])
        if not m:
            continue
        drill = int(m.group(1)) * unit if m.group(1) else 0.0
        access = int(m.group(3))
        x = int(m.group(4).replace(" ", "")) * unit
        y = int(m.group(5).replace(" ", "")) * unit
        w = int(m.group(6)) * unit if m.group(6) else 0.0
        h = int(m.group(7)) * unit if m.group(7) else w
        side = "both" if code == "317" or access == 0 else ("top" if access == 1 else "bottom")
        points.append(TestPoint(net=net, ref=ref, pin=pin, x=x, y=y, side=side, drill=drill,
                                plated=(m.group(2) != "U") and code != "367", width=w, height=h,
                                rotation=float(m.group(8) or 0), via=ref.upper() == "VIA"))
    if not points:
        notes.append(f"{path.name}: no IPC-D-356 test records (317/327)")
    return points, notes


def expand_designators(text: str) -> list[str]:
    """'R1, R3-R5 C2' -> R1 R3 R4 R5 C2 (also R3-5 and R3..R5)."""
    refs: list[str] = []
    for token in re.split(r"[,;\s]+", text.strip()):
        if not token:
            continue
        m = re.fullmatch(r"([A-Za-z]+)(\d+)(?:-|\.\.|~)([A-Za-z]*)(\d+)", token)
        if m and (not m.group(3) or m.group(3) == m.group(1)) and int(m.group(4)) >= int(m.group(2)) and \
                int(m.group(4)) - int(m.group(2)) < 500:
            refs += [f"{m.group(1)}{k}" for k in range(int(m.group(2)), int(m.group(4)) + 1)]
        elif re.fullmatch(r"[A-Za-z]+[\w.]*\d[\w.]*|[A-Za-z]+\d+", token):
            refs.append(token)
    return refs


def read_text(path: Path) -> str:
    return io.open(path, encoding="utf-8-sig", errors="replace").read()
