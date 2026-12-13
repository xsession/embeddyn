"""A reader for devicetree source, as far as a board description needs it: nodes, labels, properties and references.

It reads the board's own files only. References into the chip's files (``&gpioa``) stay names, which is what the caller
wants: they say the port of a pin. Macros keep their names, for the same reason."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

_TOKEN = re.compile(r'''\s+|(?P<string>"(?:[^"\\]|\\.)*")|(?P<cells><)|(?P<bytes>\[[^\]]*\])|(?P<delete>/delete-(?:node|property)/)
                        |(?P<directive>/[\w-]+/)|(?P<punct>[{};=,:/]|\((?=))|(?P<ref>&\{[^}]*\}|&[\w]+)|(?P<word>[\w,.+*\#?@-]+)''', re.X)


@dataclass
class Node:
    name: str
    labels: list[str] = field(default_factory=list)
    props: dict[str, list[Any]] = field(default_factory=dict)      # values: str for "...", list for <...>, Ref for &x
    children: dict[str, "Node"] = field(default_factory=dict)
    parent: "Node | None" = field(default=None, repr=False)

    @property
    def label(self) -> str:
        return self.labels[0] if self.labels else ""

    def text(self, name: str, default: str = "") -> str:
        return next((v for v in self.props.get(name, []) if isinstance(v, str)), default)

    def strings(self, name: str) -> list[str]:
        return [v for v in self.props.get(name, []) if isinstance(v, str)]

    def cells(self, name: str) -> list[str]:
        """Every cell of the property, its <...> groups joined."""
        return [cell for group in self.props.get(name, []) if isinstance(group, list) for cell in group]

    def number(self, name: str, default: int = 0) -> int:
        cells = self.cells(name)
        return number(cells[0], default) if cells else default

    def walk(self) -> Iterator["Node"]:
        yield self
        for child in self.children.values():
            yield from child.walk()

    @property
    def disabled(self) -> bool:
        return self.text("status") in ("disabled", "fail") or bool(self.parent and self.parent.disabled)


def number(text: str, default: int = 0) -> int:
    try:
        return int(re.sub(r"[uUlL]+$", "", text.strip("() ")), 0)
    except ValueError:
        return default


class Tree:
    """The devicetree of one board. ``labels`` finds a node by any of its labels; unknown ones are made on first use."""

    def __init__(self) -> None:
        self.root = Node("/")
        self.labels: dict[str, Node] = {}
        self.defines: dict[str, str] = {}

    def node(self, label: str) -> Node:
        label = label.lstrip("&")
        if label not in self.labels:
            made = Node(label, [label], parent=self.root)
            self.root.children.setdefault(f"&{label}", made)
            self.labels[label] = made
        return self.labels[label]

    def find(self, compatible: str) -> list[Node]:
        return [n for n in self.root.walk() if compatible in n.strings("compatible")]

    def chosen(self, name: str) -> Node | None:
        node = self.root.children.get("chosen")
        value = next(iter(node.props.get(name, [])), None) if node else None
        if isinstance(value, list):
            value = value[0] if value else None
        return self.node(value) if isinstance(value, Ref) or isinstance(value, str) and value.startswith("&") else None

    # -- reading ------------------------------------------------------------------------------------------------------
    def read(self, text: str, include: Callable[[str, bool], str | None], depth: int = 0) -> None:
        """Merge a file into the tree. ``include(name, quoted)`` gives a file's text, or None to leave it out."""
        self._nodes(self._tokens(self._flat(text, include, depth)))

    def _flat(self, text: str, include: Callable[[str, bool], str | None], depth: int) -> str:
        text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
        text = re.sub(r'("(?:[^"\\\n]|\\.)*")|//[^\n]*', lambda m: m[1] or " ", text)
        text = re.sub(r"\\\r?\n", " ", text)
        out = []
        for line in text.splitlines():
            used = re.match(r'^\s*(?:#\s*include|/include/)\s*([<"])([^>"]+)[>"]', line)
            if used:
                found = include(used[2], used[1] == '"') if depth < 8 and used[2].endswith((".dtsi", ".dts", ".overlay")) else None
                out.append(self._flat(found, include, depth + 1) if found else "")
                continue
            define = re.match(r"^\s*#\s*define\s+(\w+)\s+(.+?)\s*$", line)
            if define:
                self.defines[define[1]] = define[2]
            if re.match(r"^\s*#\s*(define|undef|if|ifdef|ifndef|else|elif|endif|error|warning|pragma)\b", line):
                continue
            out.append(line)
        return "\n".join(out)

    @staticmethod
    def _tokens(text: str) -> list[tuple[str, Any]]:
        out: list[tuple[str, Any]] = []
        at = 0
        while at < len(text):
            m = _TOKEN.match(text, at)
            if not m:
                at += 1                                    # something a board description does not need
                continue
            kind = m.lastgroup
            if kind == "cells":
                end = at + 1
                depth = 0
                while end < len(text) and (depth or text[end] != ">"):     # ">" inside ( ) is an operator
                    depth += {"(": 1, ")": -1}.get(text[end], 0)
                    end += 1
                out.append(("cells", _cells(text[at + 1:end])))
                at = end + 1
                continue
            if kind:
                value = m[kind]
                out.append((kind, re.sub(r"\\(.)", r"\1", value[1:-1]) if kind == "string" else value))
            at = m.end()
        return out

    def _nodes(self, tokens: list[tuple[str, Any]]) -> None:
        here: list[Node] = []
        k, labels = 0, []

        def statement_end(k: int) -> int:
            while k < len(tokens) and tokens[k] != ("punct", ";"):
                if tokens[k][1] in ("{", "}"):
                    return k
                k += 1
            return k + 1
        while k < len(tokens):
            kind, value = tokens[k]
            following = tokens[k + 1] if k + 1 < len(tokens) else ("", "")
            if kind == "delete":
                name = following[1]
                if value == "/delete-property/" and here:
                    here[-1].props.pop(str(name), None)
                elif following[0] == "ref" and str(name).lstrip("&") in self.labels:
                    self._drop(self.labels[str(name).lstrip("&")])
                elif here and str(name) in here[-1].children:
                    self._drop(here[-1].children[str(name)])
                k = statement_end(k)
            elif kind == "directive":
                k = statement_end(k)
            elif kind in ("word", "ref") and following == ("punct", ":"):
                labels.append(str(value))
                k += 2
            elif kind in ("word", "ref") and following == ("punct", "{") or (kind, value) == ("punct", "/") and following == ("punct", "{"):
                if value == "/":
                    node = self.root
                elif kind == "ref":
                    node = self.node(str(value).strip("&{}"))
                else:
                    parent = here[-1] if here else self.root
                    node = parent.children.setdefault(str(value), Node(str(value), parent=parent))
                for label in labels:
                    if label not in node.labels:
                        node.labels.append(label)
                    self.labels[label] = node
                labels = []
                here.append(node)
                k += 2
            elif value == "}" and kind == "punct":
                if here:
                    here.pop()
                k += 1
                if k < len(tokens) and tokens[k] == ("punct", ";"):
                    k += 1
            elif kind == "word" and following == ("punct", "="):
                values, k = [], k + 2
                while k < len(tokens) and tokens[k] != ("punct", ";") and tokens[k][1] != "}":
                    if tokens[k][0] in ("string", "cells", "bytes"):
                        values.append(tokens[k][1])
                    elif tokens[k][0] == "ref":
                        values.append(Ref(tokens[k][1]))
                    k += 1
                k += 1
                if here:
                    here[-1].props[str(value)] = values
            elif kind == "word" and following == ("punct", ";"):
                if here:
                    here[-1].props[str(value)] = []
                k += 2
            else:
                k += 1

    def _drop(self, node: Node) -> None:
        for child in node.walk():
            for label in child.labels:
                self.labels.pop(label, None)
        if node.parent:
            node.parent.children = {name: c for name, c in node.parent.children.items() if c is not node}


class Ref(str):
    """A reference (&label) standing alone, not in < >."""


def _cells(text: str) -> list[str]:
    """The cells of <...>: words, references, and (...) expressions and MACRO(...) calls kept whole."""
    out, k = [], 0
    while k < len(text):
        if text[k].isspace():
            k += 1
            continue
        start, depth = k, 0
        while k < len(text) and (depth or not text[k].isspace()):
            depth += {"(": 1, ")": -1}.get(text[k], 0)
            k += 1
            if depth == 0 and text[k - 1] == ")":
                break
        out.append(re.sub(r"\s+", " ", text[start:k]))
    return out
