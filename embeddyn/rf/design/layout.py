"""The copper of a microstrip design: from the schematic's lines to shapes, and to KiCad, DXF, Gerber and an openEMS model.

The lines are laid end to end from port 1. A line's branches alternate sides; a loop (a divider's second arm, say) cannot be closed by
straight lines, so its last line is reported instead of drawn. Lumped parts get a pair of 0402 pads."""
from __future__ import annotations

import math
from typing import Any

from .circuit import GROUND, Circuit, DesignError
from .units import engineering

LINES = {"MLIN", "MLOC", "MLSC", "MCLIN"}
PAD_W, PAD_H, PAD_GAP = 0.5e-3, 0.6e-3, 0.4e-3
VIA = 0.3e-3


class _Pen:
    def __init__(self) -> None:
        self.shapes: list[dict[str, Any]] = []
        self.vias: list[dict[str, float]] = []

    def box(self, at: tuple[float, float], turn: float, length: float, width: float, name: str, net: str, side: float = 0.0) -> tuple[float, float]:
        """A rectangle that starts at ``at`` and runs along ``turn``; returns the middle of its far edge."""
        c, s = math.cos(turn), math.sin(turn)
        move = lambda u, v: (at[0] + u * c - (v + side) * s, at[1] + u * s + (v + side) * c)      # noqa: E731
        self.shapes.append({"part": name, "net": net, "points": [move(0, -width / 2), move(length, -width / 2), move(length, width / 2), move(0, width / 2)]})
        return move(length, 0)

    def via(self, at: tuple[float, float], d: float) -> None:
        self.vias.append({"x": at[0], "y": at[1], "d": d})


def build(c: Circuit) -> dict[str, Any]:
    if not any(p["type"] in LINES for p in c.parts):
        raise DesignError("the layout is made from microstrip parts; turn the ideal lines into microstrip first")
    if not c.ports:
        raise DesignError("the layout starts at port 1, and there is none")
    pen, notes, sub = _Pen(), [], c.substrate
    start = c.nodes[c.ports[0][0]]
    place: dict[str, tuple[tuple[float, float], float]] = {start: ((0.0, 0.0), 0.0)}
    ways: dict[str, int] = {}
    open_, done = [start], set()
    single = {"R", "L", "C", "XFMR", "ATT", "AMP"}
    width_at: dict[str, float] = {}
    for p in c.parts:
        if p["type"] in LINES:
            for n in p["nodes"]:
                width_at[n] = max(width_at.get(n, 0.0), p["w"])

    def direction(node: str, branch: bool) -> float:
        """Straight on for the main line, then the two sides in turn."""
        base, count = place[node][1], ways.get(node, 0)
        ways[node] = count + 1
        if not branch and count == 0:
            return base
        ways[node] = max(ways[node], 1)
        k = ways.setdefault(node + "/side", 0)
        ways[node + "/side"] = k + 1
        return base + (math.pi / 2 if k % 2 == 0 else -math.pi / 2)

    def reach(node: str, at: tuple[float, float], turn: float, name: str) -> None:
        if node not in place:
            place[node] = (at, turn)
            open_.append(node)
        elif math.dist(place[node][0], at) > 1e-6:
            notes.append(f"{name} closes a loop: its end misses node {node} by {math.dist(place[node][0], at) * 1e3:.2f} mm. Bend the lines in the board editor.")

    while open_:
        node = open_.pop(0)
        here = [p for p in c.parts if node in p["nodes"] and p["id"] not in done]
        here.sort(key=lambda p: (p["type"] in ("MLOC", "MLSC", "VIA", "VDC") or any(n in GROUND for n in p["nodes"]), p["type"] not in LINES))
        for p in here:
            done.add(p["id"])
            at = place[node][0]
            others = [n for n in p["nodes"] if n != node]
            if p["type"] == "MLIN":
                turn = direction(node, False)
                far = pen.box(at, turn, p["l"], p["w"], p["id"], node)
                if others and others[0] not in GROUND:
                    reach(others[0], far, turn, p["id"])
            elif p["type"] in ("MLOC", "MLSC"):
                turn = direction(node, True)
                edge = width_at.get(node, 0) / 2 if any(q["type"] in ("MLIN", "MCLIN") for q in c.parts if node in q["nodes"]) else 0      # the model counts from the middle of the line
                far = pen.box(at, turn, p["l"], p["w"], p["id"], node)
                if p["type"] == "MLSC":
                    pen.via(far, p["via"])
                if edge > p["l"]:
                    notes.append(f"{p['id']} is shorter than half the width of the line it hangs on")
            elif p["type"] == "MCLIN":
                a1, a2, b1, b2 = p["nodes"]
                turn = place[node][1]
                ways[node] = ways.get(node, 0) + 1
                gap = p["w"] + p["s"]
                k = p["nodes"].index(node)
                back = k >= 2                                                                 # entered at its far end
                side = gap if k in (0, 2) else -gap
                mine = pen.box(at, turn, p["l"], p["w"], p["id"], node)
                other_far = pen.box(at, turn, p["l"], p["w"], p["id"], node, side=side)
                off = (at[0] - side * math.sin(turn), at[1] + side * math.cos(turn))
                near_twin, far_same, far_twin = ((b1 if k == 3 else b2), (a1 if k == 2 else a2), (a2 if k == 2 else a1)) if back else ((a2 if k == 0 else a1), (b1 if k == 0 else b2), (b2 if k == 0 else b1))
                for n, spot in ((near_twin, off), (far_same, mine), (far_twin, other_far)):
                    used = any(n in q["nodes"] for q in c.parts if q["id"] != p["id"]) or c.index.get(n) in [i for i, _ in c.ports]
                    if n not in GROUND and used:
                        reach(n, spot, turn, p["id"])
                    elif n in GROUND:
                        pen.via(spot, VIA)
            elif p["type"] == "VIA":
                pen.via(at, p["d"])
            elif p["type"] in single:
                ground = any(n in GROUND for n in p["nodes"])
                turn = direction(node, ground)
                shift = max(width_at.get(node, 0) / 2, 0) if ground else 0
                begin = (at[0] + shift * math.cos(turn), at[1] + shift * math.sin(turn))
                a = pen.box(begin, turn, PAD_W, PAD_H, p["id"], node)
                b = (a[0] + PAD_GAP * math.cos(turn), a[1] + PAD_GAP * math.sin(turn))
                far = pen.box(b, turn, PAD_W, PAD_H, p["id"], others[0] if others else node)
                if ground:
                    pen.via(far, VIA)
                elif others:
                    reach(others[0], far, turn, p["id"])
            else:
                notes.append(f"{p['id']} ({p['type']}) has no footprint here: place it in the board editor")
                for n in others:
                    if n not in GROUND and n not in place and any(n in q["nodes"] and q["type"] in LINES for q in c.parts):
                        reach(n, (at[0] + 3e-3 * math.cos(place[node][1]), at[1] + 3e-3 * math.sin(place[node][1])), place[node][1], p["id"])
    left = [p["id"] for p in c.parts if p["id"] not in done]
    if left:
        notes.append("Not reached from port 1: " + ", ".join(left[:12]))
    ports = [{"n": i + 1, "x": place[c.nodes[n]][0][0], "y": place[c.nodes[n]][0][1], "turn": place[c.nodes[n]][1], "w": width_at.get(c.nodes[n], 0), "z": z}
             for i, (n, z) in enumerate(c.ports) if c.nodes[n] in place]
    notes += _overlaps(pen.shapes)
    xs = [x for s in pen.shapes for x, _ in s["points"]]
    ys = [y for s in pen.shapes for _, y in s["points"]]
    return {"shapes": pen.shapes, "vias": pen.vias, "ports": ports, "notes": notes, "box": [min(xs), min(ys), max(xs), max(ys)],
            "substrate": {"er": sub.er, "h": sub.h, "t": sub.t, "tand": sub.tand, "sigma": sub.sigma}}


def _overlaps(shapes: list[dict[str, Any]]) -> list[str]:
    """Copper that crosses copper of a part it is not joined to."""
    boxes = [(s["part"], min(x for x, _ in s["points"]), min(y for _, y in s["points"]), max(x for x, _ in s["points"]), max(y for _, y in s["points"])) for s in shapes]
    found = set()
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            w, h = min(a[3], b[3]) - max(a[1], b[1]), min(a[4], b[4]) - max(a[2], b[2])
            if a[0] != b[0] and w > 1e-6 and h > 1e-6:
                small = min((a[3] - a[1]) * (a[4] - a[2]), (b[3] - b[1]) * (b[4] - b[2]))
                if w * h > 0.45 * small:                                                            # a junction covers less than that
                    found.add(f"{a[0]} and {b[0]} overlap")
    return sorted(found)[:8]


# -- files ---------------------------------------------------------------------------------------------------------------------------
def _safe(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name) or "rf_design"


def kicad_footprint(shape: dict[str, Any], name: str) -> str:
    mm = lambda v: f"{v * 1e3:.5f}".rstrip("0").rstrip(".") if abs(v) > 5e-9 else "0"                      # noqa: E731
    out = [f'(footprint "{_safe(name)}"', '  (version 20221018)', '  (generator embeddyn)', '  (layer "F.Cu")', '  (attr board_only exclude_from_pos_files exclude_from_bom)',
           '  (fp_text reference "REF**" (at 0 -3) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))',
           f'  (fp_text value "{_safe(name)}" (at 0 3) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))']
    for s in shape["shapes"]:
        points = " ".join(f"(xy {mm(x)} {mm(-y)})" for x, y in s["points"])                                 # KiCad's y points down
        out.append(f'  (fp_poly (pts {points}) (stroke (width 0) (type solid)) (fill solid) (layer "F.Cu"))')
        out.append(f'  (fp_poly (pts {points}) (stroke (width 0) (type solid)) (fill solid) (layer "F.Mask"))')
    for p in shape["ports"]:
        side = max(p["w"], 0.2e-3)
        out.append(f'  (pad "{p["n"]}" smd rect (at {mm(p["x"])} {mm(-p["y"])}) (size {mm(min(side, 0.5e-3))} {mm(side)}) (layers "F.Cu" "F.Mask"))')
    for v in shape["vias"]:
        out.append(f'  (pad "GND" thru_hole circle (at {mm(v["x"])} {mm(-v["y"])}) (size {mm(v["d"] + 0.3e-3)} {mm(v["d"] + 0.3e-3)}) (drill {mm(v["d"])}) (layers "*.Cu" "*.Mask"))')
    return "\n".join([*out, ")"]) + "\n"


def dxf(shape: dict[str, Any]) -> str:
    out = ["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", "4", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    for s in shape["shapes"]:
        out += ["0", "POLYLINE", "8", "COPPER", "66", "1", "70", "1", "10", "0", "20", "0", "30", "0"]
        for x, y in s["points"]:
            out += ["0", "VERTEX", "8", "COPPER", "10", f"{x * 1e3:.6f}", "20", f"{y * 1e3:.6f}", "30", "0"]
        out += ["0", "SEQEND", "8", "COPPER"]
    for v in shape["vias"]:
        out += ["0", "CIRCLE", "8", "VIAS", "10", f"{v['x'] * 1e3:.6f}", "20", f"{v['y'] * 1e3:.6f}", "30", "0", "40", f"{v['d'] * 500:.6f}"]
    return "\n".join([*out, "0", "ENDSEC", "0", "EOF"]) + "\n"


def gerber(shape: dict[str, Any]) -> str:
    at = lambda x, y: f"X{round(x * 1e9):d}Y{round(y * 1e9):d}"                                              # noqa: E731
    out = ["G04 embeddyn RF design*", "%FSLAX46Y46*%", "%MOMM*%", "%TF.FileFunction,Copper,L1,Top*%", "%LPD*%"]
    for d in sorted({v["d"] for v in shape["vias"]}):
        out.append(f"%ADD{10 + sorted({v['d'] for v in shape['vias']}).index(d)}C,{(d + 0.3e-3) * 1e3:.4f}*%")
    out.append("G01*")
    for s in shape["shapes"]:
        p = s["points"]
        out += ["G36*", at(*p[0]) + "D02*", *(at(*q) + "D01*" for q in [*p[1:], p[0]]), "G37*"]
    sizes = sorted({v["d"] for v in shape["vias"]})
    for v in shape["vias"]:
        out += [f"D{10 + sizes.index(v['d'])}*", at(v["x"], v["y"]) + "D03*"]
    return "\n".join([*out, "M02*"]) + "\n"


def drill(shape: dict[str, Any]) -> str:
    sizes = sorted({v["d"] for v in shape["vias"]})
    out = ["M48", "METRIC,TZ", *(f"T{i + 1}C{d * 1e3:.3f}" for i, d in enumerate(sizes)), "%", "G90", "G05"]
    for i, d in enumerate(sizes):
        out += [f"T{i + 1}", *(f"X{v['x'] * 1e3:.4f}Y{v['y'] * 1e3:.4f}" for v in shape["vias"] if v["d"] == d)]
    return "\n".join([*out, "M30"]) + "\n"


def openems(c: Circuit, shape: dict[str, Any], name: str) -> str:
    """A Python script for openEMS that solves Maxwell's equations for the copper and writes a Touchstone file."""
    f = c.sweep()
    sub, box = shape["substrate"], shape["box"]
    if any(p["type"] in ("R", "L", "C", "AMP", "ATT", "XFMR", "SNP", "NPN", "FET", "D") for p in c.parts):
        raise DesignError("the field simulation takes copper only: take the lumped parts and transistors out, or simulate each line structure by itself")
    if len(shape["ports"]) != len(c.ports):
        raise DesignError("a port was not reached by the layout")
    data = {"name": _safe(name), "substrate": sub, "box": box, "shapes": [[[round(x * 1e3, 6), round(y * 1e3, 6)] for x, y in s["points"]] for s in shape["shapes"]],
            "vias": [[v["x"] * 1e3, v["y"] * 1e3, v["d"] * 1e3] for v in shape["vias"]], "ports": [[p["x"] * 1e3, p["y"] * 1e3, p["turn"], max(p["w"] * 1e3, 0.1), p["z"], p["n"]] for p in shape["ports"]],
            "f": [float(f[0]), float(f[-1])]}
    return f'''"""Field simulation of the RF design {data["name"]}, written by embeddyn. Needs the Python interface of openEMS.

Lumped ports between copper and ground; one run for each port. Refine CELLS until the result stops moving.
"""
import math, os, tempfile
import numpy as np
from CSXCAD import ContinuousStructure
from openEMS import openEMS
from openEMS.physical_constants import C0, EPS0

D = {data!r}
CELLS = 20                                                       # cells per wavelength at the highest frequency
F0, F1 = D["f"]
S = D["substrate"]
H = S["h"] * 1e3
unit = 1e-3
freq = np.linspace(F0, F1, 201)


def run(excited):
    fdtd = openEMS(NrTS=400000, EndCriteria=1e-4)
    fdtd.SetGaussExcite((F0 + F1) / 2, (F1 - F0) / 2 * 1.1)
    fdtd.SetBoundaryCond(["PML_8", "PML_8", "PML_8", "PML_8", "PEC", "PML_8"])
    csx = ContinuousStructure()
    fdtd.SetCSX(csx)
    mesh = csx.GetGrid()
    mesh.SetDeltaUnit(unit)
    lam = C0 / F1 / unit
    air = lam / 4
    x0, y0, x1, y1 = (v * 1e3 for v in D["box"])
    board = csx.AddMaterial("board", epsilon=S["er"], kappa=2 * math.pi * (F0 + F1) / 2 * EPS0 * S["er"] * S["tand"])
    board.AddBox([x0 - air, y0 - air, 0], [x1 + air, y1 + air, H], priority=1)
    copper = csx.AddMetal("copper")
    xs, ys = [x0 - air, x1 + air], [y0 - air, y1 + air]
    small = min([H, *(p[3] for p in D["ports"])]) / 3
    for shape in D["shapes"]:
        copper.AddPolygon(np.array(shape).T.tolist(), "z", H, priority=10)
        for k, lines in ((0, xs), (1, ys)):
            low, high = min(p[k] for p in shape), max(p[k] for p in shape)
            step = min(small, (high - low) / 4)
            lines += [low - step * 2 / 3, low + step / 3, high - step / 3, high + step * 2 / 3]      # a third outside, two inside
    for x, y, d in D["vias"]:
        copper.AddCylinder([x, y, 0], [x, y, H], d / 2, priority=10)
        xs += [x - d / 2, x, x + d / 2]
        ys += [y - d / 2, y, y + d / 2]
    merged = lambda v, gap: [q for i, q in enumerate(sorted(v)) if i == 0 or q - sorted(v)[i - 1] > gap]
    mesh.AddLine("x", merged(xs, small / 8))
    mesh.AddLine("y", merged(ys, small / 8))
    mesh.AddLine("z", list(np.linspace(0, H, 5)) + [H + air])
    ports = []
    for x, y, turn, w, z, n in D["ports"]:
        c, s = abs(math.cos(turn)) > 0.5, abs(math.sin(turn)) > 0.5
        half = (0 if c else w / 2, 0 if s else w / 2)
        ports.append(fdtd.AddLumpedPort(n, z, [x - half[0], y - half[1], 0], [x + half[0], y + half[1], H], "z", 1.0 if n == excited else 0, priority=20))
    mesh.SmoothMeshLines("all", lam / math.sqrt(S["er"]) / CELLS, 1.4)
    path = tempfile.mkdtemp(prefix=D["name"] + "_")
    fdtd.Run(path, cleanup=True)
    for p in ports:
        p.CalcPort(path, freq)
    drive = next(p for p in ports if p.number == excited)
    root = lambda p: math.sqrt(p.Z_ref if np.isscalar(p.Z_ref) else 50.0)
    return [p.uf_ref / drive.uf_inc * root(drive) / root(p) for p in ports]


if __name__ == "__main__":
    n = len(D["ports"])
    columns = [run(p[5]) for p in D["ports"]]
    out = f"{{D['name']}}.s{{n}}p"
    with open(out, "w") as file:
        file.write(f"! openEMS, {{D['name']}}\\n# Hz S RI R {{D['ports'][0][4]}}\\n")
        for k, f in enumerate(freq):
            order = [(i, j) for j in range(n) for i in range(n)] if n == 2 else [(i, j) for i in range(n) for j in range(n)]
            file.write(f"{{f:.8g}} " + " ".join(f"{{columns[j][i][k].real:.8g}} {{columns[j][i][k].imag:.8g}}" for i, j in order) + "\\n")
    print("written", os.path.abspath(out))
'''


def spice(c: Circuit, name: str) -> str:
    """A SPICE netlist of the parts SPICE knows; lines become lossless T elements at their impedance and delay in the middle of the sweep."""
    from . import lines
    f0 = float(c.sweep()[len(c.sweep()) // 2])
    out, models, skipped = [f"* {_safe(name)}: written by embeddyn's RF design"], [], []
    node = lambda n: "0" if n in GROUND else _safe(n)                                                    # noqa: E731
    for p in c.parts:
        n, tag = [node(x) for x in p["nodes"]], _safe(p["id"])
        if p["type"] in ("R", "L", "C"):
            out.append(f"{p['type']}{tag} {n[0]} {n[1]} {engineering(max(p[p['type'].lower()], 1e-6 if p['type'] == 'R' else 0), 6)}")
            if p.get("q") and p["type"] != "R":
                skipped.append(f"Q of {tag}")
        elif p["type"] == "VDC":
            out += [f"V{tag} {tag}_s 0 DC {p['v']:g} ", f"R{tag} {tag}_s {n[0]} {p['r']:g}"]
        elif p["type"] in ("TLIN", "TLOC", "TLSC", "MLIN", "MLOC", "MLSC"):
            if p["type"].startswith("T"):
                z, delay = p["z"], p["deg"] / 360 / p["f0"]
            else:
                line = lines.microstrip(p["w"], c.substrate, f0)
                z, delay = float(line.z0[0]), (p["l"] + (lines.open_end(p["w"], c.substrate) if p["type"] == "MLOC" else 0)) * math.sqrt(float(line.eeff[0])) / lines.C0
            end = n[1] if len(n) == 2 else "0" if p["type"].endswith("SC") else f"{tag}_e"
            out.append(f"T{tag} {n[0]} 0 {end} 0 Z0={z:.6g} TD={delay:.6g}")
            if end == f"{tag}_e":
                out.append(f"R{tag}e {end} 0 1G")
        elif p["type"] == "D":
            out.append(f"D{tag} {n[0]} {n[1]} M{tag}")
            models.append(f".model M{tag} D(IS={p['is']:g} N={p['n']:g} CJO={p['cj']:g} VJ={p['vj']:g} M={p['m']:g} TT={p['tt']:g})")
        elif p["type"] == "NPN":
            out.append(f"Q{tag} {n[0]} {n[1]} {n[2]} M{tag}")
            models.append(f".model M{tag} {'PNP' if p['pnp'] else 'NPN'}(IS={p['is']:g} BF={p['bf']:g} BR={p['br']:g} VAF={p['vaf']:g} CJE={p['cje']:g} CJC={p['cjc']:g} TF={p['tf']:g})")
        else:
            skipped.append(tag)
            out.append(f"* {tag}: {p['type']} has no SPICE element here")
    for i, (n, z) in enumerate(c.ports):
        name_ = node(c.nodes[n])
        out += ([f"VP1 p1_s 0 DC 0 AC 2", f"RP1 p1_s {name_} {z:g}"] if i == 0 else [f"RP{i + 1} {name_} 0 {z:g}"])
    f = c.sweep()
    out += [*models, f".ac lin {len(f)} {f[0]:g} {f[-1]:g}", ".end"]
    if skipped:
        out.insert(1, "* left out: " + ", ".join(skipped))
    if len(c.ports) > 1:
        out.insert(1, f"* with AC 2 V behind port 1, V({node(c.nodes[c.ports[1][0]])}) is S21 for equal port impedances")
    return "\n".join(out) + "\n"
