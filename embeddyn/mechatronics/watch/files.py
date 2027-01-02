"""Files of a watch: STL for printers, STEP for CAD, DXF and SVG of flat parts, a list of parts, the sound of its ticking. Any size: a model ten times as large can be printed."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from typing import Any

import numpy as np
import shapely

from ..gears import files as drawn
from ..gears import solids
from . import bodies, timing
from .design import METALS, SPRINGS, Watch

WRITES = {"stl": "STL", "step": "STEP", "dxf": "DXF", "svg": "SVG", "csv": "Parts list", "wav": "Sound"}
MATTER = {"steel": "Steel", "ruby": "Ruby", "blue": "Steel, blued", "dial": "Brass", "dark": "Paint or inlay", "spring": "Spring steel", **{k: v[0] for k, v in METALS.items() if k != "steel"}}


def chosen(found: dict[str, Any], only: list[str] | None) -> list[dict[str, Any]]:
    """The parts to make. Springs are bought: their bodies are only for the picture."""
    rows = [q for q in found["parts"] if (only is None or q["name"] in only)]
    if not rows:
        raise ValueError("choose a part first")
    rows = [q for q in rows if not q.get("bought")]
    if not rows:
        raise ValueError("springs are bought by their sizes, not made from a file: see the parts list")
    return rows


def write(doc: dict[str, Any], ending: str, only: list[str] | None = None, scale: float = 1.0) -> tuple[bytes, str]:
    if ending not in WRITES:
        raise ValueError(f"files can be {', '.join(WRITES.values())}")
    scale = float(scale)
    if not 0.01 <= scale <= 1000:
        raise ValueError("the scale lies between 0.01 and 1000")
    watch = Watch(doc)
    called = (re.sub(r"[^\w.+-]+", "-", str(doc.get("name") or "watch")).strip("-") or "watch") + (f"-{scale:g}x" if scale != 1 and ending != "wav" else "")
    if ending == "wav":
        rows = timing.times(watch, 30, 0.00003)
        if not rows:
            raise ValueError("the watch stands still: there is nothing to hear")
        return timing.sound(rows, 30), f"{called}.wav"
    found = bodies.made(watch)
    if ending == "csv":
        return listed(watch, found, scale), f"{called}-parts.csv"
    rows = chosen(found, only)
    if ending in ("dxf", "svg"):
        made = flat(rows, scale)
        return (drawn.dxf(made) if ending == "dxf" else drawn.svg(made)), f"{called}.{ending}"
    made = []
    for q in rows:
        mesh = np.asarray(bodies.mesh(q), float) * scale
        if not solids.closed(mesh):
            raise ValueError(f"the body of {q['title'].lower()} is not closed: change its sizes a little")
        made.append({"name": q["name"], "mesh": mesh, "places": [(drawn._spin(a), np.array([x, y, z]) * scale) for x, y, z, a in q["places"]]})
    if ending == "step":
        return drawn.step(made, called), f"{called}.step"
    from ..slicing import meshes
    out = [(q["name"] + (f"-x{len(q['places'])}" if len(q["places"]) > 1 else "") + ".stl", meshes.stl((q["mesh"] - [0, 0, q["mesh"][..., 2].min()]).astype(np.float32))) for q in made]
    if len(out) == 1:
        return out[0][1], f"{called}-{out[0][0]}"
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in out:
            z.writestr(name, data)
    return held.getvalue(), f"{called}-stl.zip"


def flat(rows: list[dict[str, Any]], scale: float) -> dict[str, Any]:
    """Each part from above, by its widest section, in a row beside each other."""
    made, x = [], 0.0
    for q in rows:
        layers = q["shape"]()
        shape = max((s for _, _, s in layers), key=lambda s: s.area)
        low, _, high, _ = shape.bounds
        made.append({"id": q["name"], "name": "", "rings": [(np.array(r.coords)[:-1] + [x - low, 0]) * scale for g in shapely.get_parts(shape) if g.geom_type == "Polygon" for r in (g.exterior, *g.interiors)]})
        x += high - low + 1
    return {"parts": made, "pitch": [], "left": []}


def listed(watch: Watch, found: dict[str, Any], scale: float = 1.0) -> bytes:
    out = io.StringIO()
    rows = csv.writer(out)
    rows.writerow(["part", "number", "material", "length mm", "width mm", "height mm", "teeth", "module mm", "remark"])
    for q in found["parts"]:
        if q.get("bought"):
            rows.writerow([q["title"], 1, MATTER["spring"], "", "", "", "", "", q["note"] + ": buy it"])
            continue
        layers = q["shape"]()
        box = shapely.union_all([s for _, _, s in layers]).bounds
        rows.writerow([q["title"], len(q["places"]), MATTER[q["metal"]], *(f"{v * scale:.3f}" for v in (box[2] - box[0], box[3] - box[1], layers[-1][1] - layers[0][0])), q.get("teeth", ""), f"{q['module'] * scale:.4f}" if "module" in q else "", ""])
    p = watch.p
    rows.writerow(["Hairspring", 1, SPRINGS[p["h_metal"]][0], "", "", "", "", "", f"{p['h_wide']:g} x {p['h_thick']:g} x {watch.length:.1f} mm, {watch.coils:.1f} coils: buy it"])
    return out.getvalue().encode("utf-8")


__all__ = ["MATTER", "WRITES", "chosen", "flat", "listed", "write"]
