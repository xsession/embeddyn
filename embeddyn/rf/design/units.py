"""Numbers as they are written on a schematic (``2.2n``, ``50``, ``0.8 mm``) and expressions of a design's variables."""
from __future__ import annotations

import ast
import math
import operator
import re
from typing import Any, Mapping

PREFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "meg": 1e6, "G": 1e9, "T": 1e12}
UNIT = r"(?:Hz|H|F|Ohm|ohm|Ω|V|A|W|m|s|S|deg|°|dBm|dB)"
NUMBER = re.compile(rf"\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*(?:(mm|mil|in)|(meg|[fpnuµμmkKMGT])?{UNIT}?)\s*")
LENGTH = {"mm": 1e-3, "mil": 25.4e-6, "in": 25.4e-3}
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow,
       ast.USub: operator.neg, ast.UAdd: operator.pos}
FUNCTIONS = {n: getattr(math, n) for n in ("sqrt", "exp", "log", "log10", "sin", "cos", "tan", "atan", "tanh")} | {"abs": abs, "min": min, "max": max}


def value(text: Any, variables: Mapping[str, float] | None = None) -> float:
    if isinstance(text, bool):
        raise ValueError(f"{text!r} is not a number")
    if isinstance(text, (int, float)):
        out = float(text)
    else:
        text = re.sub(r"^\s*(\d+)([pnuµkMGR])(\d+)\s*$", lambda m: f"{m[1]}.{m[3]}{m[2].replace('R', '')}", str(text))   # 4k7, 2p2, 0R5
        found = NUMBER.fullmatch(text)
        out = (float(found[1]) * (LENGTH[found[2]] if found[2] else PREFIX.get(found[3] or "", 1.0)) if found
               else _expression(text, variables or {}))
    if not math.isfinite(out):
        raise ValueError(f"{text!r} is not a finite number")
    return out


def _expression(text: str, variables: Mapping[str, float]) -> float:
    # 2.2n inside an expression: written out before Python reads it
    plain = re.sub(r"(?<![\w.])((?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)(mm|mil|[fpnuµμmkKMGT])(?![\w])",
                   lambda m: f"({m[1]}*{LENGTH.get(m[2], PREFIX.get(m[2], 1.0))!r})", text)
    if len(plain) > 500:
        raise ValueError("this expression is too long")

    def walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id == "pi":
                return math.pi
            if node.id in variables:
                return float(variables[node.id])
            raise ValueError(f"unknown variable {node.id!r} in {text!r}")
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            a, b = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Pow) and abs(b) > 100:
                raise ValueError(f"{text!r}: the power is too large")
            return OPS[type(node.op)](a, b)
        if isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
            return OPS[type(node.op)](walk(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS and not node.keywords:
            return float(FUNCTIONS[node.func.id](*(walk(a) for a in node.args)))
        raise ValueError(f"{text!r} is not a value")

    try:
        out = walk(ast.parse(plain.strip(), mode="eval"))
    except (SyntaxError, TypeError, ZeroDivisionError, OverflowError) as error:
        raise ValueError(f"{text!r} is not a value") from error
    if isinstance(out, complex):
        raise ValueError(f"{text!r} is not a real value")
    return out


def variables_of(raw: Mapping[str, Any] | None) -> dict[str, float]:
    """The variables of a design, which may use those before them."""
    out: dict[str, float] = {}
    for name, item in (raw or {}).items():
        if not str(name).isidentifier() or name in FUNCTIONS or name == "pi":
            raise ValueError(f"{name!r} cannot be a variable's name")
        out[name] = value(item.get("value") if isinstance(item, Mapping) else item, out)
    return out


def like(v: float, written: Any) -> str:
    """``v`` in the unit the old text had: a length in mm stays one."""
    for unit, factor in LENGTH.items():
        if re.fullmatch(rf"\s*[-+]?[\d.]+(?:[eE][-+]?\d+)?\s*{unit}\s*", str(written)):
            return f"{v / factor:.5g}{unit}"
    return engineering(v, 5)


def engineering(v: float, digits: int = 4) -> str:
    """``2.2e-9`` → ``2.2n``."""
    if v == 0 or not math.isfinite(v):
        return "0" if v == 0 else str(v)
    power = min(max(math.floor(math.log10(abs(v)) / 3) * 3, -15), 12)
    mantissa = float(f"{v / 10.0 ** power:.{digits}g}")
    if abs(mantissa) >= 1000 and power < 12:
        mantissa, power = mantissa / 1000, power + 3
    return f"{mantissa:g}" + {-15: "f", -12: "p", -9: "n", -6: "u", -3: "m", 0: "", 3: "k", 6: "M", 9: "G", 12: "T"}[power]
