"""What lets a part of the builders be large: parameters, formulas instead of numbers, and rows that stand for many.

A part document may have ``values: [{name, value, unit}]``. Every number of the part can then be a formula over them
(``mass * radius^2 / 2``). A row (a body, a heat path, a signal, a link) may have ``count: 8``: it stands for eight, called
``fin_1`` … ``fin_8``, and in its own formulas ``i`` is 1 … 8 and ``n`` is 8. What joins rows that stand for many:

* one with many          each of the many is joined to the one,
* many with as many      the first to the first, the second to the second, …
* many with itself       each to the next one: a chain; with ``ring`` the last to the first as well.

:func:`plain` writes all of that out, so that what follows (partkinds.py) sees numbers and single rows only.
"""
from __future__ import annotations

import ast
import copy
import math
import operator
import re
from typing import Any, Callable

from . import builder
from .builder import BuilderError

MOST = 400                                               # rows of one kind, written out
_FUNCTIONS: dict[str, Callable[..., float]] = {
    "min": min, "max": max, "abs": abs, "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin,
    "acos": math.acos, "atan": math.atan, "atan2": math.atan2, "exp": math.exp, "log": math.log, "floor": math.floor, "ceil": math.ceil,
    "round": round, "radians": math.radians, "degrees": math.degrees, "mod": math.fmod}
_CONSTANTS = {"pi": math.pi, "g0": 9.80665}
_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Mod: operator.mod,
              ast.FloorDiv: operator.floordiv, ast.Pow: operator.pow}
_COMPARE = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}
TAKEN = {*_FUNCTIONS, *_CONSTANTS, *builder.MATH_FUNCTIONS, *builder.EXTRA_FUNCTIONS, *builder.CONSTANTS, "i", "n", "t"}


def evaluate(text: Any, names: dict[str, float], what: str = "a value") -> float:
    """The value of a number or a formula; ``^`` is a power. Raises BuilderError in words."""
    if isinstance(text, bool) or text is None or (isinstance(text, str) and not text.strip()):
        raise BuilderError(f"{what} needs a number")
    if isinstance(text, (int, float)):
        value = float(text)
        if not math.isfinite(value):
            raise BuilderError(f"{what} needs a number")
        return value
    source = str(text).strip()
    try:
        tree = ast.parse(source.replace("^", "**"), mode="eval")
    except (SyntaxError, ValueError):
        raise BuilderError(f"{what}: {source!r} cannot be read as a formula") from None

    def walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in names:
                return names[node.id]
            if node.id in _CONSTANTS:
                return _CONSTANTS[node.id]
            raise BuilderError(f"{what}: there is no parameter {node.id}")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return -walk(node.operand) if isinstance(node.op, ast.USub) else walk(node.operand)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
            return float(_OPERATORS[type(node.op)](walk(node.left), walk(node.right)))
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _COMPARE:
            return 1.0 if _COMPARE[type(node.ops[0])](walk(node.left), walk(node.comparators[0])) else 0.0
        if isinstance(node, ast.IfExp):
            return walk(node.body) if walk(node.test) else walk(node.orelse)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            if node.func.id not in _FUNCTIONS:
                raise BuilderError(f"{what}: there is no function {node.func.id}")
            return float(_FUNCTIONS[node.func.id](*(walk(a) for a in node.args)))
        raise BuilderError(f"{what}: {source!r} is not a formula of numbers and parameters")

    try:
        value = walk(tree)
    except (ArithmeticError, ValueError, TypeError) as error:
        raise BuilderError(f"{what}: {source!r} has no value ({error})") from None
    if isinstance(value, complex) or not math.isfinite(value):
        raise BuilderError(f"{what}: {source!r} has no value")
    return value


def values(doc: dict[str, Any], given: dict[str, float] | None = None) -> dict[str, float]:
    """The parameters of a part by name; one may be a formula over the others, in any order. ``given`` replaces some."""
    rows = {}
    for row in doc.get("values") or []:
        name = builder._identifier(row.get("name"), "a parameter's name")
        if name in TAKEN:
            raise BuilderError(f"a parameter cannot be called {name}: that name has a meaning in formulas")
        if name in rows:
            raise BuilderError(f"two parameters are called {name}")
        rows[name] = row.get("value")
    for name in given or {}:
        if name not in rows:
            raise BuilderError(f"there is no parameter {name} (there are: {', '.join(rows) or 'none'})")
    out: dict[str, float] = {k: float(v) for k, v in (given or {}).items()}
    left = [name for name in rows if name not in out]
    while left:
        waiting, wrong = [], None
        for name in left:
            used = {n for n in re.findall(r"[A-Za-z_]\w*", str(rows[name]))} & set(rows)
            if used - set(out):
                waiting.append(name)
                continue
            out[name] = evaluate(rows[name], out, f"the parameter {name}")
        if len(waiting) == len(left):
            wrong = ", ".join(waiting)
            raise BuilderError(f"parameters that depend on each other: {wrong}")
        left = waiting
    return out


def count_of(row: dict[str, Any], names: dict[str, float], what: str) -> int:
    raw = row.get("count")
    if raw in (None, "", 1):
        return 1
    value = evaluate(raw, names, f"how many of {what}")
    if value != int(value) or not 1 <= value <= MOST:
        raise BuilderError(f"how many of {what}: {value:g} is not a whole number from 1 to {MOST}")
    return int(value)


#: what is text or a tick in the rows, never a formula
TEXTS = {"name", "a", "b", "kind", "unit", "shape", "count", "points", "formula", "id", "color", "axis", "joint", "drive", "parent", "side",
         "pin", "part", "size", "at", "turn", "of", "what", "label"}


def _solved(row: dict[str, Any], names: dict[str, float], what: str) -> dict[str, Any]:
    out = {}
    for key, value in row.items():
        if key not in TEXTS and isinstance(value, str) and value.strip():
            value = evaluate(value, names, f"{what}, {key.replace('_', ' ')}")
        out[key] = value
    return out


def spread(rows: list[dict[str, Any]], names: dict[str, float], what: str) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Named rows written out: the rows, and for each name what it stands for."""
    out, stands = [], {}
    for row in rows:
        name = str(row.get("name") or "")
        many = count_of(row, names, name or what)
        repeated = row.get("count") not in (None, "", 1)
        stands[name] = [f"{name}_{k}" for k in range(1, many + 1)] if repeated else [name]
        for k, one in enumerate(stands[name], 1):
            out.append({**_solved(row, {**names, "i": float(k), "n": float(many)}, one), "name": one, "count": None, "_i": k, "_n": many, "_of": name})
        if len(out) > MOST:
            raise BuilderError(f"more than {MOST} {what}")
    return out, stands


def join(row: dict[str, Any], stands: dict[str, list[str]], what: str) -> list[tuple[str, str]]:
    """The pairs that one joining row stands for."""
    a, b = str(row.get("a")), str(row.get("b"))
    left, right = stands.get(a, [a]), stands.get(b, [b])
    if a == b and len(left) > 1:
        return [*zip(left, left[1:]), *([(left[-1], left[0])] if row.get("ring") and len(left) > 2 else [])]
    if len(left) > 1 and len(right) > 1:
        if len(left) != len(right):
            raise BuilderError(f"{what} joins {len(left)} {a} with {len(right)} {b}: they must be as many, or one of them single")
        return list(zip(left, right))
    return [(x, y) for x in left for y in right]


def plain(doc: dict[str, Any], given: dict[str, float] | None = None) -> dict[str, Any]:
    """A thermal, mechanical or environment part with its formulas worked out and its repeated rows written out."""
    names = values(doc, given)
    out = copy.deepcopy(doc)
    out["_values"] = names
    for key in ("ambient",):
        if isinstance(out.get(key), str) and out[key].strip():
            out[key] = evaluate(out[key], names, "the surroundings' temperature")
    stands: dict[str, list[str]] = {}
    if doc.get("bodies") is not None:
        out["bodies"], stands = spread(list(doc["bodies"] or []), names, "bodies")
    if doc.get("signals") is not None:
        out["signals"], _ = spread(list(doc["signals"] or []), names, "signals")
    for key, what in (("paths", "heat path"), ("couplings", "coupling")):
        if doc.get(key) is None:
            continue
        rows = []
        for number, row in enumerate(doc[key] or [], 1):
            pairs = join(row, stands, f"{what} {number}")
            for k, (a, b) in enumerate(pairs, 1):
                rows.append({**_solved(row, {**names, "i": float(k), "n": float(len(pairs))}, f"{what} {number}"), "a": a, "b": b})
        if len(rows) > 2 * MOST:
            raise BuilderError(f"more than {2 * MOST} {what}s")
        out[key] = rows
    return out


def in_text(text: str, names: dict[str, float], what: str) -> str:
    """``{formula}`` in a text (a circuit's script or value) worked out."""
    return re.sub(r"\{([^{}]+)\}", lambda m: f"{evaluate(m.group(1), names, what):.9g}", text)
