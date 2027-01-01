"""Drawings in and out: SVG, DXF, LightBurn projects (.lbrn2, .lbrn), PDF, pictures; and G-code to look at.

What is read becomes {"shapes": [...], "layers": [...], "notes": [what was left out]}. Layers are told apart by their colours."""
from __future__ import annotations

import base64
import io
import math
import re
import xml.etree.ElementTree as ET
from typing import Any

import numpy as np

from . import shapes
from . import text as writing

MOST = 40_000                                               # shapes of one file
READS = (".svg", ".dxf", ".lbrn2", ".lbrn", ".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff", ".gcode", ".nc", ".gc", ".json", ".laser")
WRITES = (".svg", ".dxf", ".lbrn2", ".pdf")
PX = 25.4 / 96


def read(name: str, data: bytes) -> dict[str, Any]:
    ending = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ending == ".svg":
        made = svg(data)
    elif ending == ".dxf":
        made = dxf(data)
    elif ending in (".lbrn2", ".lbrn"):
        made = lightburn(data)
    elif ending == ".pdf":
        made = pdf(data)
    elif ending in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff"):
        made = image(data, name)
    elif ending in (".gcode", ".nc", ".gc"):
        made = toolpath(data)
    elif ending == ".dwg":
        raise ValueError("DWG files cannot be read. Save the drawing as DXF")
    else:
        raise ValueError(f"{ending or 'this'} is no drawing the Lab reads: {', '.join(READS)}")
    if len(made["shapes"]) > MOST:
        raise ValueError(f"this file has {len(made['shapes'])} shapes; {MOST} are the most")
    for n, shape in enumerate(made["shapes"]):
        shape.setdefault("id", f"f{n + 1}")
    used = {s["layer"] for s in made["shapes"]}
    made["layers"] = [q for q in made["layers"] if q["id"] in used]
    return made


def _tree(data: bytes) -> ET.Element:
    if re.search(rb"<!ENTITY", data[:65536], re.I) and not re.search(rb'<!ENTITY\s+ns_\w+\s+"[^"&]*"', data[:65536]):
        raise ValueError("this file defines its own entities and is not read")
    try:
        return ET.fromstring(data)
    except ET.ParseError as error:
        raise ValueError(f"this file is damaged: {error}") from None


class _Layers:
    """Colours as layers: what is only filled is engraved, what has a line is cut or scored."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict[str, Any]] = {}

    def of(self, colour: str, filled: bool, name: str = "") -> str:
        key = (colour.lower(), "fill" if filled else "line")
        if key not in self.rows:
            self.rows[key] = {"id": f"l{len(self.rows) + 1}", "name": name or f"{'Engrave' if filled else 'Line'} {colour}", "colour": colour.lower(), "output": True, "steps": [{"mode": key[1]}]}
        return self.rows[key]["id"]

    def all(self) -> list[dict[str, Any]]:
        return list(self.rows.values())


# -- SVG --------------------------------------------------------------------------------------------------------------------
_UNITS = {"": PX, "px": PX, "pt": 25.4 / 72, "pc": 25.4 / 6, "mm": 1.0, "cm": 10.0, "in": 25.4, "q": 0.25}
_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_NAMES = {"black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000", "lime": "#00ff00", "blue": "#0000ff", "yellow": "#ffff00", "cyan": "#00ffff", "aqua": "#00ffff", "magenta": "#ff00ff", "fuchsia": "#ff00ff", "gray": "#808080",
          "grey": "#808080", "orange": "#ffa500", "purple": "#800080", "brown": "#a52a2a", "pink": "#ffc0cb", "navy": "#000080", "teal": "#008080", "maroon": "#800000", "olive": "#808000", "silver": "#c0c0c0"}


def _length(value: str | None, whole: float = 0.0) -> float | None:
    """In px, the unit of the file's numbers."""
    found = re.fullmatch(r"\s*([-+.\deE]+)\s*([a-zA-Z%]*)\s*", value or "")
    if not found:
        return None
    try:
        number = float(found[1])
    except ValueError:
        return None
    unit = found[2].lower()
    return number * whole / 100 if unit == "%" else number * 16 if unit == "em" else number * _UNITS.get(unit, PX) / PX


def _colour(value: str | None) -> str | None:
    value = (value or "").strip().lower()
    if value in ("", "none", "transparent", "inherit"):
        return None
    if re.fullmatch(r"#[0-9a-f]{6}", value):
        return value
    if re.fullmatch(r"#[0-9a-f]{3}", value):
        return "#" + "".join(2 * c for c in value[1:])
    if value.startswith("rgb"):
        found = re.findall(r"([\d.]+)(%?)", value)[:3]
        if len(found) == 3:
            return "#" + "".join(f"{min(255, round(float(a) * (2.55 if p else 1))):02x}" for a, p in found)
    return _NAMES.get(value, "#000000")


def _matrix(text: str | None) -> list[float]:
    m = [1.0, 0, 0, 1, 0, 0]
    for what, inner in re.findall(r"(\w+)\s*\(([^)]*)\)", text or ""):
        v = [float(q) for q in _NUMBER.findall(inner)]
        try:
            if what == "matrix":
                n = v[:6]
            elif what == "translate":
                n = [1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0]
            elif what == "scale":
                n = [v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0]
            elif what == "rotate":
                c, s = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
                x, y = (v[1], v[2]) if len(v) > 2 else (0, 0)
                n = [c, s, -s, c, x - c * x + s * y, y - s * x - c * y]
            elif what == "skewX":
                n = [1, 0, math.tan(math.radians(v[0])), 1, 0, 0]
            elif what == "skewY":
                n = [1, math.tan(math.radians(v[0])), 0, 1, 0, 0]
            else:
                continue
            m = shapes.times(m, n)
        except (IndexError, ValueError):
            continue
    return m


def path_of(d: str) -> list[shapes.Path]:
    """SVG's path language."""
    made: list[shapes.Path] = []
    nodes: list[list[float]] = []
    n = shapes.node
    x = y = sx = sy = 0.0
    last, control = "", (0.0, 0.0)

    def done(closed: bool) -> None:
        nonlocal nodes
        if closed and len(nodes) > 2 and math.dist(nodes[0][:2], nodes[-1][:2]) < 1e-6:
            nodes[0][2:4] = nodes[-1][2:4]
            nodes.pop()
        if len(nodes) > 1:
            made.append({"closed": closed, "nodes": nodes})
        nodes = []

    def begin() -> None:
        if not nodes:
            nodes.append(n(x, y))
    for what, inner in re.findall(r"([MmLlHhVvCcSsQqTtAaZz])([^MmLlHhVvCcSsQqTtAaZz]*)", d):
        up, rel = what.upper(), what.islower()
        if up == "Z":
            done(True)
            x, y, last = sx, sy, "Z"
            continue
        if up == "A":                                           # flags may stand without a space after them
            v = []
            for q in re.finditer(r"\s*,?\s*([-+]?[\d.]+(?:[eE][-+]?\d+)?)\s*,?\s*([-+]?[\d.]+(?:[eE][-+]?\d+)?)\s*,?\s*([-+]?[\d.]+(?:[eE][-+]?\d+)?)\s*,?\s*([01])\s*,?\s*([01])\s*,?\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*,?\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)", inner):
                v += [float(k) for k in q.groups()]
        else:
            v = [float(q) for q in _NUMBER.findall(inner)]
        size = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7}[up]
        for k in range(0, len(v) - size + 1, size):
            p = v[k:k + size]
            ox, oy = (x, y) if rel else (0.0, 0.0)
            if up == "M":
                if k == 0:
                    done(False)
                    x, y = ox + p[0], oy + p[1]
                    sx, sy = x, y
                    last = "M"
                    continue
                begin()
                x, y = ox + p[0], oy + p[1]
                nodes.append(n(x, y))
            elif up in "LHV":
                begin()
                x, y = (ox + p[0], oy + p[1]) if up == "L" else (ox + p[0], y) if up == "H" else (x, oy + p[0])
                nodes.append(n(x, y))
            elif up in "CS":
                begin()
                if up == "C":
                    a, b, to = (ox + p[0], oy + p[1]), (ox + p[2], oy + p[3]), (ox + p[4], oy + p[5])
                else:
                    a = (2 * x - control[0], 2 * y - control[1]) if last in "CS" and last else (x, y)
                    b, to = (ox + p[0], oy + p[1]), (ox + p[2], oy + p[3])
                nodes[-1][4:] = a
                nodes.append(n(*to, *b))
                control, (x, y) = b, to
            elif up in "QT":
                begin()
                if up == "Q":
                    c, to = (ox + p[0], oy + p[1]), (ox + p[2], oy + p[3])
                else:
                    c, to = (2 * x - control[0], 2 * y - control[1]) if last in "QT" and last else (x, y), (ox + p[0], oy + p[1])
                nodes[-1][4:] = [x + 2 / 3 * (c[0] - x), y + 2 / 3 * (c[1] - y)]
                nodes.append(n(*to, to[0] + 2 / 3 * (c[0] - to[0]), to[1] + 2 / 3 * (c[1] - to[1])))
                control, (x, y) = c, to
            elif up == "A":
                begin()
                to = (ox + p[5], oy + p[6])
                _elliptic(nodes, (x, y), to, abs(p[0]), abs(p[1]), p[2], bool(p[3]), bool(p[4]))
                x, y = to
            last = up
    done(False)
    return made


def _elliptic(nodes: list[list[float]], a: tuple[float, float], b: tuple[float, float], rx: float, ry: float, turn: float, large: bool, sweep: bool) -> None:
    if rx < 1e-9 or ry < 1e-9 or math.dist(a, b) < 1e-9:
        nodes.append(shapes.node(*b))
        return
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    px, py = (c * (a[0] - b[0]) + s * (a[1] - b[1])) / 2, (-s * (a[0] - b[0]) + c * (a[1] - b[1])) / 2
    grow = math.sqrt(max(1.0, (px / rx) ** 2 + (py / ry) ** 2))
    rx, ry = rx * grow, ry * grow
    k = math.sqrt(max(0.0, (rx * ry) ** 2 - (rx * py) ** 2 - (ry * px) ** 2) / ((rx * py) ** 2 + (ry * px) ** 2)) * (-1 if large == sweep else 1)
    qx, qy = k * rx * py / ry, -k * ry * px / rx
    start = math.atan2((py - qy) / ry, (px - qx) / rx)
    over = (math.atan2((-py - qy) / ry, (-px - qx) / rx) - start) % (2 * math.pi)
    over = over if sweep else over - 2 * math.pi
    m = [c * rx, s * rx, -s * ry, c * ry, c * qx - s * qy + (a[0] + b[0]) / 2, s * qx + c * qy + (a[1] + b[1]) / 2]
    row = shapes.moved(shapes.arc(0, 0, 1, start, over), m)["nodes"]
    nodes[-1][4:] = row[0][4:]
    row[-1][:2] = b
    nodes += row[1:]


def svg(data: bytes) -> dict[str, Any]:
    root = _tree(data)
    wide, high = _length(root.get("width")), _length(root.get("height"))
    view = [float(q) for q in _NUMBER.findall(root.get("viewBox") or "")]
    m = [1.0, 0, 0, 1, 0, 0]
    if len(view) == 4 and view[2] > 0 and view[3] > 0:
        if root.get("width", "").strip().endswith("%"):
            wide = None
        if root.get("height", "").strip().endswith("%"):
            high = None
        kx = (wide or (high * view[2] / view[3] if high else view[2])) / view[2]
        ky = (high or (wide * view[3] / view[2] if wide else view[3])) / view[3]
        if root.get("preserveAspectRatio", "").strip() != "none":
            kx = ky = min(kx, ky)
        m = [kx, 0, 0, ky, -view[0] * kx, -view[1] * ky]
        high = high or view[3] * ky
    layers, found, notes = _Layers(), [], set()
    sheets, ids = _sheets(root), {e.get("id"): e for e in root.iter() if e.get("id")}
    counter = [0]

    def style_of(e: ET.Element, held: dict[str, str]) -> dict[str, str]:
        own = {k: v for k, v in held.items() if k not in ("opacity", "display")}
        for name in ("fill", "stroke", "display", "visibility", "font-size", "font-family", "font-weight", "font-style", "text-anchor", "color", "stroke-width", "fill-opacity", "stroke-opacity"):
            if e.get(name) is not None:
                own[name] = str(e.get(name))
        tag = e.tag.rsplit("}", 1)[-1]
        for selector, rules in sheets:
            if selector == tag or selector.startswith(".") and selector[1:] in (e.get("class") or "").split() or selector.startswith("#") and selector[1:] == e.get("id"):
                own.update(rules)
        own.update(_rules(e.get("style") or ""))
        return {**own, **{k: held[k] for k, v in own.items() if v == "inherit" and k in held}}

    def keep(paths: list[shapes.Path], m: list[float], style: dict[str, str], e: ET.Element, group: str | None, origin: dict[str, Any] | None = None) -> None:
        line, fill = (_colour(style.get("color") if style.get(k) == "currentcolor" else style.get(k, usual)) for k, usual in (("stroke", "none"), ("fill", "black")))
        if line is not None and style.get("stroke-opacity") == "0":
            line = None
        if fill is not None and style.get("fill-opacity") == "0":
            fill = None
        if line is None and (fill is None or fill == "#ffffff"):
            return
        layer = layers.of(line, False) if line is not None else layers.of(fill, True)
        shape = {"layer": layer, "m": [float(v) for v in _up(m, high)], "paths": paths}
        if e.get("id"):
            shape["name"] = e.get("id")
        if group:
            shape["group"] = group
        found.append(shape)

    def walk(e: ET.Element, m: list[float], style: dict[str, str], group: str | None, deep: int) -> None:
        if deep > 60 or len(found) > MOST or not isinstance(e.tag, str):
            return
        tag = e.tag.rsplit("}", 1)[-1]
        if tag in ("defs", "symbol", "clipPath", "mask", "marker", "pattern", "metadata", "title", "desc", "style", "namedview", "linearGradient", "radialGradient", "filter", "script", "foreignObject"):
            if tag == "foreignObject":
                notes.add("text in web form was left out")
            return
        style, m = style_of(e, style), shapes.times(m, _matrix(e.get("transform")))
        if style.get("display") == "none" or style.get("visibility") == "hidden":
            return

        def v(name: str, whole: float = 0.0, usual: float = 0.0) -> float:
            got = _length(e.get(name), whole)
            return usual if got is None else got
        w, h = (view[2], view[3]) if len(view) == 4 else (wide or 0.0, high or 0.0)
        if tag in ("svg", "g", "a", "switch"):
            if tag == "g" and group is None and len(e) > 1 and "groupmode" not in " ".join(e.keys()):
                counter[0] += 1
                group = f"g{counter[0]}"
            if tag == "svg" and deep:
                m = shapes.times(m, [1, 0, 0, 1, v("x", w), v("y", h)])
            for child in e:
                walk(child, m, style, group, deep + 1)
        elif tag == "use":
            to = ids.get((e.get("href") or e.get("{http://www.w3.org/1999/xlink}href") or "").lstrip("#"))
            if to is not None:
                m = shapes.times(m, [1, 0, 0, 1, v("x", w), v("y", h)])
                if to.tag.rsplit("}", 1)[-1] == "symbol":
                    for child in to:
                        walk(child, m, style, group, deep + 1)
                else:
                    walk(to, m, style, group, deep + 1)
        elif tag == "path":
            if paths := path_of(e.get("d") or ""):
                keep(paths, m, style, e, group)
        elif tag == "rect":
            a, b, rx, ry = v("width", w), v("height", h), _length(e.get("rx"), w), _length(e.get("ry"), h)
            rx, ry = (ry if rx is None else rx) or 0.0, (rx if ry is None else ry) or 0.0
            if a > 0 and b > 0:
                rx, ry = min(rx, a / 2), min(ry, b / 2)
                k = ry / rx if rx > 0 and ry > 0 else 1.0
                path = shapes.moved(shapes.rectangle(a, b / k, rx if ry else 0.0), (1, 0, 0, k, v("x", w), v("y", h)))
                keep([path], m, style, e, group)
        elif tag in ("circle", "ellipse"):
            r = v("r", math.hypot(w, h) / math.sqrt(2))
            rx, ry = (r, r) if tag == "circle" else (v("rx", w), v("ry", h))
            if rx > 0 and ry > 0:
                keep([shapes.ellipse(rx, ry, v("cx", w), v("cy", h))], m, style, e, group)
        elif tag == "line":
            keep([shapes.line([(v("x1", w), v("y1", h)), (v("x2", w), v("y2", h))])], m, style, e, group)
        elif tag in ("polyline", "polygon"):
            q = [float(k) for k in _NUMBER.findall(e.get("points") or "")]
            if len(q) >= 4:
                keep([shapes.line(list(zip(q[::2], q[1::2])), tag == "polygon")], m, style, e, group)
        elif tag == "image":
            href = e.get("href") or e.get("{http://www.w3.org/1999/xlink}href") or ""
            a, b = v("width", w), v("height", h)
            if href.startswith("data:image/") and a > 0 and b > 0 and not href.startswith("data:image/svg"):
                layer = layers.of("#808080", True, "Pictures")
                layers.rows[("#808080", "fill")]["steps"] = [{"mode": "picture"}]
                shape = {"layer": layer, "m": [float(q) for q in _up(shapes.times(m, [1, 0, 0, -1, v("x", w), v("y", h) + b]), high)], "picture": {"data": re.sub(r"\s", "", href), "w": a, "h": b}}
                found.append(shape)
            else:
                notes.add("a picture that is not in the file itself was left out")
        elif tag == "text":
            _svg_text(e, m, style, keep, group, notes, v("x", w), v("y", h), style_of)
    for child in root:
        walk(child, m, style_of(root, {}), None, 1)
    return {"shapes": found, "layers": layers.all(), "notes": sorted(notes)}


def _up(m: list[float], high: float | None) -> list[float]:
    """From px with y down to mm with y up, the lower edge of the page at 0."""
    return shapes.times([PX, 0, 0, -PX, 0, (high or 0.0) * PX], m)


def _rules(text: str) -> dict[str, str]:
    return {k.strip().lower(): v.replace("!important", "").strip() for k, _, v in (q.partition(":") for q in text.split(";")) if v.strip()}


def _sheets(root: ET.Element) -> list[tuple[str, dict[str, str]]]:
    made = []
    for e in root.iter():
        if isinstance(e.tag, str) and e.tag.rsplit("}", 1)[-1] == "style":
            for names, inner in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", "".join(e.itertext()), flags=re.S)):
                made += [(q.strip(), _rules(inner)) for q in names.split(",")]
    return made


def _svg_text(e: ET.Element, m: list[float], style: dict[str, str], keep: Any, group: str | None, notes: set[str], x: float, y: float, style_of: Any) -> None:
    fonts = writing.fonts()

    def put(words: str, x: float, y: float, style: dict[str, str]) -> None:
        words = re.sub(r"\s+", " ", words).strip()
        if not words:
            return
        size = _length(style.get("font-size")) or 16.0
        bold, slant = style.get("font-weight", "") in ("bold", "600", "700", "800", "900"), style.get("font-style", "") in ("italic", "oblique")
        family = next((q for name in style.get("font-family", "").split(",") if (q := name.strip(" '\"")) in fonts), None)
        if family is None:
            family = next((q for q in ("Liberation Sans", "DejaVu Sans", "Arial", "Helvetica") if q in fonts), writing.LINE)
            notes.add(f"text in a font that is not on this computer was set in {family}")
        for end in ([" Bold Italic", " Bold Oblique"] if bold and slant else [" Bold"] if bold else [" Italic", " Oblique"] if slant else []):
            if family + end in fonts:
                family += end
                break
        high = size * 0.72 if family == writing.LINE else size * writing.capital(family)
        made = writing.write(words, family, high, {"middle": "center", "end": "right"}.get(style.get("text-anchor", ""), "left"))["paths"]
        if made:
            if family == writing.LINE:                                   # its lines cannot be filled
                style = {**style, "stroke": style.get("fill", "black") if style.get("fill") != "none" else style.get("stroke", "black")}
            keep(made, shapes.times(m, [1, 0, 0, -1, x, y]), style, e, group)
    put(e.text or "", x, y, style)
    for part in e:
        if isinstance(part.tag, str) and part.tag.rsplit("}", 1)[-1] == "tspan":
            x1, y1 = _length((part.get("x") or "").split(" ")[0]), _length((part.get("y") or "").split(" ")[0])
            x, y = x if x1 is None else x1, (y if y1 is None else y1) + (_length(part.get("dy")) or 0.0)
            put("".join(part.itertext()), x, y, style_of(part, style))


# -- DXF --------------------------------------------------------------------------------------------------------------------
_ACI = {1: "#ff0000", 2: "#ffff00", 3: "#00ff00", 4: "#00ffff", 5: "#0000ff", 6: "#ff00ff", 7: "#000000", 8: "#808080", 9: "#c0c0c0", 30: "#ff7f00", 40: "#ffbf00", 140: "#00bfff", 200: "#bf00ff", 250: "#333333"}
_DXF_UNITS = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0, 8: 2.54e-5, 9: 0.0254, 10: 914.4, 13: 0.001, 14: 100.0}


def _aci(number: int) -> str:
    if number in _ACI:
        return _ACI[number]
    if 10 <= number <= 249:                                          # 24 hues with five degrees of brightness, each also pale
        import colorsys
        value = (1.0, 0.65, 0.5, 0.3, 0.15)[number % 10 // 2]
        return "#" + "".join(f"{round(255 * v):02x}" for v in colorsys.hsv_to_rgb((number // 10 - 1) / 24, 0.5 if number % 2 else 1.0, value))
    return "#000000"


def dxf(data: bytes) -> dict[str, Any]:
    if data[:22] == b"AutoCAD Binary DXF\r\n\x1a\x00":
        raise ValueError("this DXF is in binary form. Save it as an ASCII DXF")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("cp1252", "replace")
    rows = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    pairs: list[tuple[int, str]] = []
    try:
        for k in range(0, len(rows) - 1, 2):
            pairs.append((int(rows[k]), rows[k + 1].strip("\n")))
    except ValueError:
        if len(pairs) < 4:
            raise ValueError("this is no DXF file") from None
    if not any(c == 0 and v.strip() == "SECTION" for c, v in pairs[:200]):
        raise ValueError("this is no DXF file")
    units, colours, blocks, main, notes = 1.0, {}, {}, [], set()
    section, entity, block, k = "", None, None, 0
    while k < len(pairs):
        code, value = pairs[k]
        value = value.strip()
        if code == 9 and value == "$INSUNITS" and k + 1 < len(pairs):
            units = _DXF_UNITS.get(int(float(pairs[k + 1][1])), 1.0)
        if code == 0:
            entity = None
            if value == "SECTION" and k + 1 < len(pairs):
                section = pairs[k + 1][1].strip()
            elif value == "LAYER" and section == "TABLES":
                entity = ("LAYER", [])
                colours[len(colours)] = entity
            elif value == "BLOCK":
                block = entity = ("BLOCK", [])
                blocks[id(block)] = (block, [])
            elif value == "ENDBLK":
                block = None
            elif section in ("ENTITIES", "BLOCKS"):
                entity = (value, [])
                if value == "VERTEX" or value == "SEQEND":
                    holder = (blocks[id(block)][1] if block else main)
                    if value == "VERTEX" and holder and holder[-1][0] == "POLYLINE":
                        holder[-1][1].append((-1, entity[1]))
                else:
                    (blocks[id(block)][1] if block else main).append(entity)
        elif entity is not None:
            entity[1].append((code, value))
        k += 1
    shade = {_first(e[1], 2, ""): int(float(_first(e[1], 62, "7"))) for e in colours.values()}
    named = {_first(b[1], 2, ""): (float(_first(b[1], 10, "0")), float(_first(b[1], 20, "0")), inner) for b, inner in blocks.values()}
    layers, found = _Layers(), []
    counter = [0]

    def draw(entities: list[Any], m: list[float], of: str, group: str | None, deep: int) -> None:
        for kind, g in entities:
            if len(found) > MOST:
                return
            name = _first(g, 8, "0")
            name = of if name == "0" and of else name
            number = int(float(_first(g, 62, "256")))
            if shade.get(name, 7) < 0 or _first(g, 60, "0").strip() == "1" or _first(g, 67, "0").strip() == "1":
                continue
            true = _first(g, 420, "")
            colour = f"#{int(true) & 0xffffff:06x}" if true.strip().isdigit() else _aci(abs(shade.get(name, 7)) if number in (0, 256) else abs(number))
            turned = [-1.0, 0, 0, 1, 0, 0] if float(_first(g, 230, "1")) < 0 and kind in ("ARC", "CIRCLE", "LWPOLYLINE", "POLYLINE", "INSERT", "TEXT", "SOLID", "HATCH") else None
            at = shapes.times(m, turned) if turned else m
            if kind == "INSERT":
                inner = named.get(_first(g, 2, ""))
                if inner and deep < 12:
                    f = lambda c, u=0.0: float(_first(g, c, str(u)))                # noqa: E731
                    a = math.radians(f(50))
                    counter[0] += 1
                    for i in range(max(1, min(500, int(f(70, 1))))):
                        for j in range(max(1, min(500, int(f(71, 1))))):
                            c, s = math.cos(a), math.sin(a)
                            to = shapes.times([c, s, -s, c, f(10), f(20)], [f(41, 1), 0, 0, f(42, 1), i * f(44), j * f(45)])
                            draw(inner[2], shapes.times(at, shapes.times(to, [1, 0, 0, 1, -inner[0], -inner[1]])), name, group or f"b{counter[0]}", deep + 1)
                continue
            try:
                paths, filled = _entity(kind, g, notes)
            except (ValueError, IndexError, ZeroDivisionError):
                notes.add(f"a damaged {kind} was left out")
                continue
            if paths:
                shape = {"layer": layers.of(colour, filled, name if name != "0" else ""), "m": [float(v) for v in at], "paths": paths}
                if group:
                    shape["group"] = group
                found.append(shape)
    draw(main, [units, 0, 0, units, 0, 0], "", None, 0)
    return {"shapes": found, "layers": layers.all(), "notes": sorted(notes)}


def _first(g: list[Any], code: int, usual: str) -> str:
    return next((v for c, v in g if c == code), usual)


def _bulged(points: list[tuple[float, float, float]], closed: bool) -> shapes.Path:
    """Points with the bulge of the piece after them: the tangent of a quarter of its arc's angle."""
    nodes = [shapes.node(points[0][0], points[0][1])]
    for (x0, y0, b), (x1, y1, _) in zip(points, points[1:] + ([points[0]] if closed else [])):
        if abs(b) < 1e-9 or math.dist((x0, y0), (x1, y1)) < 1e-12:
            nodes.append(shapes.node(x1, y1))
            continue
        sweep, far = 4 * math.atan(b), math.dist((x0, y0), (x1, y1))
        r = far / 2 / math.sin(sweep / 2)
        up = r * math.cos(sweep / 2)
        cx, cy = (x0 + x1) / 2 - (y1 - y0) / far * up, (y0 + y1) / 2 + (x1 - x0) / far * up
        row = shapes.arc(cx, cy, abs(r), math.atan2(y0 - cy, x0 - cx), sweep)["nodes"]
        if len(row) == 4 and abs(sweep) >= 2 * math.pi - 1e-9:
            row = [*row, row[0]]
        nodes[-1][4:] = row[0][4:]
        row[-1][:2] = [x1, y1]
        nodes += row[1:]
    if closed:
        last = nodes.pop()
        nodes[0][2:4] = last[2:4]
    return {"closed": closed, "nodes": nodes}


def _entity(kind: str, g: list[Any], notes: set[str]) -> tuple[list[shapes.Path], bool]:
    def f(code: int, usual: float = 0.0) -> float:
        return float(_first(g, code, str(usual)))
    if kind == "LINE":
        return [shapes.line([(f(10), f(20)), (f(11), f(21))])], False
    if kind == "CIRCLE":
        return [shapes.ellipse(f(40), f(40), f(10), f(20))], False
    if kind == "ARC":
        a, b = math.radians(f(50)), math.radians(f(51))
        return [shapes.arc(f(10), f(20), f(40), a, (b - a) % (2 * math.pi) or 2 * math.pi)], False
    if kind == "ELLIPSE":
        x, y, k, a, b = f(11), f(21), f(40, 1), f(41), f(42, 2 * math.pi)
        side = -1 if f(230, 1) < 0 else 1
        over = (b - a) % (2 * math.pi) or 2 * math.pi
        return [shapes.moved(shapes.arc(0, 0, 1, a, over), (x, y, -y * k * side, x * k * side, f(10), f(20)))], False
    if kind == "LWPOLYLINE":
        points: list[list[float]] = []
        for c, v in g:
            if c == 10:
                points.append([float(v), 0.0, 0.0])
            elif c in (20, 42) and points:
                points[-1][1 if c == 20 else 2] = float(v)
        return ([_bulged([tuple(p) for p in points], bool(int(f(70)) & 1))] if len(points) > 1 else []), False
    if kind == "POLYLINE":
        flags = int(f(70))
        if flags & 80:
            notes.add("a mesh was left out")
            return [], False
        rows = [q for c, q in g if c == -1 and not int(float(_first(q, 70, "0"))) & 16]
        points = [(float(_first(q, 10, "0")), float(_first(q, 20, "0")), float(_first(q, 42, "0"))) for q in rows]
        return ([_bulged(points, bool(flags & 1))] if len(points) > 1 else []), False
    if kind == "SPLINE":
        return [_spline(g)], False
    if kind in ("SOLID", "TRACE"):
        p = [(f(10 + n), f(20 + n)) for n in range(4)]
        return [shapes.line([p[0], p[1], p[3], p[2]] if p[2] != p[3] else p[:3], True)], True
    if kind in ("TEXT", "MTEXT", "ATTRIB"):
        words = "".join(v for c, v in g if c == 3) + _first(g, 1, "")
        words = re.sub(r"%%[dD]", "°", re.sub(r"%%[cC]", "Ø", re.sub(r"%%[pP]", "±", words)))
        if kind == "MTEXT":
            words = re.sub(r"\\[ACcFfHLlOoQTWKkp][^;\\{}]*;|\\[LlOoKk]|[{}]", "", words.replace("\\P", "\n").replace("\\~", " "))
        if not words.strip():
            return [], False
        across, x, y = int(f(72)), f(10), f(20)
        align, size = "left", f(40, 2.5)
        if kind != "MTEXT" and (across or f(73)) and _first(g, 11, ""):
            align, x, y = {1: "center", 2: "right", 4: "center"}.get(across, "left"), f(11), f(21)
            y -= size * {3: 1.0, 2: 0.5}.get(int(f(73)), 0.0)
        elif kind == "MTEXT":
            place = int(f(71, 1))
            align, lines = ("left", "center", "right")[(place - 1) % 3], words.count("\n")
            y -= size if place <= 3 else size / 2 - lines * 0.8 * size if place <= 6 else -lines * 1.6 * size
        a = math.radians(f(50)) if kind != "MTEXT" or not _first(g, 11, "") else math.atan2(f(21), f(11, 1))
        made = writing.write(words, writing.LINE, max(0.1, size), align)["paths"]
        c, s = math.cos(a), math.sin(a)
        return [shapes.moved(p, (c * f(41, 1) if kind != "MTEXT" else c, s, -s, c, x, y)) for p in made], False
    if kind == "HATCH":
        return _hatch(g), True
    if kind not in ("POINT", "VIEWPORT", "DIMENSION", "ATTDEF", "ACAD_PROXY_ENTITY", "XLINE", "RAY", "LEADER", "IMAGE", "WIPEOUT", "3DFACE", "3DSOLID", "REGION", "MLINE", "OLE2FRAME", "BODY"):
        return [], False
    notes.add(f"{kind} was left out")
    return [], False


def _spline(g: list[Any]) -> shapes.Path:
    degree, flags = int(float(_first(g, 71, "3"))), int(float(_first(g, 70, "0")))
    knots = np.array([float(v) for c, v in g if c == 40])
    x, y, w = ([float(v) for c, v in g if c == code] for code in (10, 20, 41))
    if len(x) < 2:                                                         # only the points it goes through
        fx, fy = ([float(v) for c, v in g if c == code] for code in (11, 21))
        return through(list(zip(fx, fy)), bool(flags & 1))
    control = np.c_[x, y, w if len(w) == len(x) else np.ones(len(x))]
    control[:, :2] *= control[:, 2:]
    if len(knots) != len(x) + degree + 1:
        raise ValueError("knots")
    low, high = knots[degree], knots[-degree - 1]
    spans = np.unique(knots[(knots >= low) & (knots <= high)])
    if degree == 3 and np.allclose(control[:, 2], 1):                               # exact: each span as a cubic of its own

        def blossom(a: float, b: float, c: float, span: int) -> np.ndarray:
            d = [control[k] for k in range(span - 3, span + 1)]
            for r, t in enumerate((a, b, c), 1):
                d = [None] * r + [((knots[j + 4 - r] - t) * d[j - (span - 3) - 1] + (t - knots[j]) * d[j - (span - 3)]) / (knots[j + 4 - r] - knots[j]) for j in range(span - 3 + r, span + 1)]
            return d[3][:2]
        nodes: list[list[float]] = []
        for a, b in zip(spans, spans[1:]):
            span = int(np.searchsorted(knots, a, side="right")) - 1
            p, q, r, s = blossom(a, a, a, span), blossom(a, a, b, span), blossom(a, b, b, span), blossom(b, b, b, span)
            if not nodes:
                nodes.append(shapes.node(*p))
            nodes[-1][4:] = [float(v) for v in q]
            nodes.append(shapes.node(*s, *r))
        path = {"closed": False, "nodes": nodes}
    else:
        t = np.unique(np.concatenate([np.linspace(a, b, 24) for a, b in zip(spans, spans[1:])]))
        points = []
        for v in t:
            span = min(int(np.searchsorted(knots, v, side="right")) - 1, len(x) - 1)
            d = [control[k] for k in range(span - degree, span + 1)]
            for r in range(1, degree + 1):
                for j in range(degree, r - 1, -1):
                    i = j + span - degree
                    below = knots[i + degree - r + 1] - knots[i]
                    u = (v - knots[i]) / below if below else 0.0
                    d[j] = (1 - u) * d[j - 1] + u * d[j]
            points.append(d[degree][:2] / d[degree][2])
        size = float(np.ptp(np.array(points), axis=0).max())
        path = shapes.smooth(np.array(points), False, max(1e-4 * size, 1e-6))
    nodes = path["nodes"]
    if (flags & 1 or len(nodes) > 2) and math.dist(nodes[0][:2], nodes[-1][:2]) < 1e-6 * (1 + abs(nodes[0][0]) + abs(nodes[0][1])) and len(nodes) > 2:
        nodes[0][2:4] = nodes[-1][2:4]
        nodes.pop()
        path["closed"] = True
    return path


def through(points: list[tuple[float, float]], closed: bool = False) -> shapes.Path:
    """A curve through a few points, each with the direction of its neighbours."""
    count, nodes = len(points), []
    for k, (x, y) in enumerate(points):
        a = points[k - 1] if k or closed else points[k]
        b = points[(k + 1) % count] if k < count - 1 or closed else points[k]
        tx, ty = b[0] - a[0], b[1] - a[1]
        far = math.hypot(tx, ty) or 1.0
        p, q = math.dist((x, y), a) / 3 / far, math.dist((x, y), b) / 3 / far
        nodes.append(shapes.node(x, y, x - tx * p, y - ty * p, x + tx * q, y + ty * q))
    return {"closed": closed, "nodes": nodes}


def _hatch(g: list[Any]) -> list[shapes.Path]:
    """Its edges, as lines and arcs."""
    made, k = [], next((n for n, (c, _) in enumerate(g) if c == 91), len(g))

    def value(code: int) -> float:
        nonlocal k
        while k < len(g) and g[k][0] != code:
            k += 1
        if k >= len(g):
            raise IndexError
        k += 1
        return float(g[k - 1][1])
    for _ in range(int(value(91)) if k < len(g) else 0):
        flags = int(value(92))
        if flags & 2:
            bulges, closed, count = int(value(72)), int(value(73)), int(value(93))
            points = []
            for _ in range(count):
                x, y = value(10), value(20)
                points.append((x, y, value(42) if bulges else 0.0))
            if count > 1:
                made.append(_bulged(points, bool(closed)))
            continue
        nodes: list[list[float]] = []
        for _ in range(int(value(93))):
            kind = int(value(72))
            if kind == 1:
                row = shapes.line([(value(10), value(20)), (value(11), value(21))])["nodes"]
            elif kind == 2:
                cx, cy, r, a, b = value(10), value(20), value(40), math.radians(value(50)), math.radians(value(51))
                left = value(73)
                over = (b - a) % (2 * math.pi) or 2 * math.pi
                row = shapes.arc(cx, cy, r, a if left else -a, over if left else -over)["nodes"]
                if over >= 2 * math.pi - 1e-9:
                    row = [*row, list(row[0])]
            else:
                raise ValueError("an edge of this kind")
            if nodes:
                nodes[-1][4:] = row[0][4:]
                nodes += row[1:]
            else:
                nodes = row
        if len(nodes) > 2:
            nodes[0][2:4] = nodes[-1][2:4]
            made.append({"closed": True, "nodes": nodes[:-1]})
    return made


# -- LightBurn --------------------------------------------------------------------------------------------------------------
COLOURS = ("#000000", "#0000ff", "#ff0000", "#00e000", "#d0d000", "#ff8000", "#00e0e0", "#ff00ff", "#b4b4b4", "#0000a0", "#a00000", "#00a000", "#a0a000", "#c08000", "#00a0ff", "#a000a0", "#808080", "#7d87b9", "#bb7784", "#4a6fe3", "#d33f6a", "#8cd78c",
           "#f0b98d", "#f6c4e1", "#fa9ed4", "#500a78", "#b45a00", "#004754", "#86fa88", "#ffdb66")


def lightburn(data: bytes) -> dict[str, Any]:
    root = _tree(data)
    if root.tag != "LightBurnProject":
        raise ValueError("this is no LightBurn project")
    layers, notes, found = {}, set(), []

    def of(number: int) -> str:
        if number not in layers:
            layers[number] = {"id": f"l{number}", "name": f"C{number:02d}", "colour": COLOURS[number % len(COLOURS)], "output": True, "steps": [{"mode": "line"}]}
        return layers[number]["id"]
    for cut in (e for e in root if e.tag in ("CutSetting", "CutSetting_Img")):
        def v(name: str, usual: float = 0.0, e: ET.Element = cut) -> float:
            held = e.find(name)
            return float(held.get("Value")) if held is not None and held.get("Value") not in (None, "") else usual
        layer = of(int(v("index")))
        row = next(q for q in layers.values() if q["id"] == layer)
        name = cut.find("name")
        row["name"] = name.get("Value") if name is not None and name.get("Value") else row["name"]
        kind = cut.get("type") or ""
        step = {"mode": "picture" if cut.tag.endswith("_Img") or kind == "Image" else "fill" if kind in ("Scan", "Scan+Cut") else "offset" if kind == "Offset" else "line", "speed": v("speed", 20), "power": v("maxPower", 50), "least": v("minPower"),
                "passes": max(1, int(v("numPasses", 1))), "interval": v("interval", 0.1), "angle": v("angle"), "kerf": 2 * v("kerf"), "overscan": v("overscan") if v("overscan") else 2.5, "cross": bool(v("crossHatch")), "one_way": not v("bidir", 1), "air": bool(v("runBlower"))}
        row["steps"] = [step] + ([{**step, "mode": "line"}] if kind == "Scan+Cut" else [])
        row["output"] = bool(v("doOutput", 1))
    groups = [0]

    def walk(e: ET.Element, m: list[float], group: str | None, deep: int = 0) -> None:
        kind, held = e.get("Type"), e.find("XForm")
        own = [float(q) for q in (held.text or "").split()] if held is not None else []
        m = shapes.times(m, own) if len(own) == 6 else m
        if kind == "Group":
            groups[0] += 1
            for child in e.iterfind("Children/Shape"):
                if deep < 40:
                    walk(child, m, group or f"g{groups[0]}", deep + 1)
            return
        f = lambda name, usual=0.0: float(e.get(name) or usual)                      # noqa: E731
        shape: dict[str, Any] = {"layer": of(int(f("CutIndex"))), "m": [float(v) for v in m]}
        if group:
            shape["group"] = group
        if kind == "Rect":
            r = f("Cr")
            shape["paths"] = [shapes.rectangle(f("W"), f("H"), abs(r), -f("W") / 2, -f("H") / 2, r < 0)]
        elif kind == "Ellipse":
            shape["paths"] = [shapes.ellipse(f("Rx"), f("Ry"))]
        elif kind == "Polygon":
            shape["paths"] = [shapes.polygon(int(f("N", 6)), f("Rx", 10))]
        elif kind == "Path":
            shape["paths"] = _lb_path(e)
        elif kind == "Text":
            inner = e.find("BackupPath")
            if inner is None:
                notes.add("a text without its outline was left out")
                return
            shape["paths"] = _lb_path(inner)
        elif kind == "Bitmap":
            raw = base64.b64decode(e.get("Data") or "")
            shape["picture"] = {"data": f"data:image/{'png' if raw[:4] == bytes([137, 80, 78, 71]) else 'jpeg' if raw[:2] == bytes([255, 216]) else 'bmp'};base64," + (e.get("Data") or ""), "w": f("W"), "h": f("H")}
            shape["m"] = shapes.times(shape["m"], [1, 0, 0, 1, -f("W") / 2, -f("H") / 2])
        else:
            notes.add(f"{kind} was left out")
            return
        if shape.get("paths") or shape.get("picture"):
            found.append(shape)
    for e in root.iterfind("Shape"):
        walk(e, [1, 0, 0, 1, 0, 0], None)
    return {"shapes": found, "layers": list(layers.values()), "notes": sorted(notes)}


def _lb_path(e: ET.Element) -> list[shapes.Path]:
    points: list[list[float]] = []
    if e.find("VertList") is not None:
        for x, y, rest in re.findall(r"V([-\d.eE]+) ([-\d.eE]+)((?:c\d[xy][-\d.eE]+)*)", e.findtext("VertList") or ""):
            c = {k: float(v) for k, v in re.findall(r"(c\d[xy])([-\d.eE]+)", rest)}
            x, y = float(x), float(y)
            points.append(shapes.node(x, y, c.get("c1x", x) if "c1y" in c else x, c.get("c1y", y), c.get("c0x", x) if "c0y" in c else x, c.get("c0y", y)))
        listed = e.findtext("PrimList") or ""
        if "LineClosed" in listed or "LineOpen" in listed:
            return [{"closed": "LineClosed" in listed, "nodes": [shapes.node(*p[:2]) for p in points]}]
        prims = [(k, int(a), int(b)) for k, a, b in re.findall(r"([LB])(\d+) (\d+)", listed)]
    else:
        for q in e.iterfind("V"):
            x, y = float(q.get("vx")), float(q.get("vy"))
            points.append(shapes.node(x, y, float(q.get("c1x") or x), float(q.get("c1y") or y), float(q.get("c0x") or x), float(q.get("c0y") or y)))
        prims = [(q.get("T") or "L", int(q.get("p0")), int(q.get("p1"))) for q in e.iterfind("P")]
    made: list[shapes.Path] = []
    nodes: list[list[float]] = []
    first = last = -1
    for kind, a, b in prims:
        if a >= len(points) or b >= len(points):
            raise ValueError("a path of this file is damaged")
        if a != last or not nodes:
            if len(nodes) > 1:
                made.append({"closed": False, "nodes": nodes})
            nodes, first = [shapes.node(*points[a][:2])], a
        if kind == "B":
            nodes[-1][4:] = points[a][4:]
        into = points[b][2:4] if kind == "B" else points[b][:2]
        if b == first:
            nodes[0][2:4] = into
            made.append({"closed": True, "nodes": nodes})
            nodes, last = [], -1
        else:
            nodes.append(shapes.node(*points[b][:2], *into))
            last = b
    if len(nodes) > 1:
        made.append({"closed": False, "nodes": nodes})
    return made


# -- PDF, pictures, G-code -----------------------------------------------------------------------------------------------------
def pdf(data: bytes, page: int = 0) -> dict[str, Any]:
    """The lines of one page; text as outlines is kept, text in fonts is not."""
    import ctypes

    import pypdfium2 as pdfium
    import pypdfium2.raw as c
    try:
        doc = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as error:
        raise ValueError(f"this PDF cannot be read: {error}") from None
    notes, layers = set(), _Layers()
    if len(doc) > 1:
        notes.add(f"only the first of {len(doc)} pages was read")
    sheet, k = doc[page], 25.4 / 72
    made = []
    for held in sheet.get_objects(max_depth=12):
        if held.type == c.FPDF_PAGEOBJ_TEXT:
            notes.add("text in fonts was left out. Turn it into outlines where the file was made")
        if held.type != c.FPDF_PAGEOBJ_PATH:
            continue
        m, outer = [1.0, 0, 0, 1, 0, 0], held
        while outer is not None:                                       # a form in a form has the matrices of both
            at = c.FS_MATRIX()
            c.FPDFPageObj_GetMatrix(outer.raw, ctypes.byref(at))
            m = shapes.times([at.a, at.b, at.c, at.d, at.e, at.f], m)
            outer = getattr(outer, "container", None)
        paths, nodes, bend = [], [], []
        for j in range(c.FPDFPath_CountSegments(held.raw)):
            piece = c.FPDFPath_GetPathSegment(held.raw, j)
            x, y = ctypes.c_float(), ctypes.c_float()
            c.FPDFPathSegment_GetPoint(piece, x, y)
            kind, x, y = c.FPDFPathSegment_GetType(piece), x.value, y.value
            if kind == c.FPDF_SEGMENT_MOVETO:
                if len(nodes) > 1:
                    paths.append({"closed": False, "nodes": nodes})
                nodes = [shapes.node(x, y)]
            elif kind == c.FPDF_SEGMENT_LINETO:
                nodes.append(shapes.node(x, y))
            elif kind == c.FPDF_SEGMENT_BEZIERTO:
                bend.append((x, y))
                if len(bend) == 3:
                    nodes[-1][4:] = bend[0]
                    nodes.append(shapes.node(*bend[2], *bend[1]))
                    bend = []
            if c.FPDFPathSegment_GetClose(piece) and len(nodes) > 1:
                if math.dist(nodes[0][:2], nodes[-1][:2]) < 1e-4 and len(nodes) > 2:
                    nodes[0][2:4] = nodes[-1][2:4]
                    nodes.pop()
                paths.append({"closed": True, "nodes": nodes})
                nodes = []
        if len(nodes) > 1:
            paths.append({"closed": False, "nodes": nodes})
        mode, line = ctypes.c_int(), ctypes.c_int()
        c.FPDFPath_GetDrawMode(held.raw, mode, line)
        if not paths or not (mode.value or line.value):
            continue
        r, g, b, a = (ctypes.c_uint() for _ in range(4))
        (c.FPDFPageObj_GetStrokeColor if line.value else c.FPDFPageObj_GetFillColor)(held.raw, r, g, b, a)
        colour = f"#{r.value:02x}{g.value:02x}{b.value:02x}"
        if not line.value:
            if colour == "#ffffff":
                continue
            paths = [{**p, "closed": True} for p in paths]
        made.append({"layer": layers.of(colour, not line.value), "m": [float(v) for v in shapes.times([k, 0, 0, k, 0, 0], m)], "paths": paths})
    return {"shapes": made, "layers": layers.all(), "notes": sorted(notes)}


def image(data: bytes, name: str = "") -> dict[str, Any]:
    from PIL import Image, ImageOps
    try:
        held = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        held.load()
    except (OSError, Image.DecompressionBombError):
        raise ValueError("this picture cannot be read: it is damaged, or of an unknown kind") from None
    per = held.info.get("dpi", (0, 0))[0]
    per = float(per) if per and 30 <= float(per) <= 5000 else 0.0
    wide = held.width / per * 25.4 if per else min(100.0, held.width * PX)
    kind = {"PNG": "png", "JPEG": "jpeg", "GIF": "gif", "WEBP": "webp"}.get(getattr(Image.open(io.BytesIO(data)), "format", ""))
    if kind is None or held.getexif().get(274, 1) != 1 or len(data) > 12_000_000:
        out = io.BytesIO()
        flat = held.convert("RGBA" if held.mode in ("RGBA", "LA", "PA") or "transparency" in held.info else "L" if held.mode in ("1", "L", "I;16") else "RGB")
        if max(flat.size) > 6000:
            flat.thumbnail((6000, 6000))
        flat.save(out, "PNG")
        data, kind = out.getvalue(), "png"
    shape = {"layer": "l1", "m": [1, 0, 0, 1, 0, 0], "name": name.rsplit("/", 1)[-1], "picture": {"data": f"data:image/{kind};base64," + base64.b64encode(data).decode(), "w": wide, "h": wide * held.height / held.width}}
    return {"shapes": [shape], "layers": [{"id": "l1", "name": "Pictures", "colour": "#808080", "output": True, "steps": [{"mode": "picture"}]}], "notes": []}


def toolpath(data: bytes) -> dict[str, Any]:
    """The lit movements of a G-code file as lines."""
    x = y = s = 0.0
    lit, rel, motion, unit = False, False, 0, 1.0
    paths, nodes = [], []
    for row in data.decode("utf-8", "replace").splitlines():
        row = re.sub(r"\([^)]*\)|;.*", "", row).upper()
        words = [(a, float(b)) for a, b in re.findall(r"([A-Z])\s*([-+]?\d*\.?\d+)", row)]
        move: dict[str, float] = {}
        for a, b in words:
            if a == "G":
                if b in (0, 1, 2, 3):
                    motion = int(b)
                elif b in (90, 91):
                    rel = b == 91
                elif b in (20, 21):
                    unit = 25.4 if b == 20 else 1.0
            elif a == "M" and b in (3, 4, 5):
                lit = b != 5
            elif a == "S":
                s = b
            elif a in "XYIJR":
                move[a] = b * unit
        if not {"X", "Y"} & move.keys():
            continue
        tx, ty = (x + move.get("X", 0), y + move.get("Y", 0)) if rel else (move.get("X", x), move.get("Y", y))
        if motion and lit and s > 0:
            if not nodes:
                nodes = [shapes.node(x, y)]
            if motion == 1 or "I" not in move and "J" not in move:
                nodes.append(shapes.node(tx, ty))
            else:
                cx, cy = x + move.get("I", 0), y + move.get("J", 0)
                a, b = math.atan2(y - cy, x - cx), math.atan2(ty - cy, tx - cx)
                over = (b - a) % (2 * math.pi) or 2 * math.pi
                over = over if motion == 3 else (over - 2 * math.pi) or -2 * math.pi
                arc = shapes.arc(cx, cy, math.hypot(x - cx, y - cy), a, over)["nodes"]
                arc = [*arc, list(arc[0])] if abs(over) >= 2 * math.pi - 1e-9 else arc
                nodes[-1][4:] = arc[0][4:]
                nodes += arc[1:]
        elif nodes:
            paths.append({"closed": False, "nodes": nodes})
            nodes = []
        x, y = tx, ty
    if nodes:
        paths.append({"closed": False, "nodes": nodes})
    if not paths:
        raise ValueError("there is no lit movement in this file")
    return {"shapes": [{"layer": "l1", "m": [1, 0, 0, 1, 0, 0], "paths": paths}], "layers": [{"id": "l1", "name": "G-code", "colour": "#0000ff", "output": False, "steps": [{"mode": "line"}]}], "notes": []}


# -- out ---------------------------------------------------------------------------------------------------------------------
def write(doc: dict[str, Any], ending: str) -> bytes:
    made = {".svg": _to_svg, ".dxf": _to_dxf, ".lbrn2": _to_lightburn, ".pdf": _to_pdf}.get(ending)
    if made is None:
        raise ValueError(f"drawings are written as {', '.join(WRITES)}")
    return made(doc)


def _rows(doc: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any], bool]]:
    layers = {q["id"]: q for q in doc.get("layers") or []}
    usual = {"id": "", "name": "", "colour": "#000000", "steps": []}
    return [(s, q, any(t.get("mode") in ("fill", "offset") for t in q.get("steps") or []) and not any(t.get("mode", "line") == "line" for t in q.get("steps") or [])) for s in doc.get("shapes") or [] if not s.get("hidden") for q in [layers.get(s.get("layer"), usual)]]


def _size(doc: dict[str, Any]) -> tuple[float, float, float, float]:
    boxes = [b for s in doc.get("shapes") or [] if not s.get("hidden") and (b := shapes.box_of(s))]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)) if boxes else (0.0, 0.0, 100.0, 100.0)


def _n(v: float) -> str:
    text = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _straight(a: list[float], b: list[float]) -> bool:
    return math.dist(a[4:], a[:2]) < 1e-9 and math.dist(b[2:4], b[:2]) < 1e-9


def _pairs(path: shapes.Path) -> list[tuple[list[float], list[float]]]:
    nodes = path["nodes"]
    return list(zip(nodes, nodes[1:])) + ([(nodes[-1], nodes[0])] if path.get("closed") and len(nodes) > 1 else [])


def _to_svg(doc: dict[str, Any]) -> bytes:
    from xml.sax.saxutils import quoteattr
    x0, y0, x1, y1 = _size(doc)
    out = ['<?xml version="1.0" encoding="UTF-8"?>', f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{_n(x1 - x0)}mm" height="{_n(y1 - y0)}mm" viewBox="0 0 {_n(x1 - x0)} {_n(y1 - y0)}">']
    for shape, layer, filled in _rows(doc):
        m = shapes.times([1, 0, 0, -1, -x0, y1], shape.get("m") or [1, 0, 0, 1, 0, 0])
        if shape.get("picture"):
            w, h = shape["picture"]["w"], shape["picture"]["h"]
            at = " ".join(_n(v) if k > 3 else f"{v:.6g}" for k, v in enumerate(shapes.times(m, [1, 0, 0, -1, 0, h])))
            out.append(f'<image width="{_n(w)}" height="{_n(h)}" preserveAspectRatio="none" transform="matrix({at})" xlink:href={quoteattr(shape["picture"]["data"])}/>')
            continue
        d = []
        for path in shape.get("paths") or []:
            path = shapes.moved(path, m)
            d.append("M" + " ".join(_n(v) for v in path["nodes"][0][:2]))
            for a, b in _pairs(path):
                d.append("L" + " ".join(_n(v) for v in b[:2]) if _straight(a, b) else "C" + " ".join(_n(v) for v in (*a[4:], *b[2:4], *b[:2])))
            d += ["Z"] if path.get("closed") else []
        look = f'fill="{layer["colour"]}" fill-rule="evenodd" stroke="none"' if filled else f'fill="none" stroke="{layer["colour"]}" stroke-width="0.1"'
        name = f' id={quoteattr(re.sub(chr(92) + "W", "-", str(shape["name"])))}' if shape.get("name") else ""
        out.append(f'<path{name} {look} d="{"".join(d)}"/>')
    return ("\n".join([*out, "</svg>"]) + "\n").encode()


def _to_dxf(doc: dict[str, Any]) -> bytes:
    """AutoCAD 2000: closed straight ones as polylines, curves as exact splines."""
    rows = _rows(doc)
    names: dict[str, tuple[str, int]] = {}
    for _, layer, _ in rows:
        if layer["id"] not in names:
            name = re.sub(r'[<>/\\":;?*|=`,]', "-", str(layer.get("name") or layer["id"] or "0"))[:60] or "0"
            while any(name == q[0] for q in names.values()):
                name += "-"
            colour = str(layer.get("colour") or "#000000")
            rgb = [int(colour[k:k + 2], 16) for k in (1, 3, 5)]
            names[layer["id"]] = (name, min(_ACI, key=lambda q: sum((int(_ACI[q][1 + 2 * k:3 + 2 * k], 16) - rgb[k]) ** 2 for k in range(3))))
    out: list[Any] = [0, "SECTION", 2, "HEADER", 9, "$ACADVER", 1, "AC1015", 9, "$INSUNITS", 70, 4, 9, "$MEASUREMENT", 70, 1, 0, "ENDSEC", 0, "SECTION", 2, "TABLES", 0, "TABLE", 2, "LAYER", 70, len(names)]
    for name, colour in names.values():
        out += [0, "LAYER", 100, "AcDbSymbolTableRecord", 100, "AcDbLayerTableRecord", 2, name, 70, 0, 62, colour, 6, "CONTINUOUS"]
    out += [0, "ENDTAB", 0, "ENDSEC", 0, "SECTION", 2, "ENTITIES"]
    for shape, layer, _ in rows:
        name = names[layer["id"]][0]
        for path in shape.get("paths") or []:
            path = shapes.moved(path, shape.get("m") or [1, 0, 0, 1, 0, 0])
            pairs = _pairs(path)
            if all(_straight(a, b) for a, b in pairs):
                out += [0, "LWPOLYLINE", 100, "AcDbEntity", 8, name, 100, "AcDbPolyline", 90, len(path["nodes"]), 70, int(bool(path.get("closed")))]
                for q in path["nodes"]:
                    out += [10, _n(q[0]), 20, _n(q[1])]
                continue
            control = [pairs[0][0][:2]] + [p for a, b in pairs for p in (a[4:], b[2:4], b[:2])]
            knots = [0] * 4 + [k for k in range(1, len(pairs)) for _ in range(3)] + [len(pairs)] * 4
            out += [0, "SPLINE", 100, "AcDbEntity", 8, name, 100, "AcDbSpline", 210, 0, 220, 0, 230, 1, 70, 9 if path.get("closed") else 8, 71, 3, 72, len(knots), 73, len(control), 74, 0]
            out += [v for k in knots for v in (40, k)]
            for p in control:
                out += [10, f"{p[0]:.6f}", 20, f"{p[1]:.6f}", 30, 0]
    out += [0, "ENDSEC", 0, "EOF"]
    return ("\r\n".join(str(v) for v in out) + "\r\n").encode()


def _to_lightburn(doc: dict[str, Any]) -> bytes:
    from xml.sax.saxutils import quoteattr
    layers = [q for q in doc.get("layers") or []][:30]
    number: dict[str, int] = {}
    for q in layers:                                                       # LightBurn's colours are fixed: the nearest that is free
        rgb = [int(str(q.get("colour") or "#000000")[k:k + 2], 16) for k in (1, 3, 5)]
        number[q["id"]] = min((k for k in range(30) if k not in number.values()), key=lambda k: sum((int(COLOURS[k][1 + 2 * j:3 + 2 * j], 16) - rgb[j]) ** 2 for j in range(3)))
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<LightBurnProject AppVersion="1.4.00" FormatVersion="1" MaterialHeight="0" MirrorX="False" MirrorY="False">']
    from . import plan
    for priority, q in enumerate(layers):
        step = {**plan.STEP, **((q.get("steps") or [{}])[0])}
        image_ = step["mode"] == "picture"
        kind = {"line": "Cut", "fill": "Scan", "offset": "Offset", "picture": "Image"}[step["mode"]]
        values = {"index": number[q["id"]], "name": q.get("name") or q["id"], "minPower": step.get("least") or step["power"], "maxPower": step["power"], "maxPower2": 20, "speed": step["speed"], "numPasses": step["passes"], "interval": step["interval"], "angle": step.get("angle") or 0,
                  "kerf": float(step.get("kerf") or 0) / 2, "overscan": step.get("overscan") or 0, "crossHatch": int(bool(step.get("cross"))), "bidir": int(not step.get("one_way")), "runBlower": int(bool(step.get("air"))), "doOutput": int(q.get("output", True)), "priority": priority}
        tag = "CutSetting_Img" if image_ else "CutSetting"
        out.append(f'<{tag} type="{kind}">' + "".join(f"<{k} Value={quoteattr(_n(v) if isinstance(v, float) else str(v))}/>" for k, v in values.items()) + f"</{tag}>")
    for shape, layer, _ in _rows(doc):
        m, index = shape.get("m") or [1, 0, 0, 1, 0, 0], number.get(layer["id"], 0)
        if shape.get("picture"):
            w, h = shape["picture"]["w"], shape["picture"]["h"]
            at = " ".join(f"{v:.6g}" for v in shapes.times(m, [1, 0, 0, 1, w / 2, h / 2]))
            out.append(f'<Shape Type="Bitmap" CutIndex="{index}" W="{_n(w)}" H="{_n(h)}" Data="{shape["picture"]["data"].split(",", 1)[1]}"><XForm>{at}</XForm></Shape>')
            continue
        points, prims, n = [], [], 0
        for path in shape.get("paths") or []:
            nodes = path["nodes"]
            for x, y, ix, iy, ox, oy in nodes:
                points.append(f"V{x:.6g} {y:.6g}" + (f"c0x{ox:.6g}c0y{oy:.6g}" if math.dist((ox, oy), (x, y)) > 1e-9 else "c0x1") + (f"c1x{ix:.6g}c1y{iy:.6g}" if math.dist((ix, iy), (x, y)) > 1e-9 else "c1x1"))
            for k, (a, b) in enumerate(_pairs(path)):
                prims.append(f"{'L' if _straight(a, b) else 'B'}{n + k} {n + (k + 1) % len(nodes)}")
            n += len(nodes)
        if points:
            out.append(f'<Shape Type="Path" CutIndex="{index}"><XForm>{" ".join(f"{v:.8g}" for v in m)}</XForm><VertList>{"".join(points)}</VertList><PrimList>{"".join(prims)}</PrimList></Shape>')
    return ("\n".join([*out, "</LightBurnProject>"]) + "\n").encode()


def _to_pdf(doc: dict[str, Any]) -> bytes:
    """Lines and fills at their true size. Pictures are left out."""
    x0, y0, x1, y1 = _size(doc)
    k, body = 72 / 25.4, ["0.28 w"]
    for shape, layer, filled in _rows(doc):
        colour = str(layer.get("colour") or "#000000")
        r, g, b = (int(colour[q:q + 2], 16) / 255 for q in (1, 3, 5))
        body.append(f"{r:.3f} {g:.3f} {b:.3f} {'rg' if filled else 'RG'}")
        for path in shape.get("paths") or []:
            path = shapes.moved(path, shapes.times([k, 0, 0, k, -x0 * k, -y0 * k], shape.get("m") or [1, 0, 0, 1, 0, 0]))
            body.append(f"{_n(path['nodes'][0][0])} {_n(path['nodes'][0][1])} m")
            for a, b in _pairs(path):
                body.append(" ".join(_n(v) for v in b[:2]) + " l" if _straight(a, b) else " ".join(_n(v) for v in (*a[4:], *b[2:4], *b[:2])) + " c")
            body += ["h"] if path.get("closed") else []
        if shape.get("paths"):
            body.append("f*" if filled else "S")
    stream = "\n".join(body).encode()
    held = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_n(max(3, (x1 - x0) * k))} {_n(max(3, (y1 - y0) * k))}] /Contents 4 0 R /Resources << >> >>".encode(), b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"]
    out, at = bytearray(b"%PDF-1.4\n"), []
    for n, q in enumerate(held, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % n + q + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 5\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % q for q in at) + b"trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % start
    return bytes(out)
