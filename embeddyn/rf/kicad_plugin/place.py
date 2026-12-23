"""KiCad action: puts the layout that was sent from the Lab on the board, or brings the one that is there up to date."""
import math

import lab


def fit(old, now):
    """The turn and shift that take the first two points of ``old`` to ``now``, or None when the copper is no longer that shape."""
    (ax, ay), (bx, by) = old
    (cx, cy), (dx, dy) = now
    a, b = math.hypot(bx - ax, by - ay), math.hypot(dx - cx, dy - cy)
    if a < 1e-3 or abs(a - b) > 2e-3:
        return None
    turn = math.atan2(dy - cy, dx - cx) - math.atan2(by - ay, bx - ax)
    c, s = math.cos(turn), math.sin(turn)
    return turn, cx - (ax * c - ay * s), cy - (ax * s + ay * c)


def main() -> str:
    from kipy.board_types import BoardLayer, BoardPolygon, Net, Via
    from kipy.geometry import PolygonWithHoles, PolyLineNode, Vector2
    import copper

    board = lab.board()
    url = lab.find()
    slot = lab.call(url, "rfkicad/layout")
    if not slot:
        lab.show(url, "rf=design&tab=layout")
        return "No layout was sent yet. The RF layout editor is open: press “To KiCad” there, then this button again."
    known = {n.name for n in board.get_nets()}
    placed = (slot.get("placed") or {}).get(board.name)
    turn, sx, sy, old = 0.0, None, None, []
    if placed:
        ids = set(placed["ids"])
        old = [i for i in [*board.get_shapes(), *board.get_vias()] if i.id.value in ids]
        there = {i.id.value: i for i in old if isinstance(i, BoardPolygon) and len(i.polygons)}
        for key, local in zip(placed["ids"], placed["local"]):                              # the first piece that still has its shape says where all of it is
            piece = there.get(key)
            if piece is None or local is None:
                continue
            if piece.layer != BoardLayer.BL_F_Cu:
                raise lab.LabError("The layout on the board was flipped to the other side. Flip it back, or delete it, and press the button again.")
            where = fit(local, copper.outline(piece.polygons[0].outline)[:2])
            if where:
                turn, sx, sy = where
                break
    if sx is None:                                                                           # new: port 1 goes to what is selected, or to the page
        port = slot["ports"][0] if slot["ports"] else dict(zip("xy", slot["shapes"][0]["points"][0]))
        chosen = next((i for i in board.get_selection() if hasattr(i, "position")), None)
        x, y = copper.xy(chosen.position) if chosen is not None else (100.0, -100.0)
        sx, sy = x - port["x"], y - port["y"]
    c, s = math.cos(turn), math.sin(turn)
    at = lambda p: Vector2.from_xy(round((p[0] * c - p[1] * s + sx) * 1e6), round(-(p[0] * s + p[1] * c + sy) * 1e6))         # noqa: E731
    items, local = [], []
    for shape in slot["shapes"]:
        for layer in ([BoardLayer.BL_F_Cu, BoardLayer.BL_F_Mask] if shape.get("pad") else [BoardLayer.BL_F_Cu]):
            area, poly = PolygonWithHoles(), BoardPolygon()
            for p in shape["points"]:
                area.outline.append(PolyLineNode.from_point(at(p)))
            area.outline.closed = True
            poly.polygons.append(area)
            poly.layer = layer
            poly.attributes.fill.filled = True
            poly.attributes.stroke.width = 0
            if layer == BoardLayer.BL_F_Cu and shape.get("net") in known:
                poly.net = Net(name=shape["net"])
            items.append(poly)
            local.append(shape["points"][:2] if layer == BoardLayer.BL_F_Cu else None)
    ground = next((n for n in ("GND", "/GND", "GNDA", "0") if n in known), None)
    for v in slot["vias"]:
        via = Via()
        via.position = at((v["x"], v["y"]))
        via.drill_diameter = round(v["d"] * 1e6)
        via.diameter = round((v["d"] + 0.3) * 1e6)
        if ground:
            via.net = Net(name=ground)
        items.append(via)
    commit = board.begin_commit()
    try:
        if old:
            board.remove_items(old)
        made = board.create_items(items)
        board.push_commit(commit, f"RF layout {slot['name']}")
    except Exception:
        board.drop_commit(commit)
        raise
    lab.call(url, "rfkicad/placed", {"board": board.name, "ids": [i.id.value for i in made], "stamp": slot["stamp"], "local": local})
    if not old:
        board.clear_selection()
        board.add_to_selection(made)
    notes = [] if ground or not slot["vias"] else ["The board has no net GND: give the vias their net."]
    return "\n".join([f"{slot['name']}: {'brought up to date' if old else 'placed and selected; press M to move it'}.", *notes, *slot.get("notes", [])])


if __name__ == "__main__":
    lab.run(main)
