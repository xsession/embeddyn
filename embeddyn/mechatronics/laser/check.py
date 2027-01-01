"""What would go wrong with a drawing at the laser, found before it is cut: [{level, text, shapes, at}]."""
from __future__ import annotations

from typing import Any

import numpy as np

from . import gcode, plan, shapes


def checks(doc: dict[str, Any]) -> list[dict[str, Any]]:
    import shapely as g
    machine, said = gcode.machine_of(doc), []
    sheet = doc.get("sheet") or {}
    layers = {q["id"]: q for q in doc.get("layers") or []}

    def say(level: str, text: str, which: list[dict[str, Any]], at: Any = None) -> None:
        said.append({"level": level, "text": text, "shapes": [s.get("id") for s in which], **({"at": [float(v) for v in at]} if at is not None else {})})
    bed = (0.0, 0.0, float(machine["width"]), float(machine["height"]))
    lines: list[tuple[Any, bool, dict[str, Any], dict[str, Any]]] = []
    for shape in doc.get("shapes") or []:
        layer = layers.get(shape.get("layer"))
        if layer is None:
            say("warning", "a shape has no layer and is not burnt", [shape])
            continue
        if shape.get("hidden") or not layer.get("output", True):
            continue
        steps, box = plan.steps_of(layer), shapes.box_of(shape)
        name = shape.get("name") or (shape.get("from") or {}).get("type") or ("picture" if shape.get("picture") else "shape")
        if box is None:
            continue
        if not (machine.get("rotary") or {}).get("on") and machine["start"] == "absolute":
            if box[0] < bed[0] - 0.01 or box[1] < bed[1] - 0.01 or box[2] > bed[2] + 0.01 or box[3] > bed[3] + 0.01:
                say("error", f"{name}: lies outside the machine's {bed[2]:g} x {bed[3]:g} mm", [shape])
            elif sheet.get("w") and (box[0] < float(sheet.get("x") or 0) - 0.01 or box[1] < float(sheet.get("y") or 0) - 0.01 or box[2] > float(sheet.get("x") or 0) + float(sheet["w"]) + 0.01
                                     or box[3] > float(sheet.get("y") or 0) + float(sheet.get("h") or 0) + 0.01):
                say("warning", f"{name}: reaches over the sheet of {float(sheet['w']):g} x {float(sheet.get('h') or 0):g} mm", [shape])
        modes = {s["mode"] for s in steps}
        if shape.get("picture"):
            if "picture" not in modes:
                say("error", f"{name}: a picture on the layer “{layer.get('name') or layer['id']}”, which does not engrave pictures", [shape])
            continue
        if modes == {"picture"}:
            say("warning", f"{name}: lines on a layer that only engraves pictures", [shape])
        rows = shapes.lines_of(shape)
        if modes & {"fill", "offset"} and any(not closed for _, closed in rows):
            say("warning", f"{name}: is open and is not filled. Join its ends, or give it to a layer that cuts lines", [shape], rows[[c for _, c in rows].index(False)][0][0])
        for points, closed in rows:
            lines.append((g.LineString(points), closed, shape, layer))
            if closed:
                body = g.Polygon(points) if len(points) > 3 else None
                if "line" in modes and body is not None and body.area < 0.5 and body.length < 3:
                    say("warning", f"{name}: a part of {body.area:.2f} mm² will burn away", [shape], points[0])
                if body is not None and not body.is_valid and not g.LineString(points).is_simple:
                    where = g.is_valid_reason(body)
                    at = [float(v) for v in where[where.find("[") + 1:-1].split()] if "[" in where else points[0]
                    say("warning", f"{name}: its outline crosses itself", [shape], at)
    cut = [(q, c, s, y) for q, c, s, y in lines if any(t["mode"] == "line" and float(t["power"]) > 0 for t in plan.steps_of(y))]
    _ends(g, cut, say)
    _close(g, cut, say, bool(machine.get("doubles", True)))
    for layer in layers.values():
        if layer.get("output", True):
            for step in plan.steps_of(layer):
                if float(step["speed"]) > float(machine["top"]):
                    say("warning", f"layer “{layer.get('name') or layer['id']}”: {float(step['speed']):g} mm/s is more than the machine's {float(machine['top']):g} mm/s", [])
    order = {"error": 0, "warning": 1, "note": 2}
    return sorted(said, key=lambda q: order[q["level"]])


def _ends(g: Any, cut: list[Any], say: Any) -> None:
    """Ends of open lines that nearly meet: meant to be closed, most likely."""
    ends = [(np.array(q.coords[k]), s, n) for n, (q, closed, s, _) in enumerate(cut) if not closed for k in (0, -1)]
    if len(ends) < 2:
        return
    points = np.array([e[0] for e in ends])
    tree = g.STRtree([g.Point(p) for p in points])
    seen = set()
    for a, b in zip(*tree.query([g.Point(p) for p in points], predicate="dwithin", distance=0.5)):
        far = float(np.hypot(*(points[a] - points[b])))
        if a < b and far > 0.001 and (ends[a][2], ends[b][2]) not in seen:
            seen.add((ends[a][2], ends[b][2]))
            say("warning", f"two ends are {far:.3f} mm apart. “Join lines” closes the gap", [ends[a][1]] if ends[a][1] is ends[b][1] else [ends[a][1], ends[b][1]], points[a])


def _close(g: Any, cut: list[Any], say: Any, single: bool) -> None:
    """Lines on each other, and lines so near that what is between them burns away."""
    bodies = [q for q, _, _, _ in cut]
    if len(bodies) < 2:
        return
    tree, doubled, near, told = g.STRtree(bodies), [], [], 0
    for a, b in zip(*tree.query(bodies, predicate="dwithin", distance=0.5)):
        if a >= b:
            continue
        both = bodies[a].buffer(0.005).intersection(bodies[b]).length if told < 400 else 0
        told += 1
        if both > 0.2:
            doubled.append((a, b, both))
        elif not bodies[a].intersects(bodies[b]):
            near.append((a, b, bodies[a].distance(bodies[b])))
    for a, b, both in doubled[:20]:
        say("note" if single else "warning", f"two lines lie on each other for {both:.1f} mm" + (": they are cut once" if single else " and are cut twice"), [cut[a][2], cut[b][2]], bodies[a].intersection(bodies[b].buffer(0.005)).representative_point().coords[0])
    for a, b, far in near[:20]:
        say("warning", f"two cuts are only {far:.2f} mm apart; the web between them may burn", [cut[a][2], cut[b][2]], g.shortest_line(bodies[a], bodies[b]).coords[0])
