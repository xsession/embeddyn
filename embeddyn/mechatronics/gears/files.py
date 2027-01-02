"""Files of a drive: STL for printers, STEP for CAD, DXF and SVG from the front. STL parts lie flat on the plate; STEP keeps them where they are in the drive."""
from __future__ import annotations

import io
import math
import re
import zipfile
from typing import Any

import numpy as np
import shapely

from . import drive, solids

WRITES = {"stl": "STL", "step": "STEP", "dxf": "DXF", "svg": "SVG"}


def _title(one: dict[str, Any]) -> str:
    p = one["p"]
    return one["name"] or {"gear": "gear", "internal": "ring", "rack": "rack", "planetary": "planetary", "bevel": "bevel", "timing": "pulley", "belt": "pulley"}[one["kind"]] + (f"-{p['teeth']}t" if "teeth" in p else f"-{p['od']:g}mm" if one["kind"] == "belt" else "")


def solids_of(found: dict[str, Any], only: list[str] | None = None) -> list[dict[str, Any]]:
    """[{"name", "id", "mesh" (in its own frame), "frame", "at"}]: each thing to make once, parts in one piece together, equal planets with their number."""
    made = []
    for group in drive.groups(found["rows"]):
        if only is not None and not {o["id"] for o in group} & set(only):
            continue
        first = group[0]
        frame, at = first["frame"], first["at"]
        if len(group) > 1:
            body, _ = drive.joined(group)
            made.append({"name": "+".join(f"{o['id']}-{_title(o)}" for o in group), "id": first["id"], "mesh": drive.triangles(body), "places": [(frame @ _spin(first["turn"]), at)], "body": body})
            continue
        rows: dict[str, dict[str, Any]] = {}
        for q in drive.bodies(first):
            name = q["name"].split()[0] if first["kind"] == "planetary" else q["name"]
            place = (frame @ _spin(q["turn"] if first["kind"] != "rack" else 0), at + frame @ (np.array(q["at"]) + ([q["turn"], 0, 0] if first["kind"] == "rack" else 0)))
            if name in rows:
                rows[name]["places"].append(place)
            else:
                rows[name] = {"name": f"{first['id']}-{_title(first)}{'-' + name.replace(' ', '-') if name else ''}", "id": first["id"], "mesh": drive.triangles(q["body"]), "places": [place], "body": q["body"]}
        made += rows.values()
    if not made:
        raise ValueError("choose a part first")
    for q in made:
        if not solids.closed(q["mesh"]):
            raise ValueError(f"the body of {q['name']} is not closed: change its openings a little, so that they do not just touch each other")
    return made


def _spin(a: float) -> np.ndarray:
    return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1.0]])


def write(doc: dict[str, Any], ending: str, only: list[str] | None = None, plain: bool = False) -> tuple[bytes, str]:
    """(bytes, file name). ``plain``: a drawing without pitch circles, for a machine that cuts all it sees."""
    if ending not in WRITES:
        raise ValueError(f"files can be {', '.join(WRITES.values())}")
    found = drive.solved(doc)
    called = re.sub(r"[^\w.+-]+", "-", str(doc.get("name") or "gears")).strip("-") or "gears"
    if ending in ("dxf", "svg"):
        made = front(found, only)
        if plain:
            made["pitch"] = []
        return (dxf(made) if ending == "dxf" else svg(made)), f"{called}.{ending}"
    rows = solids_of(found, only)
    if ending == "step":
        return step(rows, called), f"{called}.step"
    from ..slicing import meshes
    files = []
    for q in rows:
        body = np.array(q["mesh"], dtype=float)
        body = body - [0, 0, body[..., 2].min()]
        files.append((re.sub(r"[^\w.+-]+", "-", q["name"]) + (f"-x{len(q['places'])}" if len(q["places"]) > 1 else "") + ".stl", meshes.stl(body.astype(np.float32))))
    if len(files) == 1:
        return files[0][1], files[0][0]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as held:
        for name, data in files:
            held.writestr(name, data)
    return out.getvalue(), f"{called}-stl.zip"


# -- from the front -----------------------------------------------------------------------------------------------------------------------

def front(found: dict[str, Any], only: list[str] | None = None) -> dict[str, Any]:
    """The sections across the axes, where the parts are in the drive: {"parts": [{"id", "name", "rings"}], "pitch": [circles], "left": parts that lie in another plane}."""
    rows, circles, left = [], [], []
    base = None
    for one in found["rows"]:
        if only is not None and one["id"] not in only:
            continue
        base = one if base is None else base
        turn = base["frame"].T @ one["frame"]
        if abs(turn[2, 2]) < 0.999:
            left.append(one["id"])
            continue
        at = base["frame"].T @ (one["at"] - base["at"])
        for q in drive.bodies(one):
            body = q["body"]
            outline = drive.flat(body, one["made"]["mid"]) if one["kind"] != "bevel" else shapely.difference(shapely.Polygon(one["made"]["outline"]), body._open((body.slabs[0][0] + body.slabs[0][1]) / 2))
            if one["kind"] == "belt" and q["name"] == "upper half":
                continue
            place = turn @ (_spin(q["turn"]) if one["kind"] != "rack" else np.eye(3))
            move = at + turn @ (np.array(q["at"]) + ([q["turn"], 0, 0] if one["kind"] == "rack" else 0))
            rings = [np.array(r.coords)[:-1] @ place[:2, :2].T + move[:2] for g in shapely.get_parts(outline) if g.geom_type == "Polygon" for r in (g.exterior, *g.interiors)]
            rows.append({"id": one["id"], "name": q["name"], "rings": rings})
            r = _pitch(one, q["name"])
            if r:
                circles.append((float(move[0]), float(move[1]), r))
    if not rows:
        raise ValueError("choose a part first")
    return {"parts": rows, "pitch": circles, "left": left}


def _pitch(one: dict[str, Any], name: str) -> float:
    if one["kind"] == "planetary":
        return one["set"][name.split()[0]].r
    if one["kind"] == "rack":
        return 0.0
    if one["kind"] == "bevel":
        return one["made"]["cone"]["r"]
    s = one["made"]["size"]
    return s["pd"] / 2 if isinstance(s, dict) else s.r


def svg(made: dict[str, Any]) -> bytes:
    """Millimetres, outlines black, pitch circles blue."""
    points = np.concatenate([r for p in made["parts"] for r in p["rings"]])
    low, high = points.min(0) - 2, points.max(0) + 2
    w, h = high - low
    path = lambda r: "M" + "L".join(f"{x - low[0]:.4f} {high[1] - y:.4f}" for x, y in r) + "Z"                                   # noqa: E731
    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.3f}mm" height="{h:.3f}mm" viewBox="0 0 {w:.4f} {h:.4f}" fill="none" stroke-width="0.1">']
    lines += [f'<path id="part-{p["id"]}{("-" + p["name"].replace(" ", "-")) if p["name"] else ""}" stroke="#000" d="{"".join(path(r) for r in p["rings"])}"/>' for p in made["parts"]]
    lines += [f'<circle cx="{x - low[0]:.4f}" cy="{high[1] - y:.4f}" r="{r:.4f}" stroke="#06c" stroke-dasharray="1 0.6"/>' for x, y, r in made["pitch"]]
    return "\n".join([*lines, "</svg>"]).encode()


def dxf(made: dict[str, Any]) -> bytes:
    """R12, which every program reads: closed polylines on the layer CUT, pitch circles on PITCH."""
    rows: list[Any] = [0, "SECTION", 2, "HEADER", 9, "$ACADVER", 1, "AC1009", 9, "$INSUNITS", 70, 4, 0, "ENDSEC", 0, "SECTION", 2, "TABLES", 0, "TABLE", 2, "LAYER", 70, 2]
    for name, colour in (("CUT", 7), ("PITCH", 5)):
        rows += [0, "LAYER", 2, name, 70, 0, 62, colour, 6, "CONTINUOUS"]
    rows += [0, "ENDTAB", 0, "ENDSEC", 0, "SECTION", 2, "ENTITIES"]
    for p in made["parts"]:
        for ring in p["rings"]:
            rows += [0, "POLYLINE", 8, "CUT", 66, 1, 10, "0.0", 20, "0.0", 30, "0.0", 70, 1]
            for x, y in ring:
                rows += [0, "VERTEX", 8, "CUT", 10, f"{x:.5f}", 20, f"{y:.5f}", 30, "0.0"]
            rows += [0, "SEQEND", 8, "CUT"]
    for x, y, r in made["pitch"]:
        rows += [0, "CIRCLE", 8, "PITCH", 10, f"{x:.5f}", 20, f"{y:.5f}", 30, "0.0", 40, f"{r:.5f}"]
    return ("\n".join(str(v) for v in [*rows, 0, "ENDSEC", 0, "EOF"]) + "\n").encode("ascii")


# -- STEP ------------------------------------------------------------------------------------------------------------------------------------

def _faces(body: np.ndarray) -> tuple[np.ndarray, list[tuple[np.ndarray, list[list[int]]]]]:
    """The body as flat faces: (points, [(normal, [the outer edge, holes ...])]). Triangles that lie in one plane and touch are one face."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    points, faces = solids.welded(body)
    a, b, c = (points[faces[:, k]] for k in range(3))
    normal = np.cross(b - a, c - a)
    size = np.linalg.norm(normal, axis=1)
    normal /= np.maximum(size, 1e-15)[:, None]
    count = len(points)
    edges = np.concatenate([np.c_[faces[:, k], faces[:, (k + 1) % 3], np.arange(len(faces))] for k in range(3)])
    there, back = edges[:, 0] * count + edges[:, 1], edges[:, 1] * count + edges[:, 0]
    order = np.argsort(there)
    partner = edges[order[np.minimum(np.searchsorted(there, back, sorter=order), len(order) - 1)], 2]
    one, two = edges[:, 2], partner
    far = np.abs(np.einsum("ij,ij->i", normal[one], points[faces[two]].mean(1) - a[one]))
    large = np.where(size[one] >= size[two], one, two)
    off = np.abs(np.einsum("ijk,ik->ij", points[faces[np.where(large == one, two, one)]] - a[large][:, None], normal[large])).max(1)
    thin = np.minimum(size[one], size[two]) < 1e-5
    flat = (off < 2e-5) & (far < 1e-2)
    same = flat & ~thin & (np.einsum("ij,ij->i", normal[one], normal[two]) > 0.99999)
    links = [np.c_[one[same], two[same]]]
    # a triangle that is almost a line has no side of its own: it joins its largest neighbour, and only that one
    lean = size < 1e-5
    rows = np.flatnonzero(flat & lean[one])
    rows = rows[np.lexsort((size[two[rows]], one[rows]))]
    last = np.r_[one[rows][1:] != one[rows][:-1], True] if len(rows) else np.zeros(0, bool)
    links.append(np.c_[one[rows[last]], two[rows[last]]])
    links = np.concatenate(links)
    _, group = connected_components(coo_matrix((np.ones(len(links)), links.T), shape=(len(faces),) * 2), directed=False)
    # small bends can add up over many triangles: such a side stays in triangles
    order = np.argsort(size)
    lead = np.zeros(group.max() + 1, dtype=int)
    lead[group[order]] = order                                  # the largest triangle of each side
    away = np.abs(np.einsum("ijk,ik->ij", points[faces] - a[lead[group]][:, None], normal[lead[group]])).max(1)
    bent = np.isin(group, np.unique(group[away > 1e-4]))
    group = np.where(bent, group.max() + 1 + np.arange(len(group)), group)
    border = group[one] != group[two]
    made = []
    by: dict[int, dict[int, list[int]]] = {}
    for u, v, t in edges[border].tolist():
        by.setdefault(int(group[t]), {}).setdefault(u, []).append(v)
    biggest: dict[int, int] = {}
    for t in np.argsort(size):
        biggest[int(group[t])] = int(t)
    for g, nexts in by.items():
        n = normal[biggest[g]]
        frame = solids.frame_along(n)
        loops = []
        while nexts:
            start = next(iter(nexts))
            chain, at, came = [start], start, None
            while True:
                ways = nexts[at]
                if len(ways) > 1 and came is not None:                     # two edges meet in one corner: the sharpest turn to the left stays in this loop
                    here = (points[at] - points[came]) @ frame[:2].T
                    k = max(range(len(ways)), key=lambda i: math.atan2(*(lambda w: (here[0] * w[1] - here[1] * w[0], here @ w))((points[ways[i]] - points[at]) @ frame[:2].T)))
                else:
                    k = 0
                to = ways.pop(k)
                if not ways:
                    del nexts[at]
                came, at = at, to
                if at == start:
                    break
                chain.append(at)
            loops.append(chain)

        def area(loop: list[int]) -> float:
            q = points[loop] @ frame[:2].T
            r = np.roll(q, -1, axis=0)
            return float((q[:, 0] * r[:, 1] - q[:, 1] * r[:, 0]).sum())
        made.append((n, sorted(loops, key=area, reverse=True)))
    return points, made


def step(rows: list[dict[str, Any]], name: str) -> bytes:
    """AP214 with a solid of flat faces for each part: exact for flat sides, curves in straight pieces that leave them by 0.01 mm at most."""
    out: list[str] = []

    def put(text: str) -> int:
        out.append(f"#{len(out) + 1}={text};")
        return len(out)
    real = lambda v: f"{(0.0 if abs(v) < 1e-9 else v):.6f}".rstrip("0")                         # noqa: E731
    triple = lambda v: f"({','.join(real(float(q)) for q in v)})"                              # noqa: E731
    app = put("APPLICATION_CONTEXT('automotive design')")
    put(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#{app})")
    about = put(f"PRODUCT_CONTEXT('',#{app},'mechanical')")
    stage = put(f"PRODUCT_DEFINITION_CONTEXT('part definition',#{app},'design')")
    mm, rad, sr = put("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))"), put("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))"), put("(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())")
    fine = put(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-4),#{mm},'distance_accuracy_value','')")
    space = put(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{fine}))GLOBAL_UNIT_ASSIGNED_CONTEXT((#{mm},#{rad},#{sr}))REPRESENTATION_CONTEXT('',''))")
    origin = put(f"AXIS2_PLACEMENT_3D('',#{put('CARTESIAN_POINT(' + chr(39) * 2 + ',(0.,0.,0.))')},#{put('DIRECTION(' + chr(39) * 2 + ',(0.,0.,1.))')},#{put('DIRECTION(' + chr(39) * 2 + ',(1.,0.,0.))')})")
    safe = lambda t: re.sub(r"[^\x20-\x7e]|['\\]", "_", t)                                     # noqa: E731
    for q in rows:
        points, faces = _faces(np.asarray(q["mesh"], float))
        bodies = []
        for turn, at in q["places"]:
            p = points @ turn.T + at
            place = [0] * len(p)
            corner = [0] * len(p)
            edges: dict[tuple[int, int], int] = {}

            def towards(way: np.ndarray) -> int:
                return put(f"DIRECTION('',{triple(way)})")

            def vertex(i: int) -> int:
                if not corner[i]:
                    place[i] = put(f"CARTESIAN_POINT('',{triple(p[i])})")
                    corner[i] = put(f"VERTEX_POINT('',#{place[i]})")
                return corner[i]
            shell = []
            for normal, loops in faces:
                n = turn @ normal
                bounds = []
                for k, loop in enumerate(loops):
                    used = []
                    for a, b in zip(loop, [*loop[1:], loop[0]]):
                        u, v = min(a, b), max(a, b)
                        if (u, v) not in edges:
                            va, vb = vertex(u), vertex(v)
                            way = p[v] - p[u]
                            long = float(np.linalg.norm(way))
                            vector = put(f"VECTOR('',#{towards(way / long)},{real(long)})")
                            line = put(f"LINE('',#{place[u]},#{vector})")
                            edges[u, v] = put(f"EDGE_CURVE('',#{va},#{vb},#{line},.T.)")
                        used.append(put(f"ORIENTED_EDGE('',*,*,#{edges[u, v]},{'.T.' if a < b else '.F.'})"))
                    bounds.append(put(f"{'FACE_OUTER_BOUND' if k == 0 else 'FACE_BOUND'}('',#{put('EDGE_LOOP(' + chr(39) * 2 + ',(' + ','.join(f'#{e}' for e in used) + '))')},.T.)"))
                side = solids.frame_along(n)[0]
                axes = put(f"AXIS2_PLACEMENT_3D('',#{place[loops[0][0]]},#{towards(n)},#{towards(side)})")
                plane = put(f"PLANE('',#{axes})")
                shell.append(put(f"ADVANCED_FACE('',({','.join(f'#{b}' for b in bounds)}),#{plane},.T.)"))
            bodies.append(put(f"MANIFOLD_SOLID_BREP('{safe(q['name'])}',#{put('CLOSED_SHELL(' + chr(39) * 2 + ',(' + ','.join(f'#{f}' for f in shell) + '))')})"))
        product = put(f"PRODUCT('{safe(q['name'])}','{safe(q['name'])}','',(#{about}))")
        put(f"PRODUCT_RELATED_PRODUCT_CATEGORY('part','',(#{product}))")
        version = put(f"PRODUCT_DEFINITION_FORMATION('','',#{product})")
        shape = put(f"PRODUCT_DEFINITION_SHAPE('','',#{put(f'PRODUCT_DEFINITION({chr(39)}design{chr(39)},{chr(39) * 2},#{version},#{stage})')})")
        form = put(f"ADVANCED_BREP_SHAPE_REPRESENTATION('{safe(q['name'])}',(#{origin},{','.join(f'#{b}' for b in bodies)}),#{space})")
        put(f"SHAPE_DEFINITION_REPRESENTATION(#{shape},#{form})")
    head = f"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('gears'),'2;1');\nFILE_NAME('{safe(name)}.step','',(''),(''),'','embeddyn','');\nFILE_SCHEMA(('AUTOMOTIVE_DESIGN {{ 1 0 10303 214 1 1 1 1 }}'));\nENDSEC;\nDATA;\n"
    return (head + "\n".join(out) + "\nENDSEC;\nEND-ISO-10303-21;\n").encode("ascii")
