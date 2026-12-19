"""System files: a machine as a tree of blocks, compiled to one flat project (docs/SYSTEM_WORKBENCH.md, step P1).

A *system file* has a ``system:`` key. It is an ordinary project (``instances``, ``signals``, ``couplings``,
``metrics``, ``scheduler``, ``verification``, ``faults``, … all work as before) that can also *contain blocks*:

.. code-block:: yaml

    system: ct-demo
    params: {sensors: 6}
    use:                                  # shorthand for contains: {rotation: {use: blocks/axis.yaml}}
      rotation: blocks/axis.yaml
    contains:
      tilt: {use: blocks/axis.yaml, with: {sensors: "${sensors}", unit: deg}}
      ring: {use: blocks/ring.yaml, repeat: 4}           # ring0 … ring3
    connect:
      - [rotation.position, tilt.feedback]               # port to port: one signal from then on
      - [rotation.can, /motion_can]                      # a port to a name of the whole system

A *block file* has a ``block:`` key and the same sections, plus ``params`` (defaults) and ``ports`` (the names
other blocks may connect to). Everything a block names is **local**: when the block is used as element ``rotation``

* its instance ``master`` becomes ``rotation_master`` (instance names stay flat, as Renode and the GUI need);
* its signals and event topics (``target``, ``can.tx``) become ``rotation.target`` and ``rotation.can.tx`` — in
  ``signals``, in the ``inputs``/``outputs``/``events``/``subscribe`` of each instance, in ``couplings`` and in
  ``metrics``. A name written ``/like_this`` is global and is not prefixed.

``${expression}`` in any string is worked out from the block's params, the ``with:`` values and the repeat index
(``i`` unless ``repeat: {count: 4, var: n, start: 1}``). A string that is only ``${…}`` keeps the value's type, so
``nodes: "${list(range(2, 3 + sensors))}"`` is a list. ``${node:03d}`` formats. Only arithmetic, comparisons,
``range``, ``list``, ``len``, ``min``, ``max``, ``abs``, ``round``, ``int``, ``float``, ``str`` are allowed.

``flatten`` returns the flat schema-2 project; ``metadata.system`` keeps where every instance came from (its
element path), so the Lab can show the tree. Nothing else in embeddyn needs to know about blocks.
"""
from __future__ import annotations

import ast
import copy
import operator
import re
from pathlib import Path
from typing import Any, Callable

import yaml

__all__ = ["SystemError_", "is_system", "flatten", "load_flat", "tree"]

#: sections of an instance's ``options`` whose values are signal or topic names
NAME_SECTIONS = ("inputs", "outputs", "events", "subscribe")
#: top-level sections of a system file copied to the flat project as they are (written with global names)
ROOT_PASSTHROUGH = ("step_seconds", "duration_seconds", "scheduler", "parameters", "components", "verification",
                    "faults", "media", "cluster", "simulators")
INSTANCE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
ELEMENT_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
TEMPLATE = re.compile(r"\$\{([^{}]+)\}")
MAX_ELEMENTS = 100_000


class SystemError_(ValueError):
    """A system or block file that cannot be compiled (the message names the file and the element)."""


def is_system(raw: Any) -> bool:
    return isinstance(raw, dict) and "system" in raw


def load_flat(path: Path) -> dict[str, Any]:
    """The flat project of a system file (or the file itself when it is already flat)."""
    path = Path(path).resolve()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return flatten(raw, path) if is_system(raw) else raw


# -- expressions ---------------------------------------------------------------------------------------------------
_BINARY: dict[type, Callable[[Any, Any], Any]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_COMPARE: dict[type, Callable[[Any, Any], bool]] = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Gt: operator.gt, ast.GtE: operator.ge,
}
_FUNCTIONS: dict[str, Callable[..., Any]] = {
    "range": range, "list": list, "len": len, "min": min, "max": max, "abs": abs, "round": round,
    "int": int, "float": float, "str": str,
}


def _evaluate(expression: str, scope: dict[str, Any], where: str) -> Any:
    try:
        tree_ = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as error:
        raise SystemError_(f"{where}: cannot read ${{{expression}}}: {error.msg}") from None

    def walk(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, str, bool)):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in scope:
                return scope[node.id]
            if node.id in {"True", "False"}:
                return node.id == "True"
            raise SystemError_(f"{where}: ${{{expression}}} uses {node.id!r}, which is not a param here "
                               f"(known: {', '.join(sorted(scope)) or 'none'})")
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            value = _BINARY[type(node.op)](walk(node.left), walk(node.right))
            if isinstance(value, (int, float)) and abs(value) > 1e15:
                raise SystemError_(f"{where}: ${{{expression}}} is too large")
            return value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd, ast.Not)):
            value = walk(node.operand)
            return -value if isinstance(node.op, ast.USub) else (+value if isinstance(node.op, ast.UAdd) else not value)
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _COMPARE:
            return _COMPARE[type(node.ops[0])](walk(node.left), walk(node.comparators[0]))
        if isinstance(node, ast.IfExp):
            return walk(node.body) if walk(node.test) else walk(node.orelse)
        if isinstance(node, (ast.List, ast.Tuple)):
            return [walk(item) for item in node.elts]
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS
                and not node.keywords):
            args = [walk(arg) for arg in node.args]
            if node.func.id == "range" and len(range(*args)) > MAX_ELEMENTS:
                raise SystemError_(f"{where}: ${{{expression}}} is too long a range")
            result = _FUNCTIONS[node.func.id](*args)
            return list(result) if isinstance(result, range) else result
        raise SystemError_(f"{where}: ${{{expression}}} is not allowed in a system file "
                           "(arithmetic, comparisons, conditionals and range/list/len/min/max/abs/round/int/float/str)")

    return walk(tree_)


def _expand(value: Any, scope: dict[str, Any], where: str) -> Any:
    """``${…}`` worked out in every string of ``value`` (keys included)."""
    if isinstance(value, str):
        whole = TEMPLATE.fullmatch(value.strip())
        if whole and ":" not in whole.group(1).replace("::", ""):
            return _evaluate(whole.group(1), scope, where)

        def one(match: re.Match[str]) -> str:
            body = match.group(1)
            expression, _, spec = body.rpartition(":") if re.search(r":[<>^=+\- #0-9,._%a-zA-Z]*$", body) else (body, "", "")
            result = _evaluate(expression or body, scope, where)
            try:
                return format(result, spec) if spec else str(result)
            except (TypeError, ValueError) as error:
                raise SystemError_(f"{where}: cannot format ${{{body}}}: {error}") from None

        return TEMPLATE.sub(one, value)
    if isinstance(value, dict):
        return {_expand(k, scope, where) if isinstance(k, str) else k: _expand(v, scope, where) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(item, scope, where) for item in value]
    return value


# -- compiling -------------------------------------------------------------------------------------------------------
class _Compiler:
    def __init__(self) -> None:
        self.instances: dict[str, Any] = {}
        self.signals: dict[str, Any] = {}
        self.couplings: list[dict[str, Any]] = []
        self.metrics: dict[str, Any] = {}
        self.elements: dict[str, dict[str, Any]] = {}     # element path -> {block, file, instances, ports}
        self.origin: dict[str, str] = {}                   # flat instance name -> element path
        self.signal_origin: dict[str, str] = {}
        self.links: list[tuple[str, str, str]] = []        # (name, name, where) from connect:
        self.files: set[str] = set()
        self.count = 0

    # names ------------------------------------------------------------------------------------------------------
    @staticmethod
    def name(local: Any, prefix: str) -> str:
        text = str(local)
        if text.startswith("/"):
            return text[1:]
        return f"{prefix}.{text}" if prefix else text

    @staticmethod
    def instance_name(local: str, path: list[str], where: str) -> str:
        flat = "_".join([*path, local])
        if not INSTANCE_NAME.match(flat):
            raise SystemError_(f"{where}: instance {local!r} becomes {flat!r}, which is not a valid instance name "
                               "(letters, digits, _ and -, at most 64 characters): use shorter element names")
        return flat

    # one block --------------------------------------------------------------------------------------------------
    def block(self, raw: dict[str, Any], file: Path, path: list[str], given: dict[str, Any],
              stack: tuple[str, ...], index: dict[str, Any] | None = None) -> dict[str, str]:
        """Compile one block (or the system itself, path == []); returns its ports as global names."""
        where = f"{file.name}" + (f" (element {'.'.join(path)})" if path else "")
        self.count += 1
        if self.count > MAX_ELEMENTS:
            raise SystemError_(f"{where}: more than {MAX_ELEMENTS} elements")
        defaults = raw.get("params") or {}
        if not isinstance(defaults, dict):
            raise SystemError_(f"{where}: params must be a mapping")
        unknown = sorted(set(given) - set(defaults)) if path else []
        if unknown:
            raise SystemError_(f"{where}: with: sets {', '.join(unknown)}, which the block does not declare in params "
                               f"(it has: {', '.join(sorted(defaults)) or 'none'})")
        scope: dict[str, Any] = dict(index or {})          # the repeat index of this element, if any
        for key, value in defaults.items():
            scope[key] = _expand(value, scope, where)
        scope.update(given)
        prefix = ".".join(path)
        self.elements[prefix] = {}                          # its place in file order (filled in below)

        for local, spec in (_expand(raw.get("signals") or {}, scope, where)).items():
            name = self.name(local, prefix)
            if name in self.signals:
                raise SystemError_(f"{where}: signal {name} is also declared by {self.signal_origin[name] or 'the system'}")
            self.signals[name] = spec
            self.signal_origin[name] = prefix

        own: list[str] = []
        for local, spec in (raw.get("instances") or {}).items():
            spec = dict(spec or {})
            repeat = spec.pop("repeat", None)
            for index_scope in self.repeat(repeat, scope, f"{where}, instance {local}"):
                inner = {**scope, **index_scope}
                key = _expand(local, inner, where)
                if repeat is not None and key == local and not TEMPLATE.search(str(local)):
                    key = f"{local}{next(iter(index_scope.values()))}"
                flat = self.instance_name(str(key), path, where)
                if flat in self.instances:
                    raise SystemError_(f"{where}: instance {flat} is also made by {self.origin[flat] or 'the system'}")
                body = _expand(spec, inner, f"{where}, instance {key}")
                for local_signal, signal_spec in (body.pop("signals", None) or {}).items():
                    name = self.name(local_signal, prefix)
                    if name in self.signals:
                        raise SystemError_(f"{where}: signal {name} is declared twice")
                    self.signals[name] = signal_spec
                    self.signal_origin[name] = prefix
                options = dict(body.get("options") or {})
                for section in NAME_SECTIONS:
                    if isinstance(options.get(section), dict):
                        options[section] = {port: self.name(target, prefix) if isinstance(target, str) else target
                                            for port, target in options[section].items()}
                if options:
                    body["options"] = options
                self.instances[flat] = body
                self.origin[flat] = prefix
                own.append(flat)

        for item in _expand(raw.get("couplings") or [], scope, where):
            item = dict(item)
            for side in ("source", "target"):
                if isinstance(item.get(side), str):
                    item[side] = self.name(item[side], prefix)
            self.couplings.append(item)

        for local, spec in (_expand(raw.get("metrics") or {}, scope, where)).items():
            spec = dict(spec or {})
            if isinstance(spec.get("signal"), str):
                spec["signal"] = self.name(spec["signal"], prefix)
            flat = "_".join([*path, str(local)]) if path else str(local)
            if flat in self.metrics:
                raise SystemError_(f"{where}: metric {flat} is declared twice")
            self.metrics[flat] = spec

        ports = {str(port): self.name(local, prefix)
                 for port, local in (_expand(raw.get("ports") or {}, scope, where)).items()}

        children: dict[str, Any] = {}
        for name, target in (raw.get("use") or {}).items():
            children[name] = {"use": target}
        for name, spec in (raw.get("contains") or {}).items():
            if name in children:
                raise SystemError_(f"{where}: element {name} is in both use: and contains:")
            children[name] = spec
        child_ports: dict[str, dict[str, str]] = {}
        for name, spec in children.items():
            spec = dict(spec or {}) if isinstance(spec, dict) else {"use": spec}
            repeat = spec.get("repeat")
            for index_scope in self.repeat(repeat, scope, f"{where}, element {name}"):
                inner = {**scope, **index_scope}
                key = str(_expand(name, inner, where))
                if repeat is not None and key == name and not TEMPLATE.search(name):
                    key = f"{name}{next(iter(index_scope.values()))}"
                if not ELEMENT_NAME.match(key):
                    raise SystemError_(f"{where}: element name {key!r} must start with a letter "
                                       "and hold only letters, digits, _ and -")
                given_child = _expand(spec.get("with") or {}, inner, f"{where}, element {key}")
                if not isinstance(given_child, dict):
                    raise SystemError_(f"{where}, element {key}: with: must be a mapping")
                child_raw, child_file = self.resolve(spec, file, f"{where}, element {key}")
                inline = "block" in spec and isinstance(spec["block"], dict)
                identity = f"{child_file}#{'.'.join([*path, key])}" if inline else str(child_file)
                if identity in stack:
                    raise SystemError_(f"{where}: element {key} uses {child_file.name}, which is already being "
                                       "compiled above it (a block cannot contain itself)")
                child_ports[key] = self.block(child_raw, child_file, [*path, key], given_child, (*stack, identity),
                                              index_scope)

        for link in _expand(raw.get("connect") or [], scope, where):
            if not isinstance(link, list) or len(link) < 2:
                raise SystemError_(f"{where}: each connect: entry is a list of two or more ports, e.g. [a.out, b.in]")
            names = [self.endpoint(str(end), prefix, ports, child_ports, where) for end in link]
            for other in names[1:]:
                self.links.append((names[0], other, where))

        self.elements[prefix] = {"block": str(raw.get("block") or raw.get("system") or ""), "file": str(file),
                                 "instances": own, "ports": ports, "params": {k: scope[k] for k in defaults}}
        self.files.add(str(file))
        return ports

    def repeat(self, repeat: Any, scope: dict[str, Any], where: str) -> list[dict[str, Any]]:
        if repeat is None:
            return [{}]
        if isinstance(repeat, (int, str)):
            repeat = {"count": repeat}
        if not isinstance(repeat, dict):
            raise SystemError_(f"{where}: repeat: is a count or {{count, var, start}}")
        count = _expand(repeat.get("count"), scope, where)
        start = _expand(repeat.get("start", 0), scope, where)
        var = str(repeat.get("var", "i"))
        if not isinstance(count, int) or not isinstance(start, int) or not 0 <= count <= MAX_ELEMENTS:
            raise SystemError_(f"{where}: repeat count must be a whole number from 0 to {MAX_ELEMENTS}, got {count!r}")
        if not var.isidentifier():
            raise SystemError_(f"{where}: repeat var {var!r} is not a name")
        return [{var: start + k} for k in range(count)]

    def resolve(self, spec: dict[str, Any], file: Path, where: str) -> tuple[dict[str, Any], Path]:
        if "block" in spec and isinstance(spec["block"], dict):
            return spec["block"], file
        target = spec.get("use")
        if not isinstance(target, str) or not target:
            raise SystemError_(f"{where}: give use: (a block file) or block: (the block written here)")
        child = (file.parent / target).resolve()
        if not child.is_file():
            raise SystemError_(f"{where}: block file {target} not found (looked for {child})")
        raw = yaml.safe_load(child.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict) or "block" not in raw:
            raise SystemError_(f"{where}: {target} is not a block file (it needs a block: key)")
        return raw, child

    def endpoint(self, text: str, prefix: str, ports: dict[str, str], child_ports: dict[str, dict[str, str]],
                 where: str) -> str:
        if text.startswith("/"):
            return text[1:]
        element, dot, port = text.rpartition(".")
        if not dot:
            if text in ports:
                return ports[text]
            return self.name(text, prefix)                     # a name of this block itself
        if element in child_ports:
            if port not in child_ports[element]:
                raise SystemError_(f"{where}: connect: {element} has no port {port!r} "
                                   f"(its ports: {', '.join(sorted(child_ports[element])) or 'none'})")
            return child_ports[element][port]
        raise SystemError_(f"{where}: connect: {text} names no element of this block "
                           f"(elements: {', '.join(sorted(child_ports)) or 'none'})")


def _rename(raw_names: dict[str, str], value: str) -> str:
    return raw_names.get(value, value)


def flatten(raw: dict[str, Any], path: Path | str) -> dict[str, Any]:
    """The flat (schema 2) project of a system document read from ``path``."""
    path = Path(path).resolve()
    if not is_system(raw):
        raise SystemError_(f"{path.name} is not a system file (it has no system: key)")
    compiler = _Compiler()
    compiler.block(raw, path, [], {}, (str(path),))

    # connect: every connected group becomes one name — a global one if the group has one, else the first
    parent: dict[str, str] = {}

    def find(name: str) -> str:
        while parent.get(name, name) != name:
            name = parent[name]
        return name

    for left, right, _ in compiler.links:
        a, b = find(left), find(right)
        if a != b:
            parent[b] = a
    groups: dict[str, list[str]] = {}
    for name in {*parent, *parent.values()}:
        groups.setdefault(find(name), []).append(name)
    renames: dict[str, str] = {}
    for members in groups.values():
        declared = [m for m in members if m in compiler.signals]
        target = sorted(members, key=lambda m: (m.count("."), m))[0]
        if declared and target not in compiler.signals:
            target = sorted(declared, key=lambda m: (m.count("."), m))[0]
        for member in members:
            if member != target:
                renames[member] = target

    if renames:
        signals: dict[str, Any] = {}
        for name, spec in compiler.signals.items():
            signals.setdefault(_rename(renames, name), spec)
        compiler.signals = signals
        for spec in compiler.instances.values():
            options = spec.get("options") or {}
            for section in NAME_SECTIONS:
                if isinstance(options.get(section), dict):
                    options[section] = {k: _rename(renames, v) if isinstance(v, str) else v
                                        for k, v in options[section].items()}
        for item in compiler.couplings:
            for side in ("source", "target"):
                if isinstance(item.get(side), str):
                    item[side] = _rename(renames, item[side])
        for spec in compiler.metrics.values():
            if isinstance(spec.get("signal"), str):
                spec["signal"] = _rename(renames, spec["signal"])

    flat: dict[str, Any] = {"name": str(raw.get("name") or raw["system"]), "schema_version": 2}
    for key in ROOT_PASSTHROUGH:
        if key in raw:
            flat[key] = copy.deepcopy(raw[key])
    metadata = copy.deepcopy(raw.get("metadata") or {})
    metadata["system"] = {
        "source": str(path),
        "files": sorted(compiler.files),
        "elements": {p or ".": e for p, e in compiler.elements.items()},
        "instances": dict(compiler.origin),
        "connected": {old: new for old, new in sorted(renames.items())},
    }
    flat["metadata"] = metadata
    flat["instances"] = compiler.instances
    if compiler.signals:
        flat["signals"] = compiler.signals
    if compiler.couplings:
        flat["couplings"] = compiler.couplings
    if compiler.metrics:
        flat["metrics"] = compiler.metrics
    return flat


def tree(flat: dict[str, Any]) -> dict[str, Any]:
    """The element tree of a flattened system (``metadata.system``), for the Lab: nested
    ``{name, path, block, instances, children}`` with instance counts of the whole subtree."""
    info = (flat.get("metadata") or {}).get("system") or {}
    elements: dict[str, dict[str, Any]] = info.get("elements") or {}
    nodes: dict[str, dict[str, Any]] = {}
    for path, element in elements.items():
        key = "" if path == "." else path
        nodes[key] = {"name": key.rpartition(".")[2] or str(element.get("block") or "system"), "path": key,
                      "block": element.get("block", ""), "file": element.get("file", ""),
                      "instances": list(element.get("instances") or []), "children": [], "total": 0}
    for key in sorted(nodes, key=lambda k: k.count(".")):          # stable: file order within a level
        if key:
            parent = key.rpartition(".")[0]
            nodes.get(parent, nodes.setdefault(parent, {"name": parent, "path": parent, "block": "", "file": "",
                                                        "instances": [], "children": [], "total": 0}))["children"].append(nodes[key])

    def total(node: dict[str, Any]) -> int:
        node["total"] = len(node["instances"]) + sum(total(child) for child in node["children"])
        return node["total"]

    root = nodes.get("", {"name": "system", "path": "", "block": "", "file": "", "instances": [], "children": [], "total": 0})
    total(root)
    return root
