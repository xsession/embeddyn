"""An instrument of one's own on the server: is its panel whole, and which pins has it.

The panel is described in static/panelmodel.js, which also reads its formulas and measures the run where it is drawn. Here
only what a project or a library part must not get wrong is checked: names, references, places and the kinds of things."""
from __future__ import annotations

import math
import re
from typing import Any

PART = "instrument_panel"
MANY = {"trace": 8, "value": 1, "gauge": 1, "bar": 1, "lamp": 1, "leds": 16, "logic": 8, "xy": 2, "spectrum": 4, "table": 16, "text": 0}   # signals each display takes
CHANNELS, MATH, WIDGETS, CELLS = 16, 16, 40, 48
_NAME = re.compile(r"^[A-Za-z_]\w*$")
_NUMBERS = ("low", "high", "min", "max", "level", "top", "digits", "gain", "offset", "hz", "across")      # a number, or empty: not set
STARTER: dict[str, Any] = {                              # what the library's "Own instrument" is before it is edited
    "window": 0.5, "mode": "roll", "cols": 12, "rows": 8, "math": [],
    "channels": [{"name": "A", "label": "", "unit": "", "gain": 1, "offset": 0, "color": "#ffd60a", "wave": "sine", "low": -1, "high": 1, "hz": ""},
                 {"name": "B", "label": "", "unit": "", "gain": 1, "offset": 0, "color": "#3fd0ff", "wave": "square", "low": 0, "high": 1, "hz": ""}],
    "widgets": [
        {"id": "trace1", "type": "trace", "title": "", "of": ["A", "B"], "layout": "overlay", "low": "", "high": "", "trigger": "", "level": 0, "edge": "rise",
         "x": 0, "y": 0, "w": 9, "h": 8},
        {"id": "value1", "type": "value", "title": "", "of": ["A"], "show": "value", "digits": "", "min": "", "max": "", "x": 9, "y": 0, "w": 3, "h": 4},
        {"id": "value2", "type": "value", "title": "", "of": ["B"], "show": "value", "digits": "", "min": "", "max": "", "x": 9, "y": 4, "w": 3, "h": 4}]}

_COLORS = ("#ffd60a", "#3fd0ff", "#ff6bd6", "#6bff8b", "#ff9f43", "#a29bfe", "#ff5c5c", "#e0e0e0")
LEDS: dict[str, Any] = {                                 # the library's "LED array": the template `leds` of static/panelmodel.js
    "window": 2, "mode": "roll", "cols": 12, "rows": 8, "math": [],
    "channels": [{"name": name, "label": f"LED {k + 1}", "unit": "", "gain": 1, "offset": 0, "color": _COLORS[k], "wave": "square", "low": 0, "high": 1, "hz": k + 1}
                 for k, name in enumerate("ABCDEFGH")],
    "widgets": [{"id": "leds1", "type": "leds", "title": "", "of": list("ABCDEFGH"), "level": 0.5, "plot": True, "across": 1, "x": 0, "y": 0, "w": 12, "h": 8}]}


def pins(model: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"name": str(c["name"]), "direction": "in", "unit": str(c.get("unit") or "")} for c in model.get("channels") or []]


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check(model: Any) -> list[str]:
    """What is wrong with it, in words; nothing: it can be drawn."""
    if not isinstance(model, dict) or not all(isinstance(model.get(k) or [], list) for k in ("channels", "math", "widgets")):
        return ["the instrument has no panel"]
    channels, formulas, widgets = (list(model.get(k) or []) for k in ("channels", "math", "widgets"))
    if not all(isinstance(item, dict) for item in [*channels, *formulas, *widgets]):
        return ["the instrument's panel is damaged"]
    out = []
    if model.get("window") != "all" and not (_number(model.get("window")) and model["window"] > 0):
        out.append("the time shown must be above 0")
    cols, rows = model.get("cols"), model.get("rows")
    if not (_whole(cols) and _whole(rows) and 1 <= cols <= CELLS and 1 <= rows <= CELLS):
        return [*out, f"the panel's grid has 1 to {CELLS} columns and rows"]
    if not channels:
        out.append("the instrument has no channel yet: add one")
    if not widgets:
        out.append("the panel is empty: add a display")
    for items, most, what in ((channels, CHANNELS, "channels"), (formulas, MATH, "calculated channels"), (widgets, WIDGETS, "displays")):
        if len(items) > most:
            out.append(f"the instrument has {len(items)} {what}; {most} are the most")
    names: set[str] = set()
    for item in [*channels, *formulas]:
        name = str(item.get("name") or "")
        if not _NAME.match(name):
            out.append(f"{name or 'a name that is empty'}: a name begins with a letter and has letters, digits and _ only")
        elif name in names:
            out.append(f"there are two channels called {name}")
        names.add(name)
    for item in formulas:
        if not str(item.get("formula") or "").strip():
            out.append(f"{item.get('name')}: the formula is missing")
    for item in [*channels, *widgets]:
        for key in _NUMBERS:
            if item.get(key) not in (None, "") and not _number(item[key]):
                out.append(f"{item.get('name') or item.get('title') or item.get('id')}: {key} is not a number")
    ids: set[str] = set()
    for w in widgets:
        kind, title, of = w.get("type"), w.get("title") or w.get("type"), w.get("of") or []
        if kind not in MANY:
            out.append(f"there is no display {kind!r}")
            continue
        if not w.get("id") or w["id"] in ids:
            out.append(f"{title}: two displays have the same id")
        ids.add(w.get("id"))
        if not isinstance(of, list) or len(of) > MANY[kind]:
            out.append(f"{title}: it shows {MANY[kind]} signals at the most")
            continue
        out += [f"{title} shows {n}, which is not there" for n in [*of, *filter(None, [w.get("trigger")])] if n not in names]
        if not all(_whole(w.get(k)) for k in "xywh") or w["x"] < 0 or w["y"] < 0 or w["w"] < 1 or w["h"] < 1 or w["x"] + w["w"] > cols or w["y"] + w["h"] > rows:
            out.append(f"{title}: it is not on the panel")
    return out
