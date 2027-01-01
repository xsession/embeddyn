"""Cards that find the right settings for a material, and the library where the found ones are kept."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from . import shapes
from . import text as writing

ASKS = {"power": ("Power", "%"), "speed": ("Speed", "mm/s"), "interval": ("Distance of rows", "mm"), "passes": ("Passes", "")}
_lock = threading.Lock()


def _steps(low: float, high: float, count: int, whole: bool) -> list[float]:
    made = [low + (high - low) * n / max(1, count - 1) for n in range(count)]
    return [float(round(v)) for v in made] if whole else [float(f"{v:.3g}") for v in made]


def card(mode: str = "fill", across: str = "speed", columns: int = 8, x0: float = 50, x1: float = 400, up: str = "power", rows: int = 8, y0: float = 10, y1: float = 80, size: float = 8.0, gap: float = 2.0,
         step: dict[str, Any] | None = None, label: dict[str, Any] | None = None, machine: dict[str, Any] | None = None) -> dict[str, Any]:
    """A drawing with one layer for each field: its columns differ in ``across``, its rows in ``up``."""
    if across == up or across not in ASKS or up not in ASKS:
        raise ValueError("columns and rows need two different settings: " + ", ".join(ASKS))
    columns, rows = int(columns), int(rows)
    if not (1 <= columns <= 20 and 1 <= rows <= 20):
        raise ValueError("1 to 20 columns and rows")
    if not (1 <= size <= 100 and 0.5 <= gap <= 50):
        raise ValueError("the fields are 1 to 100 mm, 0.5 to 50 mm apart")
    usual = {"mode": mode, "speed": 100.0, "power": 20.0, "passes": 1, "interval": 0.1, **(step or {})}
    layers, drawn = [], []
    xs, ys = _steps(x0, x1, columns, across == "passes"), _steps(y0, y1, rows, up == "passes")
    left, low = 14.0, 10.0
    for j, b in enumerate(ys):
        for i, a in enumerate(xs):
            own = {**usual, "mode": mode, across: a, up: b}
            own["passes"] = int(own["passes"])
            layers.append({"id": f"t{j}-{i}", "name": f"{ASKS[across][0]} {a:g}, {ASKS[up][0].lower()} {b:g}", "colour": "#000000", "output": True, "steps": [own]})
            drawn.append({"id": f"s{j}-{i}", "layer": f"t{j}-{i}", "m": [1, 0, 0, 1, left + i * (size + gap), low + j * (size + gap)], "paths": [shapes.rectangle(size, size)]})
    words = {"mode": "line", "speed": 60.0, "power": 20.0, **(label or {})}
    layers.append({"id": "text", "name": "Figures", "colour": "#0000ff", "output": True, "steps": [words]})

    def put(text: str, x: float, y: float, high: float, align: str, turned: bool = False) -> None:
        drawn.append({"id": f"w{len(drawn)}", "layer": "text", "m": [0, 1, -1, 0, x, y] if turned else [1, 0, 0, 1, x, y], "paths": writing.write(text, writing.LINE, high, align)["paths"]})
    high = min(2.2, size * 0.28)
    for i, a in enumerate(xs):
        put(f"{a:g}", left + i * (size + gap) + size / 2, low - 1.2 - high, high, "center")
    for j, b in enumerate(ys):
        put(f"{b:g}", left - 1.5, low + j * (size + gap) + (size - high) / 2, high, "right")
    wide, tall = columns * (size + gap) - gap, rows * (size + gap) - gap
    put(f"{ASKS[across][0]} {ASKS[across][1]}".strip(), left + wide / 2, 1.5, 2.5, "center")
    put(f"{ASKS[up][0]} {ASKS[up][1]}".strip(), 4.5, low + tall / 2, 2.5, "center", True)
    return {"schema": shapes.SCHEMA, "name": "Test card", "sheet": {"x": 0, "y": 0, "w": left + wide + 4, "h": low + tall + 4}, "machine": machine or {}, "layers": layers, "shapes": drawn}


def kerf(widths: int = 10, size: float = 10.0, step: dict[str, Any] | None = None, machine: dict[str, Any] | None = None) -> dict[str, Any]:
    """A row of squares in a frame: push them together, measure the free room, divide it by their number plus one. That is the cut width."""
    cut = {"mode": "line", **(step or {}), "kerf": 0.0}
    lines = [shapes.line([(n * size, 0), (n * size, size)]) for n in range(1, widths)]
    drawn = [{"id": "lines", "layer": "cut", "m": [1, 0, 0, 1, 10, 10], "paths": [*lines, shapes.rectangle(widths * size, size)]}, {"id": "frame", "layer": "cut", "m": [1, 0, 0, 1, 0, 0], "paths": [shapes.rectangle(widths * size + 20, size + 20, 3)]}]
    return {"schema": shapes.SCHEMA, "name": "Cut width card", "sheet": {"x": 0, "y": 0, "w": widths * size + 20, "h": size + 20}, "machine": machine or {}, "layers": [{"id": "cut", "name": "Cut", "colour": "#ff0000", "output": True, "steps": [cut]}], "shapes": drawn}


# -- the library: [{id, material, thickness, name, machine, steps, air}] in one file ----------------------------------------------------
def library(file: Path) -> list[dict[str, Any]]:
    try:
        held = json.loads(file.read_text("utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as error:
        raise ValueError(f"the library {file} cannot be read: {error}") from None
    return held.get("entries") or []


def keep(file: Path, entry: dict[str, Any] | None = None, gone: str = "") -> list[dict[str, Any]]:
    """Adds or changes one entry, or takes one away."""
    from . import plan
    with _lock:
        rows = library(file)
        if gone:
            rows = [q for q in rows if q.get("id") != gone]
        if entry is not None:
            if not str(entry.get("material") or "").strip():
                raise ValueError("which material?")
            plan.steps_of({"name": entry.get("name"), "steps": entry.get("steps")})
            made = {"id": entry.get("id") or f"m{max([0, *(int(q['id'][1:]) for q in rows if str(q.get('id'))[1:].isdigit())]) + 1}", "material": str(entry["material"]).strip(), "thickness": float(entry.get("thickness") or 0), "name": str(entry.get("name") or "Cut").strip(),
                    "machine": str(entry.get("machine") or ""), "steps": entry.get("steps"), "note": str(entry.get("note") or "")}
            rows = [q for q in rows if q.get("id") != made["id"]] + [made]
        rows.sort(key=lambda q: (q["material"].casefold(), q["thickness"], q["name"].casefold()))
        file.parent.mkdir(parents=True, exist_ok=True)
        draft = file.with_suffix(".new")
        draft.write_text(json.dumps({"schema": "embeddyn.laser-materials/1", "entries": rows}, indent=1, ensure_ascii=False), "utf-8")
        os.replace(draft, file)
        return rows
