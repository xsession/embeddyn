"""Rules the user writes: what may, must and must not be connected, and how much room things need. Data, never code.

Every pattern is a comma separated list with * and ?; upper and lower case are alike. A pin is ``node.port``; a signal
name fits as well, because a wire is often known by it. A part on a board is ``board/part``, or just ``part``."""
from __future__ import annotations

import math
import re
from typing import Any, Iterator

from . import Context, Param, found, severity, value_of
from .logic import boards, links, match, pin, port_of
from .physical import assembly, checked_boards, parts_of, worst

TYPES: dict[str, dict[str, Any]] = {}
_ID = re.compile(r"^[A-Za-z][\w.\-]{0,63}$")
Found = Iterator[dict[str, Any]]


def kind(name: str, title: str, *params: Param, needs: tuple[str, ...] = ()):
    def add(check):
        TYPES[name] = {"title": title, "params": params, "needs": needs, "check": check}
        return check
    return add


def describe() -> list[dict[str, Any]]:
    return [{"id": name, "title": t["title"], "needs": list(t["needs"]),
             "params": [{"name": p.name, "default": p.default, "title": p.title, "hint": p.hint} for p in t["params"]]} for name, t in TYPES.items()]


def clean(raw: Any, where: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"{where}: a mapping with id and type")
    name, what = str(raw.get("id") or ""), TYPES.get(str(raw.get("type") or ""))
    where = f"{where} ({name})" if name else where
    from . import RULES
    if not _ID.match(name) or name in RULES:
        raise ValueError(f"{where}: its id is letters, digits, . _ and -, starts with a letter and is not a built-in rule's")
    if what is None:
        raise ValueError(f"{where}: type is one of {', '.join(TYPES)}, not {raw.get('type')!r}")
    out = {"id": name, "type": raw["type"], "title": str(raw.get("title") or name), "severity": severity(raw.get("severity", "warning"), where)}
    for key, value in raw.items():
        if key in ("id", "type", "title", "severity"):
            continue
        param = next((p for p in what["params"] if p.name == key), None)
        if param is None:
            raise ValueError(f"{where}: a {raw['type']} rule has no {key!r}")
        if value in ("", None):
            continue
        if param.default is None:                           # an optional number, which may be negative
            try:
                out[key] = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"{where}: {key} is a number, not {value!r}") from None
            if not math.isfinite(out[key]):
                raise ValueError(f"{where}: {key} is a finite number")
        else:
            out[key] = value_of(param, value, where)
    missing = [k for k in what["needs"] if out.get(k) in (None, "")]
    if missing:
        raise ValueError(f"{where}: {', '.join(missing)} is missing")
    if raw["type"] == "name":
        try:
            re.compile(out["pattern"])
        except re.error as error:
            raise ValueError(f"{where}: pattern: {error}") from None
    if raw["type"] in {"range", "count"} and "minimum" not in out and "maximum" not in out:
        raise ValueError(f"{where}: give a minimum, a maximum or both")
    return out


def check(c: Context, item: dict[str, Any]) -> list[dict[str, Any]]:
    what = TYPES[item["type"]]
    return list(what["check"](c, {**{p.name: p.default for p in what["params"]}, **item}))


FROM = Param("from", "", "From", "pins or signals, e.g. *.console, mcu*.pwm*")
TO = Param("to", "*", "To", "pins or signals")


def _is(c: Context, link: dict[str, Any], side: str, patterns: str) -> bool:
    end = link["a"] if side == "a" else link["b"]
    signal = str(port_of(c, end).get("signal") or "")
    return match(pin(end.get("node"), end.get("port")), patterns) or bool(signal and match(signal, patterns))


def _joined(c: Context, one: str, two: str) -> Iterator[tuple[dict[str, Any], str]]:
    """The wires between the two sets, either way round, with the side ``one`` is on."""
    for link in links(c):
        for side, other in (("a", "b"), ("b", "a")):
            if _is(c, link, side, one) and _is(c, link, other, two):
                yield link, side
                break


@kind("forbid", "Must not be connected", FROM, TO, needs=("from",))
def _forbid(c: Context, use: dict[str, Any]) -> Found:
    for link, _ in _joined(c, use["from"], use["to"]):
        yield found(f"{use['title']}: {link['from']} is wired to {link['to']}", link["from"], link["to"], wire=link["wire"], node=link["b"].get("node", ""))


def _pins(c: Context, patterns: str) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    return [(pin(n["id"], p.get("name")), n, p) for n in c.nodes if n.get("kind") not in {"instrument", "scene"} for p in n.get("ports") or []
            if match(pin(n["id"], p.get("name")), patterns) or (p.get("signal") and match(str(p["signal"]), patterns))]


@kind("require", "Must be connected", Param("from", "", "Every", "pins or signals that need a wire"), TO, needs=("from",))
def _require(c: Context, use: dict[str, Any]) -> Found:
    good = {link["from"] if side == "a" else link["to"] for link, side in _joined(c, use["from"], use["to"])}
    pins = _pins(c, use["from"])
    if not pins:
        c.note(f"own rule {use['id']}: nothing in the project fits {use['from']}")
    for name, node, _ in pins:
        if name not in good:
            yield found(f"{use['title']}: {name} is not wired" + ("" if use["to"] == "*" else f" to {use['to']}"), name, node=node["id"])


@kind("count", "Number of wires on a pin", FROM, Param("minimum", None, "At least"), Param("maximum", None, "At most"), needs=("from",))
def _count(c: Context, use: dict[str, Any]) -> Found:
    for name, node, _ in _pins(c, use["from"]):
        n = sum(1 for link in links(c) if name in (link["from"], link["to"]))
        if (use["minimum"] is not None and n < use["minimum"]) or (use["maximum"] is not None and n > use["maximum"]):
            yield found(f"{use['title']}: {name} has {n} wire{'' if n == 1 else 's'}", name, node=node["id"], measured=n)


@kind("range", "Range of a signal", Param("signal", "", "Signals"), Param("minimum", None, "Not below"), Param("maximum", None, "Not above"), needs=("signal",))
def _range(c: Context, use: dict[str, Any]) -> Found:
    for name, spec in (c.graph.get("signals") or {}).items():
        if not match(name, use["signal"]):
            continue
        spec = spec if isinstance(spec, dict) else {"initial": spec}
        for key, side in (("minimum", "minimum"), ("initial", "minimum"), ("initial", "maximum"), ("maximum", "maximum")):
            value, limit = spec.get(key), use[side]
            if value is not None and limit is not None and (float(value) < limit if side == "minimum" else float(value) > limit):
                yield found(f"{use['title']}: {name} has {key} {float(value):g}, {'at least' if side == 'minimum' else 'at most'} {limit:g} wanted", name, key, side, signal=name)


@kind("name", "Naming", Param("of", "signal", "Of", "signal or node"), Param("pattern", "", "Regular expression", "e.g. [a-z][a-z0-9_.]*"), Param("except", "", "Except"), needs=("pattern",))
def _name(c: Context, use: dict[str, Any]) -> Found:
    if use["of"] not in {"signal", "node"}:
        raise ValueError("a name rule is of signal or node")
    for name in (c.graph.get("signals") or {}) if use["of"] == "signal" else [n["id"] for n in c.nodes]:
        if not re.fullmatch(use["pattern"], name) and not match(name, use["except"]):
            yield found(f"{use['title']}: {name} does not fit {use['pattern']}", name, node=name if use["of"] == "node" else "")


def _things(c: Context, patterns: str) -> list[dict[str, Any]]:
    """Parts on own boards and bodies of the assembly that fit, each with the space it is in."""
    out = []
    for row in checked_boards(c):
        out += [{"space": row["board"].id, "name": p["name"], "node": row["node"], "solids": p["solids"]} for p in parts_of(c, row)
                if p["on"] and (match(p["name"], patterns) or match(f"{row['board'].id}/{p['name']}", patterns))]
    out += [{"space": "assembly", "name": name, "node": b["node"], "solids": b["solids"]} for name, b in assembly(c).items() if match(name, patterns)]
    return out


@kind("clearance", "Distance between things", Param("a", "", "Between", "parts or bodies"), Param("b", "*", "And"), Param("minimum_mm", 2.0, "At least (mm)"), needs=("a",))
def _clear(c: Context, use: dict[str, Any]) -> Found:
    done = set()
    for one in _things(c, use["a"]):
        for two in _things(c, use["b"]):
            pair = (one["space"], *sorted((one["name"], two["name"])))
            if one["space"] != two["space"] or one["name"] == two["name"] or pair in done:
                continue
            done.add(pair)
            deep, gap = worst(one["solids"], two["solids"], use["minimum_mm"])
            if deep or gap < use["minimum_mm"] - 1e-6:
                yield found(f"{use['title']}: {one['name']} and {two['name']} " + (f"overlap by {deep:.2f} mm" if deep else f"are {gap:.2f} mm apart") + f", {use['minimum_mm']:g} mm wanted",
                            *pair, node=one["node"], part=one["name"], other=two["name"], measured=round(-deep if deep else gap, 3), limit=use["minimum_mm"])


@kind("keepout", "Area kept free on a board", Param("board", "", "Board", "its id"), Param("x", 0.0, "Left (mm)"), Param("y", 0.0, "Top (mm)"), Param("width", 10.0, "Width (mm)"),
      Param("height", 10.0, "Height (mm)"), Param("except", "", "Except", "parts that may be there"), Param("above_mm", 0.0, "Only above (mm)", "lower parts may be there"), needs=("board",))
def _keepout(c: Context, use: dict[str, Any]) -> Found:
    from ..boardkit.solid import THICK
    from .solids import box
    rows = [row for row in checked_boards(c) if match(row["board"].id, use["board"])]
    if not rows:
        c.note(f"own rule {use['id']}: no board of the project fits {use['board']}")
    for row in rows:
        w, h = (float(v) for v in row["board"].panel["board"])
        area = box("area", (use["width"], use["height"], 1000.0), (use["x"] + use["width"] / 2 - w / 2, h / 2 - use["y"] - use["height"] / 2, THICK + use["above_mm"]))
        for part in parts_of(c, row):
            if not match(part["name"], use["except"]) and worst([area], part["solids"], 0.0)[0] > 0.01:
                yield found(f"{use['title']}: {row['board'].name}: {part['name']} is in it", row["board"].id, part["name"], node=row["node"], part=part["name"])


@kind("height", "Height of parts", Param("parts", "*", "Parts"), Param("maximum_mm", 10.0, "At most (mm over the board)"), needs=("parts",))
def _tall(c: Context, use: dict[str, Any]) -> Found:
    from ..boardkit.solid import THICK
    for row in checked_boards(c):
        for part in parts_of(c, row):
            tall = max(float(s.high[2]) for s in part["solids"]) - THICK
            if part["on"] and (match(part["name"], use["parts"]) or match(f"{row['board'].id}/{part['name']}", use["parts"])) and tall > use["maximum_mm"] + 1e-6:
                yield found(f"{use['title']}: {part['name']} is {tall:.1f} mm high, {use['maximum_mm']:g} mm allowed", row["board"].id, part["name"], node=row["node"], part=part["name"], measured=round(tall, 2))


__all__ = ["TYPES", "check", "clean", "describe", "boards"]
