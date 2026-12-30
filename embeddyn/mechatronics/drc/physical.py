"""Rules about space: parts on a board, boards and bodies in an enclosure, and a mechanism at its start.

On a board the solids are the ones its 3-D view shows (boardkit/solid.py). In the assembly every board and body sits
where the project says (``metadata.physical``, millimetres and degrees, z up):

    physical:
      enclosure: {size: [160, 110, 45], wall: 2}         # its outside; the inner corner of the floor is at 0, 0, 0
      bodies:
        panel: {at: [78, 53, 8], turn: [0, 0, 90]}       # a board of the project, by its node: middle of its underside
        battery: {shape: box, size: [60, 40, 12], at: [40, 30, 0]}          # box or cylinder: a body of your own
"""
from __future__ import annotations

import itertools
import math
from pathlib import Path
from typing import Any, Iterator

import numpy as np

from ..boardkit import solid
from ..exact3d import geometry
from . import Context, Param, found, rule
from .logic import boards, match
from .solids import Solid, box, boxes_apart, cylinder, depth, distance, rotation

COLLISIONS = "Collisions"
ALLOW = Param("allow_mm", 0.1, "Allowed overlap (mm)", "models are not exact")
Found = Iterator[dict[str, Any]]
TO_ROOM = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])      # the board model's x right, y up, z to the viewer


def solids_of(shape: dict[str, Any], position: int, panel: dict[str, Any], name: str) -> list[Solid]:
    """One shape of a board's picture as solids: x right, y to the back, z up, from the middle of the board's underside."""
    make = solid.SOLIDS.get(shape["type"])
    if make is None:
        return []
    width, height = (float(v) for v in panel.get("board") or (panel["width"], panel["height"]))
    maker = solid._Maker(width, height, bool(panel.get("bare")))
    make(maker, shape, position)
    out = []
    for prim in maker.prims:
        w, up, d = prim["s"]
        if min(w, up, d) <= 0:
            continue
        body = (cylinder if prim["t"] == "cyl" else box)(name, (w, d, up), (0, 0, -up / 2))
        points = body.points @ TO_ROOM                     # into the model's frame, to turn it as the viewer does
        if any(prim.get("r") or ()):
            points = np.array([solid._turned(tuple(p), prim["r"]) for p in points])
        out.append(Solid(name, (points + np.array(prim["p"])) @ TO_ROOM.T, body.faces))
    return out


def parts_of(c: Context, row: dict[str, Any]) -> list[dict[str, Any]]:
    """What stands on a board: [{name, own (one of its parts, not its drawing), type, solids, on (over the board)}]."""
    def make() -> list[dict[str, Any]]:
        panel = row["board"].panel
        width, height = panel.get("board") or (panel["width"], panel["height"])
        rows: dict[str, dict[str, Any]] = {}
        for position, shape in enumerate(panel["shapes"]):
            name = str(shape.get("part") or shape.get("label") or f"{shape['type']} {position + 1}")
            bodies = solids_of(shape, position, panel, name)
            if not bodies:
                continue
            x, y = float(shape["x"]), float(shape["y"])
            if shape["type"] in {"rect", "boxheader"}:
                x, y = x + shape["w"] / 2, y + shape["h"] / 2
            part = rows.setdefault(name, {"name": name, "own": bool(shape.get("part")), "type": shape["type"], "style": str(shape.get("style") or ""), "solids": [],
                                          "on": 0 <= x <= width and 0 <= y <= height})
            part["solids"] += bodies
        return list(rows.values())
    return c.once(f"parts of {row['board'].id}", make)


def checked_boards(c: Context) -> list[dict[str, Any]]:
    """The project's own boards with a picture: a finished board of the list is as it is."""
    out = []
    for row in boards(c):
        name = row["board"].name
        if not row["raw"]:
            c.note(f"{name} is a finished board: its own parts were not checked against each other")
        elif not row["board"].panel:
            c.note(f"{name} has no picture, so nothing on it was checked for collisions")
        else:
            out.append(row)
    return out


def worst(a: list[Solid], b: list[Solid], within: float) -> tuple[float, float]:
    """(deepest overlap, smallest gap) of two groups of solids; a gap beyond ``within`` is not worked out (inf)."""
    deep, gap = 0.0, math.inf
    for p, q in itertools.product(a, b):
        apart = boxes_apart(p, q)
        if apart > min(within, gap):
            continue
        d = depth(p, q) if apart == 0 else 0.0
        if d > 0:
            deep, gap = max(deep, d), 0.0
        elif not deep:
            gap = min(gap, distance(p, q))
    return deep, gap


def _pairs(c: Context, row: dict[str, Any], within: float) -> Iterator[tuple[dict[str, Any], dict[str, Any], float, float]]:
    for a, b in itertools.combinations([p for p in parts_of(c, row) if p["on"]], 2):
        if a["own"] or b["own"]:                            # drawing on drawing is only the picture
            deep, gap = worst(a["solids"], b["solids"], within)
            if deep or gap <= within:
                yield a, b, deep, gap


@rule("board.overlap", "Parts collide on a board", COLLISIONS, "error", "Two parts of a board take the same space.", ALLOW)
def _overlap(c: Context, use: dict[str, Any]) -> Found:
    for row in checked_boards(c):
        for a, b, deep, _ in _pairs(c, row, 0.0):
            if deep > use["allow_mm"]:
                yield found(f"{row['board'].name}: {a['name']} and {b['name']} overlap by {deep:.2f} mm", row["board"].id, a["name"], b["name"],
                            node=row["node"], part=a["name"], other=b["name"], measured=round(deep, 3))


@rule("board.clearance", "Parts too close on a board", COLLISIONS, "warning", "Parts closer than the assembly needs: the placer's nozzle, a soldering iron, heat.",
      Param("clearance_mm", 0.25, "Clearance (mm)"), Param("except", "", "Except", "part names"))
def _clearance(c: Context, use: dict[str, Any]) -> Found:
    for row in checked_boards(c):
        for a, b, deep, gap in _pairs(c, row, use["clearance_mm"]):
            if not deep and gap < use["clearance_mm"] - 1e-6 and not match(a["name"], use["except"]) and not match(b["name"], use["except"]):
                yield found(f"{row['board'].name}: {a['name']} and {b['name']} are {gap:.2f} mm apart, {use['clearance_mm']:g} mm wanted", row["board"].id, a["name"], b["name"],
                            node=row["node"], part=a["name"], other=b["name"], measured=round(gap, 3), limit=use["clearance_mm"])


def _outline(row: dict[str, Any]) -> list[tuple[float, float]]:
    """The board's edge in the frame of its solids."""
    panel = row["board"].panel
    w, h = (float(v) for v in panel.get("board") or (panel["width"], panel["height"]))
    points = panel.get("outline") or [(0, 0), (w, 0), (w, h), (0, h)]
    return [(x - w / 2, h / 2 - y) for x, y in points]


def edge_gap(body: Solid, edge: list[tuple[float, float]]) -> float:
    """How far a part's outline stays inside the board's edge; negative: by how much it sticks out."""
    points = [(float(x), float(y)) for x, y, _ in body.points]
    out = [geometry.distance_to(edge, p) for p in points if not geometry.inside(edge, p)]
    if out and max(out) > 1e-6:
        return -max(out)
    lines = [(p, q) for p, q in zip(edge, edge[1:] + edge[:1])]
    half = len(points) // 2                                 # corners of the edge that reach into the part (a notch)
    middle = np.mean(points, axis=0)
    ring = sorted(set((round(x, 6), round(y, 6)) for x, y in points), key=lambda p: math.atan2(p[1] - middle[1], p[0] - middle[0]))
    if len(ring) > 2 and half:
        dents = [geometry.distance_to(ring, p) for p, _ in lines if geometry.inside(ring, p)]
        if dents:
            return -max(dents)
        return min([geometry.distance_to(edge, p) for p in points] + [geometry.distance_to(ring, p) for p, _ in lines])
    return min(geometry.distance_to(edge, p) for p in points)


@rule("board.edge", "Part at the board's edge", COLLISIONS, "warning", "A part sticks out over the board's edge or sits closer to it than the panel cut allows. Parts that hang on a cable are not counted.",
      Param("clearance_mm", 0.3, "Distance to the edge (mm)"), Param("overhang", "usb*, J*, P*, *connector*, *plug*", "May stick out", "part names; plugs always may"))
def _edge(c: Context, use: dict[str, Any]) -> Found:
    from ..boardkit.kinds import KINDS
    for row in checked_boards(c):
        edge = _outline(row)
        hanging = {str(p.get("id")) for p in row["raw"].get("parts") or [] if isinstance(p, dict) and (not p.get("at") or (p.get("kind") in KINDS and KINDS[p["kind"]].offboard))}
        for part in parts_of(c, row):
            if not part["own"] or part["type"] == "plug" or part["style"] == "connector" or match(part["name"], use["overhang"]) or (not part["on"] and part["name"] in hanging):
                continue
            gap = min(edge_gap(s, edge) for s in part["solids"])
            if gap < use["clearance_mm"] - 1e-6:
                text = f"sticks out over the edge by {-gap:.2f} mm" if gap < 0 else f"is {gap:.2f} mm from the edge, {use['clearance_mm']:g} mm wanted"
                yield found(f"{row['board'].name}: {part['name']} {text}", row["board"].id, part["name"], node=row["node"], part=part["name"], measured=round(gap, 3), limit=use["clearance_mm"],
                            severity="error" if gap < -0.1 else None)


@rule("board.screw", "Part over a mounting hole", COLLISIONS, "error", "A part stands where the screw's head or its washer goes.",
      Param("smallest_mm", 2.0, "Holes from (mm)", "smaller holes are not for screws"), Param("head_mm", 2.0, "Head beyond the hole (mm)", "an M3 pan head covers about 1.3 mm around a 3.2 mm hole"))
def _screw(c: Context, use: dict[str, Any]) -> Found:
    for row in checked_boards(c):
        panel = row["board"].panel
        w, h = (float(v) for v in panel.get("board") or (panel["width"], panel["height"]))
        for shape in panel["shapes"]:
            r = float(shape.get("r") or 0)
            if shape["type"] != "hole" or 2 * r < use["smallest_mm"]:
                continue
            x, y = shape["x"] - w / 2, h / 2 - shape["y"]
            head = cylinder("screw", (2 * (r + use["head_mm"]),) * 2 + (4.0,), (x, y, solid.THICK))
            for part in parts_of(c, row):
                deep, _ = worst([head], part["solids"], 0.0) if part["on"] else (0.0, 0.0)
                if deep > 0.05:
                    yield found(f"{row['board'].name}: {part['name']} is under the screw head of the hole at {shape['x']:g}, {shape['y']:g}", row["board"].id, part["name"], f"{shape['x']:g},{shape['y']:g}",
                                node=row["node"], part=part["name"], measured=round(deep, 3))


@rule("board.height", "Part too tall", COLLISIONS, "off", "A part higher than the room over the board. Off until you set the height your case leaves.",
      Param("maximum_mm", 15.0, "Highest part (mm over the board)"), Param("except", "", "Except", "part names"))
def _height(c: Context, use: dict[str, Any]) -> Found:
    for row in checked_boards(c):
        for part in parts_of(c, row):
            tall = max(float(s.high[2]) for s in part["solids"]) - solid.THICK
            if part["on"] and tall > use["maximum_mm"] + 1e-6 and not match(part["name"], use["except"]):
                yield found(f"{row['board'].name}: {part['name']} is {tall:.1f} mm high, {use['maximum_mm']:g} mm allowed", row["board"].id, part["name"], node=row["node"], part=part["name"],
                            measured=round(tall, 2), limit=use["maximum_mm"])


# -- the assembly -----------------------------------------------------------------------------------------------------

def _numbers(value: Any, what: str, least: float | None = None) -> list[float]:
    try:
        out = [float(v) for v in value]
    except (TypeError, ValueError):
        out = []
    if len(out) != 3 or not all(math.isfinite(v) for v in out) or (least is not None and min(out) <= least):
        raise ValueError(f"{what}: three numbers{' above 0' if least is not None else ''}, not {value!r}")
    return out


def placement(graph: dict[str, Any]) -> dict[str, Any]:
    """``metadata.physical``, checked."""
    raw = ((graph.get("extra") or {}).get("metadata") or {}).get("physical") or {}
    out: dict[str, Any] = {"enclosure": None, "bodies": {}}
    if raw.get("enclosure"):
        size, wall = _numbers(raw["enclosure"].get("size"), "enclosure size", 0), float(raw["enclosure"].get("wall") or 0)
        if wall < 0 or min(size) <= 2 * wall:
            raise ValueError("the enclosure's walls leave no room inside")
        out["enclosure"] = {"size": size, "wall": wall}
    for name, item in (raw.get("bodies") or {}).items():
        body = {"at": _numbers(item.get("at"), f"{name}, at"), "turn": _numbers(item.get("turn") or (0, 0, 0), f"{name}, turn")}
        if item.get("shape"):
            if item["shape"] not in {"box", "cylinder"}:
                raise ValueError(f"{name}: a body is a box or a cylinder, not {item['shape']!r}")
            body.update(shape=item["shape"], size=_numbers(item.get("size"), f"{name}, size", 0))
        out["bodies"][str(name)] = body
    return out


def board_solids(c: Context, row: dict[str, Any]) -> list[Solid]:
    panel = row["board"].panel
    width, height = (float(v) for v in panel.get("board") or (panel["width"], panel["height"]))
    slab = [] if panel.get("bare") else [box("the board", (p["s"][0], p["s"][2], p["s"][1]), (p["p"][0], -p["p"][2], p["p"][1] - p["s"][1] / 2)) for p in solid._slab(panel, width, height)]
    return slab + [s for part in parts_of(c, row) if part["on"] for s in part["solids"]]


def assembly(c: Context) -> dict[str, dict[str, Any]]:
    """{name: {node, solids in the room}} of everything that has a place."""
    def make() -> dict[str, dict[str, Any]]:
        placed, out = placement(c.graph), {}
        rows = {node: row for row in boards(c) for node in row["nodes"]}
        for name, body in placed["bodies"].items():
            if body.get("shape"):
                made = [(cylinder if body["shape"] == "cylinder" else box)(name, tuple(body["size"]))]
            elif name in rows and rows[name]["board"].panel:
                made = board_solids(c, rows[name])
            else:
                c.note(f"{name} has a place in the assembly, but is no board with a picture: it was left out")
                continue
            turn = rotation(body["turn"])
            out[name] = {"node": name if name in rows else "", "solids": [s.moved(turn, np.array(body["at"])) for s in made]}
        return out
    return c.once("assembly", make)


def _between(c: Context, within: float) -> Iterator[tuple[str, str, str, float, float]]:
    for (a, one), (b, two) in itertools.combinations(assembly(c).items(), 2):
        deep, gap, who = 0.0, math.inf, ""
        for p, q in itertools.product(one["solids"], two["solids"]):
            apart = boxes_apart(p, q)
            if apart > min(within, gap):
                continue
            d = depth(p, q) if apart == 0 else 0.0
            if d > deep or (not deep and not d and (near := distance(p, q)) < gap):
                deep, gap = max(deep, d), 0.0 if d else near
                who = " and ".join(f"{s.name} of {n}" if s.name != n else n for s, n in ((p, a), (q, b)))
        if deep or gap <= within:
            yield a, b, who, deep, gap


@rule("assembly.overlap", "Things collide in the assembly", COLLISIONS, "error", "Two placed boards or bodies take the same space.", ALLOW)
def _collide(c: Context, use: dict[str, Any]) -> Found:
    for a, b, who, deep, _ in _between(c, 0.0):
        if deep > use["allow_mm"]:
            yield found(f"{who} overlap by {deep:.2f} mm", a, b, node=assembly(c)[a]["node"] or assembly(c)[b]["node"], part=a, other=b, measured=round(deep, 3))


@rule("assembly.clearance", "Things too close in the assembly", COLLISIONS, "warning", "Two placed boards or bodies are closer than wanted. Set 0 for things that rest on each other, or waive the pair.",
      Param("clearance_mm", 1.0, "Clearance (mm)"))
def _near(c: Context, use: dict[str, Any]) -> Found:
    for a, b, who, deep, gap in _between(c, use["clearance_mm"]):
        if not deep and gap < use["clearance_mm"] - 1e-6:
            yield found(f"{who} are {gap:.2f} mm apart, {use['clearance_mm']:g} mm wanted", a, b, node=assembly(c)[a]["node"] or assembly(c)[b]["node"], part=a, other=b,
                        measured=round(gap, 3), limit=use["clearance_mm"])


@rule("assembly.enclosure", "Does not fit the enclosure", COLLISIONS, "error", "Something reaches into a wall, the floor or the lid of the enclosure.",
      Param("clearance_mm", 0.0, "Distance to the walls (mm)", "the floor is not counted: things stand on it"), ALLOW)
def _fits(c: Context, use: dict[str, Any]) -> Found:
    case = placement(c.graph)["enclosure"]
    if not case:
        return
    room = np.array(case["size"]) - 2 * case["wall"]
    for name, body in assembly(c).items():
        low, high = np.min([s.low for s in body["solids"]], axis=0), np.max([s.high for s in body["solids"]], axis=0)
        sides = {"left wall": -low[0], "right wall": high[0] - room[0], "front wall": -low[1], "back wall": high[1] - room[1], "lid": high[2] - room[2], "floor": -low[2]}
        for side, over in sides.items():
            limit = use["allow_mm"] if side == "floor" or not use["clearance_mm"] else -use["clearance_mm"]
            if over > limit + 1e-6:
                text = f"reaches {over:.2f} mm into the {side}" if over > 0 else f"is {-over:.2f} mm from the {side}, {use['clearance_mm']:g} mm wanted"
                yield found(f"{name} {text}", name, side, node=body["node"], part=name, measured=round(float(-over), 3))


@rule("assembly.unplaced", "Board without a place", COLLISIONS, "info", "The assembly has places, but not for this board, so it was not checked against the rest.")
def _unplaced(c: Context, _: dict[str, Any]) -> Found:
    placed = placement(c.graph)
    if not placed["bodies"] and not placed["enclosure"]:
        if boards(c):
            c.note("no board has a place in the assembly yet, so boards were not checked against each other or a case (Placement)")
        return
    for row in boards(c):
        for node in row["nodes"]:
            if node not in placed["bodies"]:
                yield found(f"{node} has no place in the assembly", node, node=node)


@rule("mechanism.overlap", "Mechanism collides at its start", COLLISIONS, "warning", "Bodies of a MuJoCo model are in each other where the project starts it (`initial`); the solver would throw them apart or clamp them.",
      Param("allow_mm", 0.5, "Allowed overlap (mm)"), Param("ground", False, "Count planes too", "a floor or wall that a body stands in"))
def _mechanism(c: Context, use: dict[str, Any]) -> Found:
    for n in c.nodes:
        spec = n.get("spec") or {}
        if (spec.get("options") or {}).get("backend") != "mujoco" or not spec.get("model"):
            continue
        path = (c.root / str(spec["model"])).resolve()
        try:
            import mujoco
        except ImportError:
            c.note(f"{n['id']}: MuJoCo is not installed, so the mechanism was not checked")
            continue
        except OSError as error:
            c.note(f"{n['id']}: MuJoCo does not start here, so the mechanism was not checked ({error})")
            continue
        model = mujoco.MjModel.from_xml_path(str(Path(path)))
        data = mujoco.MjData(model)
        for address, value in ((spec.get("options") or {}).get("initial") or {}).items():      # where the project parks it
            kind, _, name = str(address).partition(":")
            name, _, index = name.rstrip("]").partition("[")
            joint = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, name)
            if kind == "qpos" and joint >= 0:
                data.qpos[model.jnt_qposadr[joint] + int(index or 0)] = float(value)
        mujoco.mj_forward(model, data)
        for contact in data.contact[:data.ncon]:
            pair = [int(g) for g in contact.geom]
            if contact.dist * 1000 >= -use["allow_mm"] or (not use["ground"] and any(model.geom_type[g] == mujoco.mjtGeom.mjGEOM_PLANE for g in pair)):
                continue
            names = [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, g) or f"{mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, model.geom_bodyid[g])} (geom {g})" for g in pair]
            yield found(f"{n['id']}: {names[0]} and {names[1]} overlap by {-contact.dist * 1000:.2f} mm", n["id"], *names, node=n["id"], part=names[0], other=names[1], measured=round(-contact.dist * 1000, 3))


# -- for the placement window -----------------------------------------------------------------------------------------

def _hull(points: np.ndarray) -> list[list[float]]:
    rows = sorted({(round(float(x), 2), round(float(y), 2)) for x, y in points})
    if len(rows) < 3:
        return [list(p) for p in rows]

    def half(row: list[tuple[float, float]]) -> list[tuple[float, float]]:
        out: list[tuple[float, float]] = []
        for p in row:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    return [list(p) for p in half(rows) + half(rows[::-1])]


def _outlines(solids: list[np.ndarray], axes: list[int]) -> list[list[list[float]]]:
    """The solids seen along the third axis, each outline once."""
    seen = {tuple(map(tuple, _hull(points[:, axes]))) for points in solids}

    def area(outline: tuple) -> float:
        return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(outline, outline[1:] + outline[:1])))
    return [[list(p) for p in outline] for outline in sorted(seen, key=area, reverse=True) if len(outline) > 2]      # small ones on top


def views(graph: dict[str, Any], arrange: bool = False) -> dict[str, Any]:
    """What the placement window draws: every board and body with the outlines of its parts from above and from the front, relative to
    its place. ``arrange`` puts the boards without a place in a row beside the others, on the floor."""
    c = Context(graph)
    placed = placement(graph)
    free = [{"name": node, "title": f"{node} ({row['board'].name})", "picture": bool(row["board"].panel)} for row in boards(c) for node in row["nodes"] if node not in placed["bodies"]]
    added: dict[str, Any] = {}
    if arrange:
        x = max([5.0, *(float(s.high[0]) + 5 for body in assembly(c).values() for s in body["solids"])])
        rows = {node: row for row in boards(c) for node in row["nodes"]}
        for item in free:
            if not item["picture"]:
                continue
            made = board_solids(c, rows[item["name"]])
            low, high = np.min([s.low for s in made], axis=0), np.max([s.high for s in made], axis=0)
            added[item["name"]] = {"at": [round(x - float(low[0]), 1), round(5 - float(low[1]), 1), round(-float(low[2]), 1) + 0.0], "turn": [0.0, 0.0, 0.0]}
            x += float(high[0] - low[0]) + 5
    out = []
    for name, body in assembly(c).items():
        each = [s.points - np.array(placed["bodies"][name]["at"]) for s in body["solids"]]
        points = np.vstack(each)
        out.append({"name": name, "node": body["node"], "top": _outlines(each, [0, 1]), "front": _outlines(each, [0, 2]),
                    "size": [round(float(v), 1) for v in points.max(axis=0) - points.min(axis=0)]})
    return {**placed, "views": out, "free": free, "added": added, "notes": c.notes}
