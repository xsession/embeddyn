"""KiCad's copper as plain numbers in millimetres, for the Lab. x points right, y up (KiCad's points down)."""
from __future__ import annotations

import math
from typing import Any, Iterable

MM = 1e-6                                                                                    # KiCad counts nanometres


def xy(v: Any) -> list[float]:
    return [round(v.x * MM, 6), round(-v.y * MM, 6)]


def arc(start: list[float], mid: list[float], end: list[float], step: float = 15.0) -> list[list[float]]:
    """Points along the arc through three points, one for every ``step`` degrees."""
    (ax, ay), (bx, by), (cx, cy) = start, mid, end
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return [start, end]
    a, b, c = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    x, y = (a * (by - cy) + b * (cy - ay) + c * (ay - by)) / d, (a * (cx - bx) + b * (ax - cx) + c * (bx - ax)) / d
    r, first = math.hypot(ax - x, ay - y), math.atan2(ay - y, ax - x)
    whole = lambda p: (math.atan2(p[1] - y, p[0] - x) - first) % (2 * math.pi)                    # noqa: E731
    sweep = whole(end) if whole(mid) <= whole(end) else whole(end) - 2 * math.pi
    n = max(2, math.ceil(abs(math.degrees(sweep)) / step))
    return [start, *([round(x + r * math.cos(first + sweep * i / n), 6), round(y + r * math.sin(first + sweep * i / n), 6)] for i in range(1, n)), end]


def outline(line: Iterable[Any]) -> list[list[float]]:
    out: list[list[float]] = []
    for node in line:
        if node.has_arc:
            out += arc(xy(node.arc.start), xy(node.arc.mid), xy(node.arc.end))
        elif node.has_point:
            out.append(xy(node.point))
    if len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


def _area(polygon: Any, net: str, layer: str) -> dict[str, Any]:
    return {"net": net, "layer": layer, "points": outline(polygon.outline), "holes": [outline(h) for h in polygon.holes]}


def names() -> dict[int, str]:
    from kipy.board_types import BoardLayer
    return {BoardLayer.BL_F_Cu: "F.Cu", BoardLayer.BL_B_Cu: "B.Cu", **{getattr(BoardLayer, f"BL_In{i}_Cu"): f"In{i}.Cu" for i in range(1, 31)}}


def stackup(board: Any) -> list[dict[str, Any]]:
    """The copper and the plastic from top to bottom."""
    layer, out = names(), []
    for row in board.get_stackup().layers:
        if row.layer in layer and getattr(row, "enabled", True):
            out.append({"copper": layer[row.layer], "t": row.thickness * MM})
        elif row.dielectric is not None:
            for d in row.dielectric.layers:
                out.append({"h": d.thickness * MM, "er": d.epsilon_r, "tand": d.loss_tangent})
    first = next((i for i, r in enumerate(out) if "copper" in r), 0)
    last = next((i for i in range(len(out) - 1, -1, -1) if "copper" in out[i]), len(out) - 1)
    return out[first:last + 1]


def whole(board: Any) -> dict[str, Any]:
    """The whole board: all its copper, its outline and its net classes."""
    from kipy.board_types import BoardLayer
    items = [*board.get_tracks(), *board.get_vias(), *board.get_zones(), *board.get_pads()]
    out = read(board, items)
    layer = names()
    for via, row in zip((i for i in items if type(i).__name__ == "Via"), out["vias"]):
        try:                                                                                     # blind and buried ones; a through via has the outer layers
            row["top"], row["bottom"] = layer[via.padstack.drill.start_layer], layer[via.padstack.drill.end_layer]
        except (AttributeError, KeyError):
            pass
    out["edges"] = []
    for shape in board.get_shapes():
        if getattr(shape, "layer", None) != getattr(BoardLayer, "BL_Edge_Cuts", None) or not hasattr(shape, "start"):
            continue
        a, b = xy(shape.start), xy(shape.end)
        kind = type(shape).__name__
        out["edges"].append(arc(a, xy(shape.mid), b) if hasattr(shape, "mid") else [a, [b[0], a[1]], b, [a[0], b[1]], a] if "Rectangle" in kind else [a, b])
    try:                                                                                          # KiCad 9.0.1 and later
        nets = list(board.get_nets())
        out["net_class"] = {n: c.name for n, c in board.get_netclass_for_nets(nets).items() if c.name != "Default"}
    except Exception:                                                                             # noqa: BLE001 - the classes are a help, not a need
        out["net_class"] = {}
    return out


def read(board: Any, items: list[Any]) -> dict[str, Any]:
    """The selected tracks, vias, pads, copper areas and parts."""
    from kipy.board_types import ArcTrack, BoardPolygon, FootprintInstance, Pad, Track, Via, Zone
    layer = names()
    net = lambda item: (item.net.name if item.net is not None else "")                             # noqa: E731
    out: dict[str, Any] = {"name": str(getattr(board, "name", "") or "board"), "tracks": [], "vias": [], "pads": [], "areas": [], "stackup": stackup(board)}
    feet = {f.id.value: f for f in items if isinstance(f, FootprintInstance)}
    pads = {p.id.value: p for p in items if isinstance(p, Pad)}
    single = set(pads)
    parent = lambda p: p.proto.parent.value if hasattr(p.proto, "parent") else ""                  # noqa: E731
    everyone = board.get_pads() if feet or pads else []
    texts = {f.id.value: f for f in (board.get_footprints() if everyone else [])}
    inner = {q.id.value: k for k, f in {**texts, **feet}.items() for q in f.definition.pads}          # where a pad does not name its part itself
    home = lambda p: parent(p) or inner.get(p.id.value, "")                                        # noqa: E731
    for p in everyone:
        if home(p) in feet:
            pads.setdefault(p.id.value, p)
    ids = {k: home(p) for k, p in pads.items()}
    for item in items:
        if isinstance(item, ArcTrack):
            out["tracks"].append({"net": net(item), "layer": layer.get(item.layer, ""), "w": item.width * MM, "points": arc(xy(item.start), xy(item.mid), xy(item.end))})
        elif isinstance(item, Track):
            out["tracks"].append({"net": net(item), "layer": layer.get(item.layer, ""), "w": item.width * MM, "points": [xy(item.start), xy(item.end)]})
        elif isinstance(item, Via):
            x, y = xy(item.position)
            out["vias"].append({"net": net(item), "x": x, "y": y, "d": item.diameter * MM, "drill": item.drill_diameter * MM})
        elif isinstance(item, Zone):
            for k, polygons in item.filled_polygons.items():
                out["areas"] += [_area(p, net(item), layer[k]) for p in polygons if k in layer]
        elif isinstance(item, BoardPolygon) and item.layer in layer and item.attributes.fill.filled:
            out["areas"] += [_area(p, net(item), layer[item.layer]) for p in item.polygons]
    from kipy.board_types import BoardLayer
    chosen = list(pads.values())
    for side, name in ((BoardLayer.BL_F_Cu, "F.Cu"), (BoardLayer.BL_B_Cu, "B.Cu")):
        for p, shape in zip(chosen, board.get_pad_shapes_as_polygons(chosen, side) if chosen else []):
            if shape is None:
                continue
            f = texts.get(ids.get(p.id.value, ""))
            out["pads"].append({**_area(shape, net(p), name), "number": p.number, "alone": p.id.value in single, "ref": f.reference_field.text.value if f else "",
                                "value": f.value_field.text.value if f else "",
                                "footprint": str(getattr(getattr(f.definition, "id", None), "name", "") or "") if f else ""})
    return out
