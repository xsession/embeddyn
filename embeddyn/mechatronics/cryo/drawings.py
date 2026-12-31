"""Workshop drawings of a closed 4 K cryostat: A3 sheets as SVG, and the flat parts 1:1 as DXF for the laser, the water jet or the mill.

Everything follows from the design: vessel, shield, plate and posts. What a design does not say (screws, ports, the cooler's own sizes) is in ``ASSUMED``;
a design changes it with ``drawing: {hole: 130, ...}``. The cooler's sizes are placeholders of the usual size: take them from the drawing that comes with yours.
Lengths are mm. Heights go down from the lower face of the lid, because the cryostat hangs on its lid."""
from __future__ import annotations

import io
import math
import zipfile
from html import escape
from typing import Any

from . import build, materials, thermal

ASSUMED = {
    "hole": (120.0, "clear width of the cooler's neck"), "circle": (145.0, "bolt circle of the cooler's flange"), "bolts": (8.0, "number of its screws M8"),
    "depth1": (230.0, "from the cooler's flange to its first stage"), "depth2": (400.0, "from the cooler's flange to its second stage"),
    "stage1": (105.0, "diameter of the first stage"), "stage2": (60.0, "diameter of the second stage"), "circle1": (90.0, "bolt circle of the first stage, 8 x M6"), "circle2": (48.0, "bolt circle of the second stage, 6 x M5"),
    "pump": (70.0, "hole of the pumping port, DN 63"), "port": (40.0, "holes of the two ports for wires, DN 40"), "small": (28.0, "holes for the gauge and the relief flap, DN 25"),
}
CORD = 5.0                                               # mm of the O-ring
STRAP = 10.0                                             # mm between a cooler's stage and its plate, for copper foil
CUP = {"deep": 8.0, "base": 6.0, "wall": 3.0}            # the metal cup at each end of a post
TAP = {"M4": 3.3, "M5": 4.2, "M6": 5.0, "M8": 6.8}       # drill for the thread
THROUGH = {"M4": 4.5, "M5": 5.5, "M6": 6.6, "M8": 9.0}
NOTE = "General tolerances ISO 2768-mK. Break the edges. Degrease; no marking with felt pens on the vacuum side."


def can(doc: dict[str, Any]) -> str:
    """Why there are no drawings of this design, or nothing if there are."""
    d = thermal.checked(doc)
    s = d["stages"]
    if len(s) != 3 or not (s[0].get("shell") and s[1].get("shell") and s[2]["mass"]) or s[2].get("shell") or any(x["shell"]["bore"] for x in s[:2]) or (s[1].get("cooler"), s[2].get("cooler")) != (1, 2):
        return "Drawings are made for a closed cryostat with a vessel, one shield and one plate on a two-stage cooler, such as the ready 4 K cryostat for a lab bench."
    for a, b in ((0, 1), (1, 2)):
        if not _post(d, a, b):
            return f"Drawings need posts between {s[a]['title']} and {s[b]['title']}: at least three."
    return ""


def _post(d: dict[str, Any], a: int, b: int) -> dict[str, Any] | None:
    return next((r for r in d["links"] if (r["from"], r["to"]) == (d["stages"][a]["name"], d["stages"][b]["name"]) and r["count"] >= 3 and r["area"] > 0), None)


def _tube(area: float) -> tuple[float, float]:
    """Outer and inner diameter of a post with this section, wall 1.5 mm or thinner."""
    wall = min(1.5, math.sqrt(area / math.pi) / 2)
    mean = area / math.pi / wall
    return round(mean + wall, 1), round(mean - wall, 1)


def _ring(n: int, circle: float, first: float, size: float, kind: str, name: str) -> list[dict[str, Any]]:
    return [{"x": circle / 2 * math.cos(a), "y": circle / 2 * math.sin(a), "d": size, "kind": kind, "name": name} for a in (math.radians(first + 360 * k / n) for k in range(n))]


def geometry(doc: dict[str, Any]) -> dict[str, Any]:
    """All sizes, the flat parts with their holes, and ``problems``: what does not fit."""
    why = can(doc)
    if why:
        raise thermal.CryoError(why)
    d = thermal.checked(doc)
    vessel, shield, plate = d["stages"]
    v, s, given = vessel["shell"], shield["shell"], d.get("drawing") or {}
    unknown = set(given) - set(ASSUMED)
    if unknown:
        raise thermal.CryoError(f"drawing: unknown {', '.join(sorted(unknown))}; it knows {', '.join(ASSUMED)}")
    c = {k: thermal._num(given.get(k, value), f"drawing, {text}", 1, 5000) for k, (value, text) in ASSUMED.items()}
    upper, lower = _post(d, 0, 1), _post(d, 1, 2)
    assert upper and lower
    n1, n2 = upper["count"], lower["count"]
    dv, ds = v["diameter"], s["diameter"]
    g: dict[str, Any] = {"name": d["name"], "v": v, "s": s, "c": c, "upper": upper, "lower": lower, "layers": shield["layers"], "titles": [x["title"] for x in d["stages"]]}
    g["lid"], g["bottom"] = float(max(15, math.ceil(1.4 * build.lid(v)))), float(max(4, math.ceil(build.lid(v))))
    g["flange"], g["bolt_circle"], g["groove"], g["ring"] = dv + 60, dv + 40, dv + 14, 15.0
    g["groove_wide"], g["groove_deep"] = 6.5, 4.0         # the cord is squeezed by a fifth and fills three quarters of the groove
    g["shield_top"] = 4.0
    g["tubes"] = (_tube(upper["area"]), _tube(lower["area"]))
    g["cups"] = tuple(round(t[0] + 2 * CUP["wall"], 1) for t in g["tubes"])
    ends = 2 * (CUP["deep"] + CUP["base"])
    g["stand1"], g["stand2"] = upper["length"] + ends, lower["length"] + ends
    g["z_shield"] = g["stand1"]
    g["neck"] = c["depth1"] - (g["z_shield"] - STRAP)
    g["z_plate"] = g["z_shield"] - STRAP + c["depth2"] - c["depth1"] + STRAP
    g["spacer"] = g["z_plate"] - g["z_shield"] - g["shield_top"] - g["stand2"]
    g["z_shield_end"], g["z_end"] = g["z_shield"] + s["length"], v["length"]
    material = max(plate["mass"], key=lambda m: plate["mass"][m])
    kg = 0.9 * plate["mass"][material]                   # a tenth is straps and screws
    g["plate_d"], g["plate_material"] = float(math.floor(ds - 2 * s["wall"] - 40)), material
    g["plate_t"] = float(max(5, round(kg / materials.MATERIALS[material]["density"] / (math.pi / 4 * (g["plate_d"] / 1000) ** 2) * 1000)))
    g["room"] = g["z_shield_end"] - s["wall"] - g["z_plate"] - g["plate_t"]

    around, ports = ds - 50, ds - 30
    lid = [{"x": 0.0, "y": 0.0, "d": c["hole"] + 10, "kind": "cut", "name": "neck of the cooler, weld in"},
           *_ring(1, ports, 90, c["pump"], "cut", "pumping port DN 63, weld in"), *_ring(1, ports, 210, c["port"], "cut", "port for wires DN 40, weld in"), *_ring(1, ports, 330, c["port"], "cut", "port for wires DN 40, weld in"),
           *_ring(1, ports, 0, c["small"], "cut", "relief flap DN 25, weld in"), *_ring(1, ports, 180, c["small"], "cut", "vacuum gauge DN 25, weld in")]
    lid += _ring(n1, around, 30, TAP["M6"], "M6", "post, M6, 10 deep from below")
    screws = max(8, 4 * math.ceil(math.pi * g["bolt_circle"] / 100 / 4))
    lid += _ring(screws, g["bolt_circle"], 180 / screws, THROUGH["M8"], "cut", "through, M8")
    hang = g["plate_d"] - 40
    top = [{"x": 0.0, "y": 0.0, "d": c["stage2"] + 10, "kind": "cut", "name": "second stage goes through"}, *_ring(8, c["circle1"], 22.5, THROUGH["M6"], "cut", "first stage, M6"),
           *_ring(n1, around, 30, THROUGH["M6"], "cut", "post to the lid, M6"), *_ring(n2, hang, 90, THROUGH["M6"], "cut", "spacer to the plate, M6"),
           *_ring(2, hang, 0, 20.0, "cut", "wires; close with foil"), *_ring(12, ds - 2 * s["wall"] - 10, 15, THROUGH["M4"], "cut", "shield, M4")]
    cold = [*_ring(6, c["circle2"], 0, TAP["M5"], "M5", "strap to the second stage, M5 through"), *_ring(n2, hang, 90, THROUGH["M6"], "cut", "post, M6")]
    keep = [(h["x"], h["y"], g["cups"][1] / 2 + 5) for h in cold if h["name"] == "post, M6"]
    for i in range(-40, 41):                             # a grid of M6 as on an optical table
        for j in range(-40, 41):
            x, y = 25.0 * i, 25.0 * j
            if c["stage2"] / 2 + 6 < math.hypot(x, y) < g["plate_d"] / 2 - 8 and all(math.hypot(x - a, y - b) > r for a, b, r in keep):
                cold.append({"x": x, "y": y, "d": TAP["M6"], "kind": "M6", "name": "grid 25 x 25, M6 through"})
    g["screws"] = screws
    ring = [{"x": 0.0, "y": 0.0, "d": dv + 0.5, "kind": "cut", "name": "for the vessel"}, *_ring(screws, g["bolt_circle"], 180 / screws, TAP["M8"], "M8", "M8 through")]
    inner = ds - 2 * s["wall"]
    holder = [{"x": 0.0, "y": 0.0, "d": inner - 20, "kind": "cut", "name": "inside"}, *_ring(12, inner - 10, 15, TAP["M4"], "M4", "M4 through")]

    def disc(key: str, title: str, dia: float, t: float, made_of: str, holes: list[dict[str, Any]], **more: Any) -> dict[str, Any]:
        return {"key": key, "title": title, "d": dia, "t": t, "material": made_of, "holes": holes, **more}
    g["flat"] = [
        disc("lid", "Lid of the vessel", g["flange"], g["lid"], v["material"], lid), disc("flange", "Flange ring of the vessel", g["flange"], g["ring"], v["material"], ring, groove=g["groove"]),
        disc("bottom", "Bottom of the vessel", dv, g["bottom"], v["material"], []), disc("shield-top", "Top plate of the shield", ds, g["shield_top"], s["material"], top),
        disc("shield-ring", "Ring in the shield", inner, 10.0, s["material"], holder), disc("shield-bottom", "Bottom of the shield", inner, s["wall"], s["material"], []),
        disc("plate", plate["title"], g["plate_d"], g["plate_t"], material, cold)]
    g["blanks"] = [{"key": "vessel-sheet", "title": "Vessel, unrolled", "w": math.pi * (dv - v["wall"]), "h": v["length"] - g["bottom"] - 5, "t": v["wall"], "material": v["material"]},
                   {"key": "shield-sheet", "title": "Shield, unrolled", "w": math.pi * (ds - s["wall"]), "h": s["length"] - g["shield_top"], "t": s["wall"], "material": s["material"]}]
    g["problems"] = _problems(g)
    return g


def _problems(g: dict[str, Any]) -> list[str]:
    out, c = [], g["c"]
    if g["neck"] < 20:
        out.append(f"The first stage of the cooler hangs {c['depth1']:g} mm below its flange, but the posts already need {g['z_shield']:g} mm: take a longer cooler or shorter posts.")
    if g["spacer"] < 0:
        out.append(f"The posts of the plate are {-g['spacer']:.0f} mm too long for the distance between the two stages of the cooler.")
    if g["room"] < 20:
        out.append(f"Only {g['room']:.0f} mm are left below the plate: make the shield longer.")
    gap = g["z_end"] - g["bottom"] - g["z_shield_end"]
    if gap < g["layers"] * 0.5 + 5:
        out.append(f"The shield ends {gap:.0f} mm above the bottom of the vessel; {g['layers'] * 0.5 + 5:.0f} mm are needed for the insulation. Make the vessel {math.ceil(g['layers'] * 0.5 + 5 - gap)} mm longer.")
    if c["stage1"] >= c["hole"]:
        out.append("The first stage of the cooler does not go through its neck.")
    if c["stage2"] + 10 > c["circle1"] - THROUGH["M6"] - 2:
        out.append("The second stage needs a hole that reaches the screws of the first stage.")
    for p in g["flat"]:
        found = clash(p)
        if found:
            out.append(f"{p['title']}: {found}.")
    lid, cup = g["flat"][0], g["cups"][0]
    for h in lid["holes"]:
        if h["name"].startswith("post") and any(o["kind"] == "cut" and math.hypot(h["x"] - o["x"], h["y"] - o["y"]) < (cup + o["d"]) / 2 + 1 for o in lid["holes"]):
            out.append("Lid of the vessel: the cup of a post covers a port.")
            break
    return out


def clash(part: dict[str, Any], least: float = 2.0) -> str:
    """Two holes that leave less than ``least`` mm of metal between them, or a hole that leaves less to the edge."""
    holes = part["holes"]
    for i, a in enumerate(holes):
        if part["d"] / 2 - math.hypot(a["x"], a["y"]) - a["d"] / 2 < least and a["d"] < part["d"]:
            return f"the hole “{a['name']}” is too near to the edge"
        for b in holes[i + 1:]:
            if math.hypot(a["x"] - b["x"], a["y"] - b["y"]) - (a["d"] + b["d"]) / 2 < least:
                return f"the holes “{a['name']}” and “{b['name']}” are too near to each other"
    return ""


def cut_list(g: dict[str, Any]) -> list[dict[str, Any]]:
    """The parts to make, with their numbers on the drawing: [{no, what, amount, material, size, kg}]."""
    out: list[dict[str, Any]] = []

    def add(what: str, amount: int, material: str, size: str, mm3: float) -> None:
        out.append({"no": len(out) + 1, "what": what, "amount": amount, "material": materials.MATERIALS[material]["title"], "size": size, "kg": mm3 * 1e-9 * materials.MATERIALS[material]["density"]})
    def flat(key: str) -> dict[str, Any]:
        return next(p for p in g["flat"] if p["key"] == key)
    def disc(key: str) -> None:
        p = flat(key)
        inside = sum(h["d"] ** 2 for h in p["holes"])
        add(p["title"], 1, p["material"], f"Ø {p['d']:g} x {p['t']:g}", math.pi / 4 * (p["d"] ** 2 - inside) * p["t"])
    def blank(k: int, title: str) -> None:
        b = g["blanks"][k]
        add(title, 1, b["material"], f"sheet {b['w']:.0f} x {b['h']:.0f} x {b['t']:g}", b["w"] * b["h"] * b["t"])
    v = g["v"]
    disc("lid")
    neck = g["c"]["hole"]
    add("Neck of the cooler, with flange", 1, v["material"], f"tube Ø {neck + 10:g} x 5, {max(0, g['neck']):.0f} long", math.pi * (neck + 5) * 5 * max(0, g["neck"]) + math.pi / 4 * ((neck + 50) ** 2 - neck ** 2) * 15)
    disc("flange")
    blank(0, "Vessel")
    disc("bottom")
    disc("shield-top")
    disc("shield-ring")
    blank(1, "Shield")
    disc("shield-bottom")
    disc("plate")
    for k, (row, title) in enumerate(((g["upper"], "Post, lid to shield"), (g["lower"], "Post, shield to plate"))):
        a, b = g["tubes"][k]
        add(title, row["count"], row["material"], f"tube Ø {a:g} / {b:g}, {row['length'] + 2 * CUP['deep']:g} long", row["count"] * row["area"] * (row["length"] + 2 * CUP["deep"]))
    cups = [(r["count"], cup, tube[0]) for r, cup, tube in zip((g["upper"], g["lower"]), g["cups"], g["tubes"])]
    add("Cups of the posts", 2 * sum(n for n, *_ in cups), "al6061", " and ".join(f"Ø {cup:g} x {CUP['deep'] + CUP['base']:g}" for _, cup, _ in cups), sum(2 * n * math.pi / 4 * (cup ** 2 * CUP["base"] + (cup ** 2 - tube ** 2) * CUP["deep"]) for n, cup, tube in cups))
    if g["spacer"] > 0:
        add("Spacer above the posts of the plate", g["lower"]["count"], g["s"]["material"], f"Ø {g['cups'][1]:g} x {g['spacer']:g}, M6 at both ends", g["lower"]["count"] * math.pi / 4 * g["cups"][1] ** 2 * g["spacer"])
    return out


# -- drawing ----------------------------------------------------------------------------------------------------------------------------------
class Sheet:
    """An A3 sheet with a frame and a title block. A view has its own scale and place; its lines are given in mm of the part."""

    def __init__(self, title: str, number: str, g: dict[str, Any], material: str = "", scale: str = "") -> None:
        self.title, self.number, self.out = title, number, []
        self.sx = self.sy = 0.0
        self.k = 1.0
        o = self.out
        o.append('<rect x="0" y="0" width="420" height="297" style="fill:#fff;stroke:none"/><rect x="10" y="10" width="400" height="277" class="a"/>')
        o.append('<path class="a" d="M230 252H410M230 252V287M230 264H410M230 276H410M330 264V287M372 264V287"/>')
        for x, y, size, text in ((233, 260, 4.6, title), (233, 271.5, 2.8, g["name"]), (233, 283.5, 2.6, "Made by embeddyn from the design. Check before you cut."), (333, 271.5, 2.8, material), (333, 283.5, 2.8, scale), (375, 271.5, 2.8, "A3, mm"), (375, 283.5, 3.4, number)):
            o.append(self._text(x, y, text, size, "start"))

    @staticmethod
    def _text(x: float, y: float, text: str, size: float = 3.0, anchor: str = "middle", turn: float = 0) -> str:
        spin = f' transform="rotate({turn:g} {x:.2f} {y:.2f})"' if turn else ""
        return f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size:g}" text-anchor="{anchor}"{spin}>{escape(text)}</text>'

    def view(self, x: float, y: float, k: float, title: str = "", below: float = 0) -> None:
        self.sx, self.sy, self.k = x, y, k
        if title:
            self.out.append(self._text(x, y + below, title, 3.4))

    def at(self, x: float, y: float) -> tuple[float, float]:
        return self.sx + self.k * x, self.sy + self.k * y

    def line(self, points: list[tuple[float, float]], cls: str = "b", closed: bool = False) -> None:
        self.out.append(f'<path class="{cls}" d="M' + "L".join(f"{a:.2f} {b:.2f}" for a, b in (self.at(*p) for p in points)) + ("Z" if closed else "") + '"/>')

    def box(self, x0: float, y0: float, x1: float, y1: float, cls: str = "h") -> None:
        self.line([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], cls, True)

    def both(self, x0: float, y0: float, x1: float, y1: float, cls: str = "h") -> None:
        """A part turned round the middle: its cut on the left and on the right."""
        self.box(x0, y0, x1, y1, cls)
        self.box(-x1, y0, -x0, y1, cls)

    def circle(self, x: float, y: float, d: float, cls: str = "b") -> None:
        a, b = self.at(x, y)
        self.out.append(f'<circle class="{cls}" cx="{a:.2f}" cy="{b:.2f}" r="{self.k * d / 2:.2f}"/>')

    def text(self, x: float, y: float, text: str, size: float = 3.0, anchor: str = "middle") -> None:
        self.out.append(self._text(*self.at(x, y), text, size, anchor))

    def across(self, x0: float, x1: float, y: float, far: float, text: str = "") -> None:
        """A width: between two places at the height ``y``, the line ``far`` mm of paper away from it."""
        (a, b), (c, _) = self.at(x0, y), self.at(x1, y)
        line, sign = b + far, 1 if far > 0 else -1
        self.out.append(f'<path class="d" d="M{a:.2f} {b + sign:.2f}V{line + sign * 1.5:.2f}M{c:.2f} {b + sign:.2f}V{line + sign * 1.5:.2f}"/>' + self._arrows(a, line, c, line) + self._text((a + c) / 2, line - 1, text or f"{x1 - x0:g}"))

    def down(self, y0: float, y1: float, x: float, far: float, text: str = "") -> None:
        """A height, the line ``far`` mm of paper beside ``x``."""
        (a, b), (_, c) = self.at(x, y0), self.at(x, y1)
        line, sign = a + far, 1 if far > 0 else -1
        self.out.append(f'<path class="d" d="M{a + sign:.2f} {b:.2f}H{line + sign * 1.5:.2f}M{a + sign:.2f} {c:.2f}H{line + sign * 1.5:.2f}"/>' + self._arrows(line, b, line, c))
        if abs(c - b) > 9:
            self.out.append(self._text(line - 1, (b + c) / 2, text or f"{round(y1 - y0, 1):g}", turn=-90))
        else:
            self.out.append(self._text(line + sign * 2, (b + c) / 2 + 1, text or f"{round(y1 - y0, 1):g}", anchor="start" if sign > 0 else "end"))

    def _arrows(self, a: float, b: float, c: float, d: float) -> str:
        long = math.hypot(c - a, d - b) or 1.0
        inside = long > 7
        ux, uy = (c - a) / long, (d - b) / long
        out = f'<path class="d" d="M{a if inside else a - 5 * ux:.2f} {b if inside else b - 5 * uy:.2f}L{c if inside else c + 5 * ux:.2f} {d if inside else d + 5 * uy:.2f}"/>'
        for x, y, s in ((a, b, 1 if inside else -1), (c, d, -1 if inside else 1)):
            out += f'<path class="k" d="M{x:.2f} {y:.2f}L{x + s * 2.6 * ux - 0.5 * uy:.2f} {y + s * 2.6 * uy + 0.5 * ux:.2f}L{x + s * 2.6 * ux + 0.5 * uy:.2f} {y + s * 2.6 * uy - 0.5 * ux:.2f}Z"/>'
        return out

    def point(self, x: float, y: float, tx: float, ty: float, text: str, ball: bool = False) -> None:
        """A line from the part to a text at ``tx``, ``ty`` of the paper; ``ball``: a number in a circle."""
        a, b = self.at(x, y)
        right = tx >= a
        end = tx - 3.6 if ball and right else tx + 3.6 if ball else tx - 1 if right else tx + 1
        self.out.append(f'<path class="d" d="M{a:.2f} {b:.2f}L{end:.2f} {ty:.2f}"/><circle class="k" cx="{a:.2f}" cy="{b:.2f}" r="0.6"/>')
        self.out.append(f'<circle class="a" cx="{tx:.2f}" cy="{ty:.2f}" r="3.6"/>' + self._text(tx, ty + 1.2, text, 3.4) if ball else self._text(tx, ty + 1, text, 3.0, "start" if right else "end"))

    def notes(self, x: float, y: float, lines: list[str], size: float = 3.0) -> None:
        self.out += [self._text(x, y + n * size * 1.55, t, size, "start") for n, t in enumerate(lines)]

    def table(self, x: float, y: float, widths: list[float], rows: list[list[str]], size: float = 2.6) -> None:
        high = size * 1.75
        for n, row in enumerate(rows):
            at = x
            for w, cell in zip(widths, row):
                self.out.append(self._text(at + 1, y + n * high + high * 0.7, cell, size, "start"))
                at += w
            self.out.append(f'<path class="d" d="M{x:g} {y + (n + 1) * high:.2f}H{x + sum(widths):g}"/>')
        self.out.append(f'<path class="d" d="M{x:g} {y:g}H{x + sum(widths):g}"/>')

    def svg(self) -> str:
        style = "path,circle,rect{fill:none;stroke:#111}.a{stroke-width:.35}.b{stroke-width:.4}.h{stroke-width:.4;fill:url(#hatch)}.c{stroke-width:.18;stroke-dasharray:6 1.2 1 1.2}.d{stroke-width:.16}.t{stroke-width:.25;stroke-dasharray:1.6 .8}.g{stroke-width:.25;fill:#e9eef2}.k{stroke:none;fill:#111}text{font-family:'DejaVu Sans',Arial,sans-serif;fill:#111}"
        return ('<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" viewBox="0 0 420 297"><style>' + style + '</style><defs><pattern id="hatch" width="1.6" height="1.6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                '<path d="M0 0V1.6" style="stroke:#111;stroke-width:.22"/></pattern></defs>' + "".join(self.out) + "</svg>")


SCALES = (2.0, 1.0, 0.5, 0.4, 0.2, 0.1, 0.05, 0.02, 0.01)


def _scale(size: float, paper: float) -> tuple[float, str]:
    k = next((k for k in SCALES if size * k <= paper), SCALES[-1])
    return k, f"{k:g}:1" if k >= 1 else f"1:{1 / k:g}"


def _assembly(g: dict[str, Any]) -> Sheet:
    c, v, s = g["c"], g["v"], g["s"]
    high = max(0, g["neck"]) + 15 + g["lid"] + g["z_end"] + 60
    k, scale = _scale(max(high, 1.6 * g["flange"]), 235)
    sheet = Sheet("Cryostat, section", "1", g, "see the list", scale)
    top = 26 + k * (max(0, g["neck"]) + 15 + g["lid"] + 45)
    sheet.view(118, top, k)
    rv, rs, neck = v["diameter"] / 2, s["diameter"] / 2, max(0.0, g["neck"])
    face = -g["lid"] - neck                              # the cooler's flange sits here
    z1, z2 = face + c["depth1"], face + c["depth2"]
    if g["neck"] >= 0:                                   # measured from the lid's lower face, as geometry() does
        z1, z2 = g["z_shield"] - STRAP, g["z_plate"] - STRAP
    face = z1 - c["depth1"]
    sheet.box(-c["circle"] / 2 - 20, face - 20, c["circle"] / 2 + 20, face, "g")     # the cooler, as it is bought
    sheet.box(-60, face - 60, 60, face - 20, "g")
    for x in (-26, 26):
        sheet.box(x - 13, face, x + 13, z1 - 15, "g")
    sheet.box(-14, z1, 14, z2 - 15, "g")
    sheet.box(-c["stage1"] / 2, z1 - 15, c["stage1"] / 2, z1, "g")
    sheet.box(-c["stage2"] / 2, z2 - 15, c["stage2"] / 2, z2, "g")
    hole = c["hole"] / 2
    sheet.both(hole, face, hole + 25, face + 15)
    sheet.both(hole, face + 15, hole + 5, 0)
    sheet.both(hole + 5, -g["lid"], g["flange"] / 2, 0)
    sheet.both(rv, 0, g["flange"] / 2, g["ring"])
    sheet.both(rv - v["wall"], 5, rv, g["z_end"] - g["bottom"])
    sheet.box(-rv, g["z_end"] - g["bottom"], rv, g["z_end"])
    zs, inner = g["z_shield"], rs - s["wall"]
    sheet.both(c["stage2"] / 2 + 5, zs, rs, zs + g["shield_top"])
    sheet.both(inner - 10, zs + g["shield_top"], inner, zs + g["shield_top"] + 10)
    sheet.both(inner, zs + g["shield_top"], rs, g["z_shield_end"])
    sheet.box(-inner, g["z_shield_end"] - s["wall"], inner, g["z_shield_end"])
    sheet.both(8, z1, c["stage1"] / 2, zs, "t")
    sheet.box(-c["stage2"] / 2, z2, c["stage2"] / 2, g["z_plate"], "t")
    sheet.box(-g["plate_d"] / 2, g["z_plate"], g["plate_d"] / 2, g["z_plate"] + g["plate_t"])
    ends = CUP["deep"] + CUP["base"]
    x1, x2 = s["diameter"] / 2 - 25, g["plate_d"] / 2 - 20
    for x in (-x1, x1):                                  # posts turned into the plane of the section
        a = g["cups"][0] / 2
        sheet.box(x - a, 0, x + a, ends)
        sheet.box(x - a, g["stand1"] - ends, x + a, g["stand1"])
        sheet.box(x - g["tubes"][0][0] / 2, ends, x + g["tubes"][0][0] / 2, g["stand1"] - ends, "b")
    low = zs + g["shield_top"] + max(0, g["spacer"])
    for x in (-x2, x2):
        a = g["cups"][1] / 2
        if g["spacer"] > 0:
            sheet.box(x - a, zs + g["shield_top"], x + a, low)
        sheet.box(x - a, low, x + a, low + ends)
        sheet.box(x - a, g["z_plate"] - ends, x + a, g["z_plate"])
        sheet.box(x - g["tubes"][1][0] / 2, low + ends, x + g["tubes"][1][0] / 2, g["z_plate"] - ends, "b")
    sheet.line([(0, face - 70), (0, g["z_end"] + 15)], "c")
    right = g["flange"] / 2
    sheet.down(0, g["z_end"], -right, -16)
    sheet.down(0, zs, -right, -8)
    sheet.down(zs, g["z_shield_end"], -right, -8)
    sheet.down(face, 0, -right, -8, f"{-face:g}")
    sheet.across(-rv, rv, g["z_end"], 7, f"Ø {v['diameter']:g}")
    sheet.across(-right, right, g["z_end"], 14, f"Ø {g['flange']:g}")
    sheet.down(g["z_plate"] + g["plate_t"], g["z_shield_end"] - s["wall"], 0, 14, f"{g['room']:.0f} for samples")
    rows = cut_list(g)
    aim = {"Lid of the vessel": (right - 14, -g["lid"] / 2), "Neck": (hole + 2.5, (face - g["lid"]) / 2), "Flange ring": (right - 12, g["ring"] / 2), "Vessel": (rv - v["wall"] / 2, g["z_end"] * 0.86), "Bottom of the vessel": (rv * 0.7, g["z_end"] - g["bottom"] / 2),
           "Top plate": (rs - 40, zs + 2), "Ring in": (inner - 5, zs + g["shield_top"] + 5), "Shield": (rs - s["wall"] / 2, g["z_end"] * 0.6), "Bottom of the shield": (rs * 0.8, g["z_shield_end"] - s["wall"] / 2), g["flat"][-1]["title"]: (g["plate_d"] / 2 - 4, g["z_plate"] + g["plate_t"] / 2),
           "Post, lid": (x1, g["stand1"] / 2), "Post, shield": (x2, (low + g["z_plate"]) / 2), "Cups": (x1 + 5, ends - 3), "Spacer": (x2, (zs + low) / 2)}
    placed = []
    for r in rows:
        names = [n for n in aim if r["what"].startswith(n)]
        if names:
            placed.append((aim[max(names, key=len)], r["no"]))
    placed.sort(key=lambda p: p[0][1])
    y, edge = 24.0, 118 + k * right + 16
    for (x, z), no in placed:
        y = max(y + 9, min(sheet.at(x, z)[1], 240))
        sheet.point(x, z, edge, y, str(no), True)
    sheet.table(230, 16, [8, 54, 9, 38, 57, 14], [["No", "Part", "Pcs", "Material", "Size", "kg"], *([str(r["no"]), r["what"], str(r["amount"]), r["material"][:26], r["size"], f"{r['kg']:.2f}"] for r in rows)], 2.3)
    sheet.notes(230, 26 + 4.03 * (len(rows) + 1), [
        "Grey: the cooler as it is bought. Its sizes here are placeholders:", f"flange to first stage {c['depth1']:g}, to second stage {c['depth2']:g}. Take those of your", "cooler, write them into the design (drawing: depth1: ...), and draw again.",
        "", f"Dashed: straps of copper foil, {STRAP:g} mm, so that the cooler's vibration", "stays away and nothing is pulled when it shrinks.", f"The posts are drawn turned into the section; there are {g['upper']['count']} and {g['lower']['count']} of them.",
        f"Insulation: {g['layers']} layers round the shield, about {g['layers'] * 0.5:.0f} mm thick.", f"Weight of the parts above: {sum(r['kg'] for r in rows):.0f} kg, without the cooler.", "", *(["DOES NOT FIT, see the list in the Lab:"] + [p[:86] for p in g["problems"]] if g["problems"] else [])], 2.8)
    return sheet


def _disc(g: dict[str, Any], key: str, number: str, notes: list[str]) -> Sheet:
    p = next(x for x in g["flat"] if x["key"] == key)
    k, scale = _scale(p["d"], 185)
    sheet = Sheet(p["title"], number, g, materials.MATERIALS[p["material"]]["title"].split(",")[0].split(" / ")[0], scale)
    sheet.view(118, 122, k)
    r = p["d"] / 2
    sheet.circle(0, 0, p["d"])
    circles: dict[str, tuple[float, int, float, str]] = {}
    for h in p["holes"]:
        sheet.circle(h["x"], h["y"], h["d"])
        if h["kind"] != "cut":
            sheet.circle(h["x"], h["y"], float(h["kind"][1:]), "t")
        far = 2 * math.hypot(h["x"], h["y"])
        was = circles.get(h["name"])
        circles[h["name"]] = (h["d"], (was[1] if was else 0) + 1, far, h["kind"])
    for dia in sorted({round(row[2], 3) for name, row in circles.items() if row[2] > 1 and not name.startswith("grid")}):
        sheet.circle(0, 0, dia, "c")
    if p.get("groove"):
        for edge in (-1, 1):
            sheet.circle(0, 0, p["groove"] + edge * g["groove_wide"], "d")
    sheet.line([(-r - 6 / k, 0), (r + 6 / k, 0)], "c")
    sheet.line([(0, -r - 6 / k), (0, r + 6 / k)], "c")
    sheet.across(-r, r, r * 0 + r, 8, f"Ø {p['d']:g}")
    sheet.view(118, 122 + k * r + 24, k)                 # from the side
    wide = [h for h in p["holes"] if not h["x"] and not h["y"]]
    if wide:
        sheet.both(wide[0]["d"] / 2, 0, r, p["t"])
        sheet.line([(-wide[0]["d"] / 2, 0), (wide[0]["d"] / 2, 0)])
        sheet.line([(-wide[0]["d"] / 2, p["t"]), (wide[0]["d"] / 2, p["t"])])
    else:
        sheet.box(-r, 0, r, p["t"])
    if p.get("groove"):
        half = g["groove_wide"] / 2
        for side in (-1, 1):
            at = side * p["groove"] / 2
            a, b = sheet.at(at - half, 0)
            sheet.out.append(f'<rect x="{a:.2f}" y="{b - 0.2:.2f}" width="{k * 2 * half:.2f}" height="{k * g["groove_deep"] + 0.2:.2f}" style="fill:#fff;stroke-width:.3"/>')
    sheet.down(0, p["t"], r, 8)
    letters = "ABCDEFGHIJKLMNOPQ"
    rows = [["", "Hole", "Pcs", "Ø", "On circle Ø", "First at"]]
    for n, (name, (dia, count, far, kind)) in enumerate(circles.items()):
        first = next(h for h in p["holes"] if h["name"] == name)
        grid = name.startswith("grid")
        angle = math.degrees(math.atan2(first["y"], first["x"])) % 360
        size = f"{dia:g}" if kind == "cut" else f"{kind}, drill {dia:g}"
        rows.append([letters[n % 17], name, str(count), size, "grid" if grid else f"{far:g}" if far > 0.01 else "middle", "" if grid or far < 0.01 else f"{angle:g}°"])
    marks: dict[str, int] = {name: n for n, name in enumerate(circles)}
    sheet.view(118, 122, k)
    for h in p["holes"]:                                 # one letter for each kind of hole
        n = marks.pop(h["name"], None)
        if n is not None:
            sheet.text(h["x"] + (h["d"] / 2 + 1.2 / k if h["x"] or h["y"] else 0), h["y"] - (1.2 / k if h["x"] or h["y"] else 0), letters[n % 17], 3.6, "start" if h["x"] or h["y"] else "middle")
    if len(rows) > 1:
        sheet.table(230, 16, [7, 68, 10, 32, 24, 19], rows, 2.6)
    y = 26 + 4.6 * len(rows)
    sheet.notes(230, y, [f"Thickness {p['t']:g}. Angles from the right-hand side, clockwise, seen from above.", "Holes on a circle are spaced evenly.", f"DXF 1:1: {p['key']}.dxf. Threads have their drill hole there.", "", *notes, "", *_wrapped(NOTE, 74)], 2.8)
    return sheet


def _wrapped(text: str, wide: int) -> list[str]:
    out = [""]
    for word in text.split():
        if len(out[-1]) + len(word) + 1 > wide:
            out.append("")
        out[-1] = f"{out[-1]} {word}".strip()
    return out


def _shell(g: dict[str, Any], number: str, which: int) -> Sheet:
    """The vessel (0) or the shield (1): the tube with what is welded or riveted to it, and the sheet it is rolled from."""
    shell, blank = (g["v"], g["s"])[which], g["blanks"][which]
    dia, wall, r = shell["diameter"], shell["wall"], shell["diameter"] / 2
    k, scale = _scale(max(shell["length"], blank["h"], blank["w"] * 0.75), 175)
    sheet = Sheet("Vacuum vessel" if which == 0 else "Shield", number, g, materials.MATERIALS[shell["material"]]["title"].split(",")[0].split(" / ")[0], scale)
    sheet.view(80, 40, k)
    if which == 0:
        end, low = g["z_end"], g["bottom"]
        sheet.both(r, 0, g["flange"] / 2, g["ring"])
        sheet.both(r - wall, 5, r, end - low)
        sheet.box(-r, end - low, r, end)
        sheet.line([(-r, 0), (r, 0)])
        sheet.across(-g["flange"] / 2, g["flange"] / 2, 0, -9, f"Ø {g['flange']:g}")
        sheet.down(0, end, -g["flange"] / 2, -8)
        words = [f"Bottom: Ø {dia:g} x {low:g}, welded inside (bottom.dxf). Flange ring: sheet 3.", f"O-ring: cord {CORD:g}, {math.pi * g['groove']:.0f} long or the next smaller one, FKM.", f"Groove Ø {g['groove']:g} (middle), {g['groove_wide']:g} wide, {g['groove_deep']:g} deep, Ra 1.6, no scratch across it.",
                 "The tube ends 5 mm below the face of the flange. Weld inside, one", "continuous seam on the vacuum side; outside only short stitches.", "Face the flange and cut the groove after welding.", "", "Test: helium leak detector, below 1e-9 mbar·l/s."]
    else:
        end = shell["length"] - g["shield_top"]
        sheet.both(r - wall, 0, r, end)
        sheet.both(r - wall - 10, 0, r - wall, 10)
        sheet.box(-r + wall, end - wall, r - wall, end)
        sheet.line([(-r, 0), (r, 0)])
        sheet.down(0, end, -r, -8)
        ring = next(p for p in g["flat"] if p["key"] == "shield-ring")
        words = [f"Ring: Ø {ring['d']:g} / {ring['d'] - 20:g} x {ring['t']:g}, 12 x M4 on Ø {ring['d'] - 10:g}, first at 15° (shield-ring.dxf).", f"Bottom: Ø {ring['d']:g} x {wall:g} (shield-bottom.dxf).",
                 "Rivet or weld the ring flush with the upper edge, and the bottom inside.", "Rivets of aluminium, every 40 mm; the joint must carry heat.", "Polish the outside, or stick aluminium tape on it.", "", f"Goes under the top plate with 12 screws M4. {g['layers']} layers of insulation", "outside, their edges on the top plate."]
    sheet.line([(0, -10 / k), (0, end + 10 / k)], "c")
    sheet.across(-r, r, end, 9, f"Ø {dia:g}")
    sheet.point(r - wall / 2, end * 0.45, 80 + k * r + 12, 40 + k * end * 0.45, f"wall {wall:g}")
    left = 80 + k * max(r, g["flange"] / 2 if which == 0 else r) + 40
    room = 400 - left
    flat = min(k, next((x for x in SCALES if x * blank["w"] <= room and x * blank["h"] <= 95), SCALES[-1]))
    sheet.view(left, 42, flat)
    sheet.box(0, 0, blank["w"], blank["h"], "b")
    sheet.across(0, blank["w"], 0, -7, f"{blank['w']:.1f}")
    sheet.down(0, blank["h"], blank["w"], 6, f"{blank['h']:g}")
    at = flat * blank["h"] / 2
    sheet.out.append(sheet._text(left + flat * blank["w"] / 2, 42 + at, f"unrolled, 1:{1 / flat:g}, sheet {blank['t']:g} mm", 3.2))
    sheet.notes(max(left, 200), 160, [f"DXF 1:1: {blank['key']}.dxf, without allowance for the seam.", "", *words, "", *_wrapped(NOTE, 74)], 2.8)
    return sheet


def _posts(g: dict[str, Any], number: str) -> Sheet:
    sheet = Sheet("Neck, posts, cups and spacers", number, g, "see the list", "1:1, neck 1:5")
    deep, base = CUP["deep"], CUP["base"]
    for n, (row, tube, cup, name) in enumerate(((g["upper"], g["tubes"][0], g["cups"][0], "Post, lid to shield"), (g["lower"], g["tubes"][1], g["cups"][1], "Post, shield to plate"))):
        long = row["length"] + 2 * (deep + base)
        k, text = _scale(long, 170)
        sheet.view(55 + 70 * n, 32, k)
        for z0, z1, hole in ((0, base, 0), (long - base, long, 0)):
            sheet.both(TAP["M6"] / 2, z0, cup / 2, z1)
        for z0, z1 in ((base, base + deep), (long - base - deep, long - base)):
            sheet.both(tube[0] / 2 + 0.1, z0, cup / 2, z1)
        sheet.both(tube[1] / 2, base, tube[0] / 2, long - base, "b")
        sheet.line([(0, -4 / k), (0, long + 4 / k)], "c")
        sheet.down(0, long, cup / 2, 16)
        sheet.down(base + deep, long - base - deep, cup / 2, 8, f"{row['length']:g} free")
        sheet.down(0, base, -cup / 2, -7)
        sheet.down(0, base + deep, -cup / 2, -15)
        sheet.across(-cup / 2, cup / 2, long, 7, f"Ø {cup:g}")
        sheet.across(-tube[0] / 2, tube[0] / 2, long, 13, f"Ø {tube[0]:g} / {tube[1]:g}")
        sheet.notes(36 + 70 * n, 32 + k * long + 24, [name, f"{row['count']} pieces, {text}", f"tube {row['length'] + 2 * deep:g} long"], 3.0)
    c, neck = g["c"], max(20.0, g["neck"])
    k = min(0.2, _scale(neck + 15, 60)[0])
    sheet.view(285, 40, k)
    hole = c["hole"] / 2
    sheet.both(hole, 0, hole + 25, 15)
    sheet.both(hole, 15, hole + 5, neck + g["lid"])
    sheet.line([(-hole, 0), (hole, 0)])
    sheet.line([(0, -8 / k), (0, (neck + g["lid"]) + 8 / k)], "c")
    sheet.down(0, neck + g["lid"], hole + 25, 8, f"{neck + g['lid']:g}")
    sheet.across(-hole, hole, neck + g["lid"], 7, f"Ø {c['hole']:g}")
    sheet.across(-hole - 25, hole + 25, 0, -7, f"Ø {c['hole'] + 50:g}")
    sheet.notes(230, 52 + k * (neck + g["lid"]) + 14, [
        f"Neck: tube wall 5, flange 15 with {c['bolts']:g} x M8 on Ø {c['circle']:g}, sealing face as the cooler's", "maker says. Goes through the lid and is welded flush with its lower face.", "",
        "Posts: glass epoxy tube G-10. Roughen the ends, glue them into the cups with a", "cryogenic epoxy, then a pin of 2 mm across. Turn both cups on one axis while it cures.", "Cups: aluminium, M6 in the base; for the glue the bore is 0.2 wider than the tube.",
        f"Spacers: {g['lower']['count']} rods Ø {g['cups'][1]:g} x {max(0, g['spacer']):g} from the shield's material, M6 x 12 at both ends,", "between the shield's top plate and the posts of the plate. All of one length", "within 0.1: they carry the plate level.", "",
        "The free length counts for the heat; do not wrap tape round it.", "", *_wrapped(NOTE, 84)], 2.8)
    return sheet


def sheets(doc: dict[str, Any]) -> dict[str, Any]:
    """{sheets: [{key, title, svg}], flat: [name of each DXF], problems}."""
    g = geometry(doc)
    pages = [("1-section", _assembly(g)), ("2-vessel", _shell(g, "2", 0)),
             ("3-flange", _disc(g, "flange", "3", ["Weld it to the vessel first, then face it and cut the groove", f"Ø {g['groove']:g} (middle), {g['groove_wide']:g} wide and {g['groove_deep']:g} deep (thin lines), Ra 1.6."])),
             ("4-lid", _disc(g, "lid", "4", [f"1.4 times the {build.lid(g['v']):.1f} mm that a lid without holes needs.", "Weld the ports and the neck, then face the lower side: the O-ring", "seals on it, Ra 1.6.", "The threads for the posts must not go through. Screws with a hole", "through them let the air out from below."])),
             ("5-shield", _shell(g, "5", 1)), ("6-shield-top", _disc(g, "shield-top", "6", ["The first stage of the cooler and its straps sit on the upper side:", "flat within 0.02 there, scraped clean before the straps go on."])),
             ("7-plate", _disc(g, "plate", "7", ["Use screws with a hole through them, or air stays under each of them.", "Flat within 0.02 on both sides, Ra 0.8. Gold on nickel-free copper,", "0.5 µm, if samples come and go; else polish and grease thinly."])),
             ("8-posts", _posts(g, "8"))]
    return {"sheets": [{"key": key, "title": s.title, "svg": s.svg()} for key, s in pages], "flat": [f"{p['key']}.dxf" for p in [*g["flat"], *g["blanks"]]], "problems": g["problems"], "parts": cut_list(g),
            "assumed": [{"key": k, "text": text, "value": g["c"][k]} for k, (_, text) in ASSUMED.items()]}


# -- DXF ----------------------------------------------------------------------------------------------------------------------------------------
def _dxf(layers: list[str], shapes: list[tuple[Any, ...]]) -> str:
    """The oldest form of DXF (R12), which every program reads. Shapes: ("circle", layer, x, y, d) and ("line", layer, x0, y0, x1, y1), y upwards."""
    row: list[Any] = [0, "SECTION", 2, "HEADER", 9, "$ACADVER", 1, "AC1009", 9, "$INSUNITS", 70, 4, 0, "ENDSEC", 0, "SECTION", 2, "TABLES", 0, "TABLE", 2, "LAYER", 70, len(layers)]
    for n, name in enumerate(layers):
        row += [0, "LAYER", 2, name, 70, 0, 62, (7, 1, 3, 5, 6, 4)[n % 6], 6, "CONTINUOUS"]
    row += [0, "ENDTAB", 0, "ENDSEC", 0, "SECTION", 2, "ENTITIES"]
    for kind, layer, *v in shapes:
        if kind == "circle":
            row += [0, "CIRCLE", 8, layer, 10, f"{v[0]:.4f}", 20, f"{v[1]:.4f}", 30, "0.0", 40, f"{v[2] / 2:.4f}"]
        else:
            row += [0, "LINE", 8, layer, 10, f"{v[0]:.4f}", 20, f"{v[1]:.4f}", 30, "0.0", 11, f"{v[2]:.4f}", 21, f"{v[3]:.4f}", 31, "0.0"]
    row += [0, "ENDSEC", 0, "EOF"]
    return "\r\n".join(str(x) for x in row) + "\r\n"


def flats(doc: dict[str, Any]) -> dict[str, str]:
    """{file name: DXF} of the flat parts and the two sheets to roll, 1:1 in mm. Layers: CUT, TAP_M6 and so on for the drill hole of a thread, and GROOVE."""
    g, out = geometry(doc), {}
    for p in g["flat"]:
        shapes: list[tuple[Any, ...]] = [("circle", "CUT", 0.0, 0.0, p["d"])]
        shapes += [("circle", "CUT" if h["kind"] == "cut" else f"TAP_{h['kind']}", h["x"], -h["y"], h["d"]) for h in p["holes"]]
        if p.get("groove"):
            shapes += [("circle", "GROOVE", 0.0, 0.0, p["groove"] + e * g["groove_wide"]) for e in (-1, 1)]
        out[f"{p['key']}.dxf"] = _dxf(sorted({s[1] for s in shapes}), shapes)
    for b in g["blanks"]:
        w, h = b["w"], b["h"]
        out[f"{b['key']}.dxf"] = _dxf(["CUT"], [("line", "CUT", 0, 0, w, 0), ("line", "CUT", w, 0, w, h), ("line", "CUT", w, h, 0, h), ("line", "CUT", 0, h, 0, 0)])
    return out


def files(doc: dict[str, Any]) -> dict[str, str]:
    """{file name: text} of all sheets and DXF files."""
    return {**{f"{s['key']}.svg": s["svg"] for s in sheets(doc)["sheets"]}, **flats(doc)}


def pack(doc: dict[str, Any]) -> bytes:
    """All of them in one ZIP file."""
    store = io.BytesIO()
    with zipfile.ZipFile(store, "w", zipfile.ZIP_DEFLATED) as box:
        for name, text in files(doc).items():
            box.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), text.encode("utf-8"), zipfile.ZIP_DEFLATED)
    return store.getvalue()
