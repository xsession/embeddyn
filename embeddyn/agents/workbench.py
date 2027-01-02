"""What a language model can do with an embeddyn project: find parts, place and wire them, check, run, read the results.

One set of tools for two users: the MCP server (``embeddyn.agents.lab``, any agent with a local model) and the Lab's own
assistant (``embeddyn.agents.assistant``). They are made for models of about 30 billion parameters: few tools, short answers,
names that are checked, and errors that say what to do next.

The tools work on a copy of the project in this process, with the same code as the Lab. Nothing is written until
``project_save``; runs go into the Lab's run history, where the Runs tab shows them.
"""
from __future__ import annotations

import copy
import difflib
import json
import math
import re
import time
from pathlib import Path
from typing import Any, Callable

SKILLS = Path(__file__).resolve().parent / "skills" / "embeddyn-lab"
MANY = 40                                    # parts or signals that are listed in one answer
_BUS_PIN = re.compile(r"^(can|serial)(\d*):(tx|rx)")


class ToolError(ValueError):
    """The call cannot be done; the text tells the model what to do instead."""


TOOLS: dict[str, dict[str, Any]] = {}


def tool(description: str, properties: dict[str, Any], required: tuple[str, ...] = (), only: str = "") -> Callable:
    """Offer a method of :class:`Workbench` to the model. ``only="files"``: not inside the Lab, where the page holds the project."""
    def register(method: Callable) -> Callable:
        TOOLS[method.__name__] = {"description": description, "only": only, "schema": {
            "type": "object", "properties": properties, "required": list(required), "additionalProperties": False}}
        return method
    return register


def _s(text: str) -> dict[str, Any]:
    return {"type": "string", "description": text}


def _n(text: str) -> dict[str, Any]:
    return {"type": "number", "description": text}


def _o(text: str) -> dict[str, Any]:
    return {"type": "object", "description": text}


def _list(text: str) -> dict[str, Any]:
    return {"type": "array", "items": {"type": "string"}, "description": text}


def _close(name: str, names: Any, count: int = 5) -> str:
    names = [str(n) for n in names]
    near = difflib.get_close_matches(str(name), names, count, 0.4) or [n for n in names if str(name).lower() in n.lower()][:count]
    return f"Did you mean: {', '.join(near)}?" if near else f"There are: {', '.join(names[:20]) or 'none'}."


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return float(f"{value:.5g}") if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _round(v) for k, v in value.items()}
    return [_round(v) for v in value] if isinstance(value, (list, tuple)) else value


def _short(text: Any, most: int = 160) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most - 1] + "…"


class Workbench:
    """A project and what can be done with it. ``hosted``: inside the Lab, which gives the project and shows the runs."""

    def __init__(self, graph: dict[str, Any] | None = None, *, hosted: bool = False, history: Any = None,
                 launch: Callable[[Any], None] | None = None, busy: Callable[[], bool] | None = None) -> None:
        self.graph, self.hosted = graph, hosted
        self._history, self._launch, self._busy = history, launch, busy
        self._undo: list[str] = []
        self._session: Any = None                # the last run of this workbench
        self._stamp: int | None = None           # the project file's time on disk when it was read or written
        self.changes = 0                         # counts edits; the Lab page follows it
        self.stopping: Callable[[], bool] = lambda: False

    # the interface to a model -------------------------------------------------------------------------------------
    def tools(self) -> dict[str, dict[str, Any]]:
        from .. import plugins
        return {**plugins.tools(), **{n: t for n, t in TOOLS.items() if not (self.hosted and t["only"] == "files")}}

    def call(self, name: str, arguments: Any) -> dict[str, Any]:
        """Do one tool call. The answer always has ``ok``; what went wrong is in ``error``."""
        offered = self.tools()
        if name not in offered:
            return {"ok": False, "error": f"there is no tool {name!r}. {_close(name, offered)}"}
        schema = offered[name]["schema"]
        try:
            given = self._arguments(arguments, schema)
            call = offered[name].get("call")          # a plugin's, else a method of this class
            value = call(self, **given) if call else getattr(self, name)(**given)
            if not isinstance(value, dict):
                raise ToolError(f"{name} gave no answer that can be read (a plugin's tool gives a dict)")
            return {"ok": True, **_round(value)}
        except (ToolError, LookupError, ValueError, OSError) as error:
            text = str(error.args[0]) if isinstance(error, KeyError) and error.args else str(error)
            return {"ok": False, "error": text}
        except Exception as error:                 # noqa: BLE001 - a tool that fails must not end the conversation
            return {"ok": False, "error": f"{type(error).__name__}: {error}"}

    @staticmethod
    def _arguments(arguments: Any, schema: dict[str, Any]) -> dict[str, Any]:
        """The arguments as the method wants them. Small models send numbers and objects as text: that is put right here."""
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments or "{}")
            except json.JSONDecodeError as error:
                raise ToolError(f"the arguments are not valid JSON ({error}). Send one JSON object.") from None
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise ToolError("the arguments must be one JSON object")
        properties, out = schema["properties"], {}
        for key, value in arguments.items():
            if key not in properties:
                raise ToolError(f"there is no argument {key!r}; the arguments are: {', '.join(properties) or 'none'}")
            kind = properties[key].get("type")
            if value is None:
                continue
            if isinstance(value, str) and kind in ("object", "array", "number", "integer", "boolean"):
                try:
                    value = json.loads(value)
                except json.JSONDecodeError:
                    if kind == "array":
                        value = [v.strip() for v in value.split(",") if v.strip()]
                    elif value.strip():
                        raise ToolError(f"{key} must be a JSON {kind}, not {value!r}") from None
                    else:
                        continue
            if kind == "array" and not isinstance(value, list):
                value = [value]
            if kind == "object" and not isinstance(value, dict):
                raise ToolError(f"{key} must be a JSON object")
            if kind == "number" and (isinstance(value, bool) or not isinstance(value, (int, float))):
                raise ToolError(f"{key} must be a number")
            if kind == "string" and not isinstance(value, str):
                value = str(value)
            out[key] = value
        missing = [k for k in schema["required"] if k not in out]
        if missing:
            raise ToolError(f"missing argument: {', '.join(missing)}")
        return out

    # helpers ------------------------------------------------------------------------------------------------------
    def _need(self) -> dict[str, Any]:
        if self.graph is None:
            raise ToolError("no project is open. Call project_open (project_list shows what there is) or project_new first.")
        return self.graph

    def _root(self) -> Path:
        return Path(str(self._need().get("root") or "."))

    def _node(self, name: str) -> dict[str, Any]:
        nodes = {n["id"]: n for n in self._need()["nodes"]}
        if name not in nodes:
            raise ToolError(f"there is no part {name!r} in the project. {_close(name, nodes)}")
        return nodes[name]

    def _pin(self, end: str, direction: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """The part and pin that ``part.pin`` names; a signal's name works too."""
        nodes = {n["id"]: n for n in self._need()["nodes"]}
        name, _, pin = str(end).partition(".")
        if name in nodes:
            node = nodes[name]
            ports = [p for p in node.get("ports") or [] if p["direction"] == direction]
            if node["kind"] == "bus":
                return node, {"name": "rx" if direction == "out" else "tx", "kind": "event", "direction": direction, "signal": node.get("topic") or node["label"]}
            for port in ports:
                if pin and (pin in (port["name"], port.get("label")) or end in (port["name"], port.get("signal"))):
                    return node, port
            if not pin and len(ports) == 1:
                return node, ports[0]
            other = next((p for p in node.get("ports") or [] if p["name"] == pin), None)
            if other:
                raise ToolError(f"{end} is an {other['direction']}put, but an {direction}put is needed here: a wire goes from an output to an input")
            raise ToolError(f"{name} has no {direction}put {pin!r}. {_close(pin, [p['name'] for p in ports])}")
        for node in nodes.values():
            for port in node.get("ports") or []:
                if port["direction"] == direction and port.get("signal") == end:
                    return node, port
        raise ToolError(f"{end!r} is not a pin. Write it as part.pin. {_close(name, nodes)}")

    def _before_edit(self) -> None:
        self._undo.append(json.dumps(self._need()))
        del self._undo[:-30]
        self.changes += 1

    def _edit(self, work: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        """An edit that is taken back whole when it fails half way."""
        self._before_edit()
        try:
            return work()
        except Exception:
            self.graph = json.loads(self._undo.pop())
            self.changes -= 1
            raise

    def _regraph(self) -> None:
        """Buses and their wires follow the options of the boards."""
        from ..mechatronics.gui.document import graph_from_raw, raw_from_graph
        graph = self._need()
        path = Path(graph["path"]) if graph.get("path") else None
        fresh = graph_from_raw(raw_from_graph(graph), self._root(), path)
        fresh["path"] = graph.get("path")
        self.graph = fresh

    def _wire_id(self) -> str:
        ids, k = {w["id"] for w in self._need()["wires"]}, 1
        while f"w{k}" in ids:
            k += 1
        return f"w{k}"

    def _drop_wire(self, wire: dict[str, Any]) -> None:
        graph = self._need()
        graph["wires"] = [w for w in graph["wires"] if w is not wire]
        target = next((n for n in graph["nodes"] if n["id"] == wire["target"]["node"]), None)
        port = next((p for p in (target or {}).get("ports") or [] if p["name"] == wire["target"]["port"]), None)
        if port is None:
            return
        if wire["kind"] == "probe":
            port["signal"] = None
        if wire["kind"] in ("net", "coupling") and port.get("mappable"):
            port["signal"] = None
            ((target.get("spec") or {}).get("options") or {}).get("inputs", {}).pop(port["name"], None)

    def _set_event(self, node: dict[str, Any], port: dict[str, Any], topic: str | None) -> None:
        """Put an event pin (CAN, UART, a radio) of a board on a bus, or take it off."""
        if node["kind"] != "instance":
            return
        options, name = node["spec"].setdefault("options", {}), port["name"]
        if name.startswith("event:"):
            key = "events" if port["direction"] == "out" else "subscribe"
            table = options.setdefault(key, {})
            table.pop(port["event"], None)
            if topic:
                table[port["event"]] = topic
            if not table:
                options.pop(key)
            return
        match = _BUS_PIN.match(name)
        if not match:
            raise ToolError(f"{node['id']}.{name} cannot go on a bus")
        kind, number, way = match.groups()
        at = int(number) - 2 if number else -1
        try:
            link = options["serial"][at + 1] if kind == "serial" else options.setdefault("can", {}) if at < 0 else options["can_more"][at]
        except (KeyError, IndexError):
            raise ToolError(f"{node['id']} has no bus controller for {name}") from None
        if way == "tx":
            link.pop("publish", None)
            if topic:
                link["publish"] = topic
            return
        held = link.get("subscribe") or []
        topics = [t for t in (held if isinstance(held, list) else [held]) if topic or t != port.get("signal")]
        if topic and topic not in topics:
            topics.append(topic)
        link.pop("subscribe", None)
        if topics:
            link["subscribe"] = topics[0] if len(topics) == 1 else topics

    def _sources(self) -> dict[tuple[str, str], str]:
        """(part, input pin) -> what drives it."""
        out: dict[tuple[str, str], str] = {}
        for wire in self._need()["wires"]:
            pin = wire["source"]["port"]                   # a pin that is named after its signal says it all
            text = pin if pin.startswith(f"{wire['source']['node']}.") else f"{wire['source']['node']}.{pin}"
            spec = wire.get("spec") or {}
            if wire["kind"] == "coupling" and spec:
                text += " (" + ", ".join(f"{k} {v}" for k, v in spec.items()) + ")"
            key = (wire["target"]["node"], wire["target"]["port"])
            out[key] = f"{out[key]}, {text}" if key in out else text       # a bus has many writers
        return out

    def _describe(self, node: dict[str, Any], sources: dict[tuple[str, str], str]) -> dict[str, Any]:
        def pin(port: dict[str, Any]) -> str:
            return port["name"] + (f" [{port['unit']}]" if port.get("unit") else "")
        ins, outs = [], []
        for port in node.get("ports") or []:
            if port["direction"] == "in":
                source = sources.get((node["id"], port["name"]))
                ins.append(f"{pin(port)} <- {source or ('signal ' + port['signal'] if port.get('signal') else 'not connected')}")
            else:
                outs.append(pin(port) + (f" = signal {port['signal']}" if port.get("signal") and port["signal"] != port["name"] else ""))
        out = {"part": node.get("part"), "kind": node["kind"]}
        return {**out, **({"inputs": ins} if ins else {}), **({"outputs": outs} if outs else {})}

    _parts: tuple[float, list[dict[str, Any]]] = (-math.inf, [])

    @classmethod
    def _catalog(cls) -> list[dict[str, Any]]:
        """The parts that can be placed; kept for some seconds, since a model asks many times in a row. Not to be changed."""
        from ..mechatronics.gui.parts import part_library
        if time.monotonic() - Workbench._parts[0] > 20:
            Workbench._parts = (time.monotonic(), part_library())
        return Workbench._parts[1]

    def _defaults(self, node: dict[str, Any]) -> dict[str, Any]:
        """The parameters of the catalog part that a node is; a project read from its file knows only the part's model."""
        model, catalog = (node.get("spec") or {}).get("model"), self._catalog()
        part = next((p for p in catalog if p["id"] == node.get("part")), None) or next(
            (p for p in catalog if model and (p.get("template") or {}).get("model") == model), {})
        return dict(part.get("parameters") or {})

    @property
    def history(self) -> Any:
        if self._history is None:
            from ..mechatronics.gui.runs import RunHistory
            self._history = RunHistory()
        return self._history

    # guidance -----------------------------------------------------------------------------------------------------
    @tool("Read a skill: a short, tested recipe for a kind of task. Without a name: the list of skills. Read the fitting one before you start a task.",
          {"name": _s("the skill's name, from the list")})
    def skill(self, name: str = "") -> dict[str, Any]:
        from .. import plugins
        found = {}
        for own, file in [*((f.parent.name, f) for f in sorted(SKILLS.glob("*/SKILL.md"))), *plugins.skills().items()]:
            text = file.read_text(encoding="utf-8")
            match = re.match(r"---\n(.*?)\n---\n", text, re.S)
            about = re.search(r"^description: (.*)$", match.group(1) if match else "", re.M)
            found[own] = (about.group(1).strip() if about else "", text[match.end():].strip() if match else text)
        if not name:
            return {"skills": {k: v[0] for k, v in found.items()}}
        if name not in found:
            raise ToolError(f"there is no skill {name!r}. {_close(name, found)}")
        return {"name": name, "text": found[name][1]}

    @tool("Search embeddyn's documentation. Gives pages and headings; read one with docs_read.",
          {"query": _s("a few words, e.g. 'python plant' or 'coupling delay'")}, ("query",))
    def docs_search(self, query: str) -> dict[str, Any]:
        from ..mechatronics.gui import helpdocs
        words = [w for w in re.findall(r"[\w.+-]+", query.lower()) if len(w) > 1]
        if not words:
            raise ToolError("give one or more words to look for")
        hits = []
        for page in helpdocs.index()["pages"]:
            title = f"{page['title']} {page['section']} {page['path']}".lower()
            try:
                body = (helpdocs.docs_dir() / page["path"]).read_text(encoding="utf-8", errors="replace").lower()
            except OSError:
                continue
            present = [w for w in words if w in title or w in body]
            if not present:
                continue
            score = sum(6 * (w in title) + min(body.count(w), 8) / 4 for w in words) + 5 * len(present) / len(words)
            heads = sorted(((sum(w in h["text"].lower() for w in words), h["text"]) for h in page["headings"]), key=lambda x: -x[0])
            hits.append((score, {"page": page["path"], "title": page["title"], "sections": [t for k, t in heads if k][:4]}))
        hits.sort(key=lambda h: -h[0])
        return {"pages": [h[1] for h in hits[:8]], **({} if hits else {"hint": "nothing found; try one simpler word"})}

    @tool("Read a page of the documentation, or one section of it.",
          {"page": _s("the page's path from docs_search"), "section": _s("a heading of the page; without it the start of the page")}, ("page",))
    def docs_read(self, page: str, section: str = "") -> dict[str, Any]:
        from ..mechatronics.gui import helpdocs
        base = helpdocs.docs_dir().resolve()
        file = (base / page).resolve()
        if base not in file.parents or file.suffix != ".md" or not file.is_file():
            raise ToolError(f"there is no page {page!r}: take the path from docs_search")
        text = re.sub(r"\A---\n.*?\n---\n", "", file.read_text(encoding="utf-8", errors="replace"), count=1, flags=re.S)
        heads, fenced, at = [], False, 0
        for line in text.splitlines(keepends=True):
            if line.lstrip().startswith("```"):
                fenced = not fenced
            match = None if fenced else re.match(r"(#+)\s+(.*?)(\s*\{.*\})?\s*$", line)
            if match:
                heads.append((at, len(match.group(1)), match.group(2)))
            at += len(line)
        if section:
            k = next((i for i, h in enumerate(heads) if h[2].lower() == section.lower()), None)
            if k is None:
                k = next((i for i, h in enumerate(heads) if section.lower() in h[2].lower()), None)
            if k is None:
                raise ToolError(f"{page} has no section {section!r}. {_close(section, [h[2] for h in heads])}")
            end = next((h[0] for h in heads[k + 1:] if h[1] <= heads[k][1]), len(text))
            text = text[heads[k][0]:end]
        most = 7000
        cut = {"cut": f"{len(text) - most} more characters: ask for one section", "sections": [h[2] for h in heads][:40]} if len(text) > most else {}
        return {"page": page, "text": text[:most], **cut}

    # the project --------------------------------------------------------------------------------------------------
    @tool("List projects that can be opened: the examples and your own.", {"query": _s("only those with this word")}, only="files")
    def project_list(self, query: str = "") -> dict[str, Any]:
        from ..mechatronics.gui.server import _designs, _examples
        rows = [{"name": p["name"], "path": p["path"], "about": _short(p.get("description"), 130)} for p in [*_designs(), *_examples()]]
        words = query.lower().split()
        found = [r for r in rows if all(w in f"{r['name']} {r['about']}".lower() for w in words)]
        return {"projects": found[:MANY], **({} if found else {"hint": f"no project has all of these words; there are {len(rows)}: call without a query"})}

    @tool("Open a project file (.yaml). Changes stay in memory until project_save.", {"path": _s("the file's path, or the name of a project from project_list")}, ("path",), only="files")
    def project_open(self, path: str) -> dict[str, Any]:
        from ..mechatronics.boardkit import library
        from ..mechatronics.gui.document import load_graph
        file = Path(path).expanduser()
        if file.suffix not in (".yaml", ".yml"):
            rows = {p["name"]: p["path"] for p in self.project_list()["projects"]}
            if path not in rows:
                raise ToolError(f"there is no project {path!r}. {_close(path, rows)}")
            file = Path(rows[path])
        if not file.is_file():
            raise ToolError(f"there is no file {file}: project_list shows the projects")
        library.use_project(file.parent)
        self.graph, self._undo = load_graph(file), []
        self._stamp = file.stat().st_mtime_ns
        self.changes += 1
        return self.project_show()

    @tool("Start an empty project. Give the .yaml file it will be saved to.",
          {"path": _s("full path of the new .yaml file; its folder is also where models and firmware are looked for"), "duration_seconds": _n("how long a run lasts (default 2)"),
           "step_seconds": _n("time step (default 0.001)")}, ("path",), only="files")
    def project_new(self, path: str, duration_seconds: float = 2.0, step_seconds: float = 0.001) -> dict[str, Any]:
        from ..mechatronics.gui.document import graph_from_raw
        file = Path(path).expanduser()
        if not file.is_absolute() or file.suffix not in (".yaml", ".yml"):
            raise ToolError("give a full path that ends in .yaml")
        if file.exists():
            raise ToolError(f"{file} exists already: open it with project_open, or take another name")
        self.graph = graph_from_raw({"name": file.stem, "step_seconds": step_seconds, "duration_seconds": duration_seconds, "signals": {}}, file.parent)
        self.graph["path"], self._undo, self._stamp = str(file), [], None
        self.changes += 1
        return {"project": file.stem, "path": str(file), "next": "part_search, then part_add and connect"}

    @tool("Show the open project: its parts, what each input is connected to, and its settings. With `part`: one part with all its values.",
          {"part": _s("the name of one part"), "query": _s("only parts with this word (for large projects)")})
    def project_show(self, part: str = "", query: str = "") -> dict[str, Any]:
        graph, sources = self._need(), self._sources()
        if part:
            node = self._node(part)
            out = {"name": part, **self._describe(node, sources)}
            spec, options = node.get("spec") or {}, (node.get("spec") or {}).get("options") or {}
            if node["kind"] == "instance":
                out["parameters"] = {**self._defaults(node), **(options.get("parameters") or {})}
                out["model"] = spec.get("model")
                out["options"] = {k: v for k, v in options.items() if k in ("backend", "firmware", "script", "bindings", "max_step", "board", "machine")}
            else:
                out["settings"] = {k: v for k, v in (node.get("settings") or {}).items() if len(str(v)) < 400}
            return out
        nodes = [n for n in graph["nodes"] if n["kind"] != "terminal" and query.lower() in f"{n['id']} {n.get('part')} {n.get('label')}".lower()]
        out = {"project": graph["name"], "path": graph.get("path"), "about": _short(graph.get("description"), 400),
               "duration_seconds": graph["duration_seconds"], "step_seconds": graph["step_seconds"], "part_count": len(graph["nodes"])}
        metrics = (graph.get("extra") or {}).get("metrics")
        if metrics:
            out["metrics"] = metrics
        if (graph.get("extra") or {}).get("parameters"):
            out["parameters"] = graph["extra"]["parameters"]
        if len(nodes) > MANY:
            groups: dict[str, list[str]] = {}
            for node in nodes:
                groups.setdefault(str(node.get("domain") or node["kind"]), []).append(node["id"])
            return {**out, "parts_by_domain": groups, "next": "project_show with part or query shows the connections"}
        return {**out, "parts": {n["id"]: self._describe(n, sources) for n in nodes}}

    @tool("Change settings of the open project: name, description, run length, time step, or a metric that every run works out.",
          {"name": _s("the project's name"), "description": _s("what the project shows"), "duration_seconds": _n("how long a run lasts"), "step_seconds": _n("time step"),
           "metrics": _o('metrics to add or replace, e.g. {"speed": {"type": "step_response", "signal": "motor.speed", "target": 100}}; types: step_response, stats, '
                         'integral, threshold; null as the value removes one')})
    def project_set(self, name: str = "", description: str = "", duration_seconds: float | None = None, step_seconds: float | None = None,
                    metrics: dict[str, Any] | None = None) -> dict[str, Any]:
        graph = self._need()
        for label, value in (("duration_seconds", duration_seconds), ("step_seconds", step_seconds)):
            if value is not None and not (math.isfinite(value) and value > 0):
                raise ToolError(f"{label} must be larger than 0")

        def work() -> dict[str, Any]:
            for key, value in (("name", name), ("description", description), ("duration_seconds", duration_seconds), ("step_seconds", step_seconds)):
                if value:
                    graph[key] = value
            if metrics:
                held = graph.setdefault("extra", {}).setdefault("metrics", {})
                for key, spec in metrics.items():
                    if spec is None:
                        held.pop(key, None)
                        continue
                    if not isinstance(spec, dict) or not spec.get("signal"):
                        raise ToolError(f"metric {key}: give an object with type and signal")
                    if spec["signal"] not in graph["signals"]:
                        raise ToolError(f"metric {key}: there is no signal {spec['signal']!r}. {_close(spec['signal'], graph['signals'])}")
                    held[key] = spec
                from ..mechatronics.metrics import parse_metric_specs
                parse_metric_specs(held)
            return {k: graph[k] for k in ("name", "duration_seconds", "step_seconds")} | {"metrics": (graph.get("extra") or {}).get("metrics") or {}}
        return self._edit(work)

    @tool("Check the open project: errors stop a run, warnings should be read. Do this after wiring and before a run.", {})
    def project_check(self) -> dict[str, Any]:
        from ..mechatronics import drc
        from ..mechatronics.bindings import validate_project_bindings
        from ..mechatronics.gui.document import project_from_graph, wiring_issues
        graph = self._need()
        errors: list[str] = []
        warnings: list[str] = []
        try:
            errors += validate_project_bindings(project_from_graph(copy.deepcopy(graph)))["errors"]
        except Exception as error:                 # noqa: BLE001 - what is wrong is the answer
            errors.append(f"{type(error).__name__}: {error}")
        for issue in wiring_issues(graph):
            (errors if issue["severity"] == "error" else warnings).append(issue["text"])
        for item in drc.run(graph)["findings"]:
            if "waived" not in item and item["severity"] in ("error", "warning"):
                (errors if item["severity"] == "error" else warnings).append(f"{item['title']}: {item['text']}")
        for node in graph["nodes"]:                        # a board that waits for its program stops the run with Renode's words
            options = (node.get("spec") or {}).get("options") or {}
            if options.get("backend") == "renode" and options.get("launch", True) and options.get("script") and not options.get("firmware"):
                try:
                    needs = "$bin" in (self._root() / str(options["script"])).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if needs:
                    errors.append(f"{node['id']} has no firmware: give it an .elf or .hex with part_set (firmware)")
        loose = [f"{n['id']}.{p['name']}" for n in graph["nodes"] if n["kind"] == "instance" for p in n.get("ports") or []
                 if p["direction"] == "in" and p.get("mappable") and not p.get("signal")]
        errors, warnings = list(dict.fromkeys(errors)), list(dict.fromkeys(warnings))
        return {"ready_to_run": not errors, "errors": [_short(e, 400) for e in errors[:20]], "warnings": [_short(w, 300) for w in warnings[:20]],
                **({"inputs_not_connected": loose[:MANY], "note": "an input that is not connected keeps the part's own default"} if loose else {})}

    @tool("Write the open project to its file, or to another one.", {"path": _s("a full .yaml path, to save it as another file"),
          "overwrite": {"type": "boolean", "description": "replace an existing file; only when the user asked for it"}}, only="files")
    def project_save(self, path: str = "", overwrite: bool = False) -> dict[str, Any]:
        from ..mechatronics.gui.document import load_graph, project_from_graph, raw_from_graph, to_yaml
        from ..mechatronics.gui.server import EXAMPLES, _rebase
        graph = copy.deepcopy(self._need())
        file = Path(path or graph.get("path") or "").expanduser()
        if not file.is_absolute() or file.suffix not in (".yaml", ".yml"):
            raise ToolError("give a full path that ends in .yaml")
        file = file.resolve()
        same = bool(self.graph.get("path")) and Path(self.graph["path"]).resolve() == file
        if Path(EXAMPLES).resolve() in file.parents:
            raise ToolError("this is one of embeddyn's examples, which stay as they are: save it to another folder (path)")
        if graph.get("system") and same:
            raise ToolError("this project is built from block files: save it to another path")
        if file.exists() and not overwrite:
            if not same:
                raise ToolError(f"{file} exists already: take another name, or ask the user whether to replace it (overwrite)")
            if self._stamp != file.stat().st_mtime_ns:
                raise ToolError(f"{file.name} was changed by someone else since it was opened: ask the user whether to replace it (overwrite), or save to another path")
        _rebase(graph, file.parent)
        text = to_yaml(raw_from_graph(graph))
        project_from_graph(graph)                      # an invalid project is not written
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("# Saved by an embeddyn agent. Layout and instruments live in metadata.gui.\n" + text, encoding="utf-8")
        self.graph, self._stamp = load_graph(file), file.stat().st_mtime_ns
        return {"saved": str(file), "note": "the user can open it in the Lab: Open, then this path"}

    @tool("Take back the last change of the project.", {})
    def project_undo(self) -> dict[str, Any]:
        self._need()
        if not self._undo:
            raise ToolError("there is nothing to take back")
        self.graph = json.loads(self._undo.pop())
        self.changes += 1
        return {"undone": True, "changes_left": len(self._undo)}

    # parts --------------------------------------------------------------------------------------------------------
    @tool("Find parts in the catalog: motors, controllers, sensors, dev boards, sliders, scopes, 3-D bodies. Gives ids for part_info and part_add.",
          {"query": _s("a few words, e.g. 'dc motor' or 'slider'"), "category": _s("only this category")}, ("query",))
    def part_search(self, query: str, category: str = "") -> dict[str, Any]:
        words = re.findall(r"[a-z0-9]+", query.lower())
        rows, categories = [], set()
        for part in self._catalog():
            categories.add(part["category"])
            if category and part["category"].lower() != category.lower():
                continue
            name, rest = f"{part['id']} {part['name']}".lower(), f"{part['category']} {part.get('description') or ''}".lower()
            whole = re.findall(r"[a-z0-9]+", name)
            score = sum(4 * (w in whole) + 2 * (w in name) + (w in rest) for w in words)
            if score or not words:
                rows.append((-score, len(part["id"]), part))
        rows.sort(key=lambda r: r[:2])
        found = [{"id": p["id"], "name": p["name"], "category": p["category"], "about": _short(p.get("description"), 110)} for _, _, p in rows[:12]]
        return {"parts": found, "found": len(rows), **({} if found else {"categories": sorted(categories), "hint": "try one simpler word"})}

    @tool("Show one part of the catalog: its pins with units, and its parameters with their defaults.", {"id": _s("the part's id from part_search")}, ("id",))
    def part_info(self, id: str) -> dict[str, Any]:       # noqa: A002 - the name the model sees
        parts = {p["id"]: p for p in self._catalog()}
        if id not in parts:
            raise ToolError(f"there is no part {id!r} in the catalog. {_close(id, parts)}")
        part = parts[id]
        ports = part.get("ports") or []
        def pins(way: str) -> list[str]:
            return [p["name"] + (f" [{p['unit']}]" if p.get("unit") else "") for p in ports if p["direction"] == way][:60]
        out = {"id": id, "name": part["name"], "kind": part["kind"], "domain": part.get("domain"), "about": _short(part.get("description"), 700),
               "inputs": pins("in"), "outputs": pins("out")}
        if part.get("parameters"):
            out["parameters"] = part["parameters"]
        if part.get("settings"):
            out["settings"] = {k: v for k, v in part["settings"].items() if len(str(v)) < 300}
        return out

    @tool("Put a part of the catalog into the project. For a model of your own, give `model` instead of `part`.",
          {"part": _s("the part's id from part_search"), "name": _s("a short name in the project, e.g. motor; letters, digits and _"),
           "parameters": _o("values that differ from the defaults (part_info shows them)"), "settings": _o("for sliders, switches and instruments: e.g. {\"value\": 5, \"maximum\": 10}"),
           "model": _s("a plant class of your own: file.py:Class, relative to the project's folder"), "domain": {"type": "string", "enum": ["firmware", "electrical", "mechanical", "thermal", "environment"],
                                                                                                             "description": "only with model"}}, ("name",))
    def part_add(self, name: str, part: str = "", parameters: dict[str, Any] | None = None, settings: dict[str, Any] | None = None, model: str = "",
                 domain: str = "mechanical") -> dict[str, Any]:
        from ..mechatronics.gui.document import bus_node_id, instance_ports, valid_node_id
        from ..mechatronics.gui.parts import instantiate_part
        graph = self._need()
        if bool(part) == bool(model):
            raise ToolError("give either part (an id from part_search) or model (file.py:Class)")
        if not valid_node_id(name):
            raise ToolError(f"{name!r} is no valid name: letters, digits and _, starting with a letter")
        ids = {n["id"] for n in graph["nodes"]}
        if name in ids:
            raise ToolError(f"there is a part {name!r} already: take another name, or change it with part_set")
        catalog = {p["id"]: p for p in self._catalog()}
        if part and part not in catalog:
            raise ToolError(f"there is no part {part!r} in the catalog. {_close(part, catalog)}")

        def work() -> dict[str, Any]:
            if part and catalog[part]["kind"] == "bus":
                topic = catalog[part].get("topic") or name
                if bus_node_id(topic) in ids:
                    raise ToolError(f"the bus {topic} is in the project already")
                graph["nodes"].append({"id": bus_node_id(topic), "kind": "bus", "part": "bus", "label": topic, "topic": topic, "icon": "bus", "ports": []})
                self._place(graph["nodes"][-1:])
                self._regraph()
                return {"added": bus_node_id(topic), "next": "connect event pins of boards to it"}
            if model:
                if self.hosted:
                    raise ToolError("a model file of your own can be added through the MCP server, not here: take a part of the catalog")
                file = self._root() / model.partition(":")[0]
                if model.partition(":")[0].endswith(".py") and not file.is_file():
                    raise ToolError(f"there is no file {file}: write the plant class first (skill python-plant)")
                spec: dict[str, Any] = {"domain": domain, "model": model, "options": {"backend": "python", "parameters": {}, "inputs": {}, "outputs": {}}}
                node = {"id": name, "kind": "instance", "part": "python", "label": name, "icon": "gear", "domain": domain, "section": "instances", "spec": spec,
                        "ports": instance_ports(spec, self._root(), graph["signals"], [])}
                if not node["ports"]:
                    raise ToolError(f"{model} could not be loaded, or it has no `inputs` and `outputs`: see the skill python-plant")
                made: dict[str, Any] = {"node": node, "signals": {}, "companions": []}
                for port in node["ports"]:                  # as a part of the catalog: every output is a signal, so that runs record it
                    if port["direction"] == "out" and port.get("mappable") and port.get("kind") != "event":
                        port["signal"] = spec["options"]["outputs"][port["name"]] = f"{name}.{port['name']}"
                        made["signals"][port["signal"]] = {"domain": domain, "unit": port.get("unit") or "", "initial": 0.0}
            elif catalog[part].get("made") == "system":
                return self._system(part, bool(parameters or settings))
            else:
                made = instantiate_part(part, name, self._root(), graph["signals"])
                node = made["node"]
            node.pop("x", None), node.pop("y", None)
            node["label"] = name
            graph["signals"].update(made.get("signals") or {})
            graph["nodes"].append(node)
            self._place([node])
            beside = []
            for extra in made.get("companions") or []:       # a dev board comes with its LEDs, buttons and console
                extra = dict(extra)
                dx, dy = extra.pop("dx", 0), extra.pop("dy", 0)
                taken, wanted, k = {n["id"] for n in graph["nodes"]}, extra["id"], 1
                while extra["id"] in taken:
                    k += 1
                    extra["id"] = f"{wanted}{k}"
                extra.update(x=node["x"] + dx, y=node["y"] + dy)
                graph["nodes"].append(extra)
                beside.append(extra["id"])
            if parameters or settings:
                self._apply(node, parameters or {}, settings or {}, "")
            if beside or any(p.get("kind") == "event" and p.get("signal") for p in node["ports"]):
                self._regraph()
            node = self._node(name)
            return {"added": name, **self._describe(node, self._sources()), **({"also_added": beside} if beside else {})}
        return self._edit(work)

    def _system(self, part: str, more: bool) -> dict[str, Any]:
        """A system comes as all its parts, wired: they are named after it."""
        from ..mechatronics.gui.systemparts import place
        if more:
            raise ToolError("a system has no values of its own once it is placed: place it, then change its parts with part_set")
        done = place(self._need(), part)
        self.graph = done["graph"]
        return {"added": done["name"], "parts": done["made"][:MANY], "note": "a system: each of its parts stands in the project under its own name; project_show shows them", **({"notes": done["notes"]} if done["notes"] else {})}

    def _place(self, nodes: list[dict[str, Any]]) -> None:
        """Beside the parts of its kind: in the column of its domain, below what is there."""
        from ..mechatronics.gui.document import _place
        graph = self._need()
        for node in nodes:
            _place([node], {})
            height = lambda n: 60 + 22 * max(1, len(n.get("ports") or []))       # noqa: E731
            below = [n["y"] + height(n) + 40 for n in graph["nodes"] if n is not node and abs(n.get("x", 0) - node["x"]) < 260]
            if below:
                node["y"] = max(below)

    def _apply(self, node: dict[str, Any], parameters: dict[str, Any], settings: dict[str, Any], firmware: str) -> None:
        from ..mechatronics.gui.document import instance_ports
        graph = self._need()
        if settings:
            if node["kind"] == "instance":
                raise ToolError(f"{node['id']} has parameters, not settings")
            held = node.setdefault("settings", {})
            unknown = [k for k in settings if k not in held]
            if unknown and node["kind"] == "source":
                raise ToolError(f"{node['id']} has no setting {unknown[0]!r}. {_close(unknown[0], held)}")
            held.update(settings)
        if parameters:
            if node["kind"] != "instance":
                raise ToolError(f"{node['id']} has settings, not parameters")
            options = node["spec"].setdefault("options", {})
            known = self._defaults(node)
            unknown = [k for k in parameters if known and k not in known and k not in (options.get("parameters") or {})]
            if unknown:
                raise ToolError(f"{node['id']} has no parameter {unknown[0]!r}. {_close(unknown[0], known)}")
            for key, value in parameters.items():
                if isinstance(known.get(key), (int, float)) and not isinstance(known[key], bool) and isinstance(value, str) and not value.startswith("@"):
                    try:
                        parameters = {**parameters, key: float(value)}
                    except ValueError:
                        raise ToolError(f"{key} must be a number in the unit of its default ({known[key]}), not {value!r}") from None
            options["parameters"] = {**(options.get("parameters") or {}), **parameters}
        if firmware:
            options = node["spec"].setdefault("options", {}) if node["kind"] == "instance" else {}
            if options.get("backend") != "renode":
                raise ToolError(f"{node['id']} runs no firmware")
            if not (self._root() / Path(firmware).expanduser()).is_file():
                raise ToolError(f"there is no file {firmware} (looked for in {self._root()})")
            options["firmware"] = firmware
        if node["kind"] == "instance":
            links = [{"source": w["signal"], "target": w["target_signal"]} for w in graph["wires"] if w["kind"] == "coupling"]
            node["ports"] = instance_ports(node["spec"], self._root(), graph["signals"], links)

    @tool("Change values of a part in the project: parameters of a model, settings of a slider, switch or instrument, or the firmware of a board.",
          {"name": _s("the part's name in the project"), "parameters": _o("new values, e.g. {\"kp\": 0.4}"), "settings": _o("new settings, e.g. {\"value\": 100}"),
           "firmware": _s("an .elf or .hex file for a board, relative to the project's folder")}, ("name",))
    def part_set(self, name: str, parameters: dict[str, Any] | None = None, settings: dict[str, Any] | None = None, firmware: str = "") -> dict[str, Any]:
        node = self._node(name)
        if not (parameters or settings or firmware):
            raise ToolError("give parameters, settings or firmware")

        def work() -> dict[str, Any]:
            self._apply(node, parameters or {}, settings or {}, firmware)
            return {"changed": name, **({"parameters": parameters} if parameters else {}), **({"settings": settings} if settings else {}), **({"firmware": firmware} if firmware else {})}
        return self._edit(work)

    @tool("Take a part and its wires out of the project.", {"name": _s("the part's name in the project")}, ("name",))
    def part_remove(self, name: str) -> dict[str, Any]:
        node, graph = self._node(name), self._need()

        def work() -> dict[str, Any]:
            if node["kind"] == "bus":
                topic = node.get("topic") or node["label"]
                for other in graph["nodes"]:
                    for port in list(other.get("ports") or []):
                        if port.get("kind") == "event" and port.get("signal") == topic:
                            self._set_event(other, port, None)
            for wire in [w for w in graph["wires"] if name in (w["source"]["node"], w["target"]["node"])]:
                self._drop_wire(wire)
            graph["nodes"] = [n for n in graph["nodes"] if n["id"] != name]
            used = {p.get("signal") for n in graph["nodes"] for p in n.get("ports") or []} | {w.get("target_signal") for w in graph["wires"]}
            for signal in [s for s in graph["signals"] if s.startswith(f"{name}.") and s not in used]:
                del graph["signals"][signal]
            if node["kind"] == "bus":
                self._regraph()
            return {"removed": name}
        return self._edit(work)

    # machines -----------------------------------------------------------------------------------------------------
    @tool("Make a digital twin of a whole machine from its CAD (a STEP, zip or GLB assembly, or the folder of its repository) and the settings of its firmware (Klipper's printer.cfg, or what Grbl "
          "lists for $$). It finds the moving links, joints, travel, motors and boards, lays cables, and lets an emulated controller run it. Call it first without `save`, read `look_at` and correct with "
          "`links`, `joints` and `flip`; give all corrections again each time. Then call it with save=true: it becomes a part for part_add. Read the skill import-a-machine first.",
          {"path": _s("the CAD file or folder, as the user gave it"), "name": _s("what the machine is called"), "settings": _s("the firmware's settings file; empty: one in the folder is taken"),
           "control": {"type": "string", "enum": ["auto", "klipper", "grbl", "sweep"], "description": "who runs it; sweep moves every joint to and fro"},
           "links": _o('assemblies that are in the wrong link: {"/machine/Head:1": "head"}; "" leaves one out'),
           "joints": _o('what is wrong with a joint, or a new one: {"door": {"parent": "frame", "joint": "hinge", "axis": "y", "low": 0, "high": 90}}'),
           "programs": _o('what runs on a board, by its id in `programmable`: {"panel": {"chip": "STM32F405", "firmware": "/path/panel.elf"}, "card": {"kind": "fpga", "design": "/path/of/verilog"}}; "runs": "motion" is the board that moves the axes'),
           "wires": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}, "description": 'pins of boards that are joined: [["panel.usart1", "tool.usart1"]]'},
           "flip": _list("axes (x, y) whose zero is at the other end"), "save": {"type": "boolean", "description": "write it to the library"}, "wait_seconds": _n("how long to wait, 90 if empty; a large STEP file takes minutes")}, ("path",))
    def machine_import(self, path: str, name: str = "", settings: str = "", control: str = "auto", links: dict[str, str] | None = None, joints: dict[str, Any] | None = None, flip: list[str] | None = None, programs: dict[str, Any] | None = None, wires: list[list[str]] | None = None,
                       save: bool = False, wait_seconds: float = 90) -> dict[str, Any]:
        from ..mechatronics.gui import machineimport
        try:
            begun = machineimport.start({"path": path, "name": name, "settings": settings or None, "control": control, "links": links or {}, "joints": joints or {}, "flip": flip or [], "programs": programs or {}, "wires": wires or []}, save)
        except (ValueError, OSError) as error:
            raise ToolError(str(error)) from error
        return self._imported(begun["cad"], wait_seconds)

    @tool("How far the import of a machine is, when machine_import said that it is still at work.", {"cad": _s("`cad` from the answer of machine_import"), "wait_seconds": _n("how long to wait, 90 if empty")}, ("cad",))
    def machine_import_state(self, cad: str, wait_seconds: float = 90) -> dict[str, Any]:
        return self._imported(cad, wait_seconds)

    def _imported(self, cad: str, wait: float) -> dict[str, Any]:
        from ..mechatronics.gui import machineimport
        until = time.monotonic() + max(1.0, min(float(wait), 600.0))
        try:
            while (now := machineimport.state(cad))["state"] == "working" and time.monotonic() < until and not self.stopping():
                time.sleep(0.3)
        except ValueError as error:
            raise ToolError(str(error)) from error
        if now["state"] == "failed":
            raise ToolError(now["said"])
        if now["state"] == "working":
            return {"cad": cad, "state": "working", "at": now["said"], "next": "call machine_import_state with this cad"}
        found = now["found"]
        out = {"cad": cad, "state": "saved" if now["result"] else "a draft: nothing is saved yet", "name": found["name"], "control": found["control"], "settings": found["settings"] or "none: usual values", "size_mm": found["size"],
               "links": [{k: v for k, v in q.items() if v not in (None, "")} for q in found["links"]], "axes": found["axes"], "programmable": [{k: v for k, v in q.items() if k in ("id", "name", "kind", "chip", "runs", "says") and v} for q in found["boards"]], "look_at": found["notes"], "warnings": [_short(w) for w in found["warnings"][:6]],
               "devices": [f"{q['kind']}: {q['name']} on {q['link']}" for q in found["devices"]][:MANY], "cables": len(found["cables"]),
               "assemblies": [{"path": q["path"], "link": "several" if q["link"] == "*" else q["link"] or "left out", "bodies": q["bodies"]} for q in found["tree"] if q["level"] > 0][:MANY]}
        if now["result"]:
            Workbench._parts = (-math.inf, [])                    # the new part is in the catalog at once
            out.update(part=now["result"]["part"], folder=now["result"]["folder"], next="part_add with this part puts the whole machine into the project")
        return out

    # wires --------------------------------------------------------------------------------------------------------
    @tool("Connect an output to an input. A wire that was on the input is replaced. Different units that embeddyn knows are converted by themselves.",
          {"source": _s("the output, as part.pin, e.g. pi.output"), "target": _s("the input, as part.pin, e.g. motor.voltage"), "gain": _n("multiply by this on the way"),
           "offset": _n("add this on the way"), "delay_steps": {"type": "integer", "description": "steps of delay; 1 closes a feedback loop cleanly"}}, ("source", "target"))
    def connect(self, source: str, target: str, gain: float | None = None, offset: float | None = None, delay_steps: int = 0) -> dict[str, Any]:
        from ..mechatronics.gui.document import unit_conversion
        graph = self._need()
        try:
            (a, out), (b, into) = self._pin(source, "out"), self._pin(target, "in")
        except ToolError:
            try:                                          # given the wrong way round
                (a, out), (b, into) = self._pin(target, "out"), self._pin(source, "in")
            except ToolError:
                a = b = None                              # type: ignore[assignment]
            if a is None:
                raise
        if a["id"] == b["id"]:
            raise ToolError("a part cannot feed itself directly")
        ends = {"source": {"node": a["id"], "port": out["name"]}, "target": {"node": b["id"], "port": into["name"]}}
        said = f"{a['id']}.{out['name']} -> {b['id']}.{into['name']}"

        def event() -> dict[str, Any]:
            if out.get("kind") != into.get("kind"):
                raise ToolError("a pin of a bus (CAN, UART, radio) goes to a bus or to the same kind of pin, not to a plain signal")
            if out["name"].startswith("uart:") or into["name"].startswith("uart:"):
                raise ToolError("a UART console goes to a serial monitor, not to a bus")
            topic = out.get("signal") if a["kind"] == "bus" else into.get("signal") if b["kind"] == "bus" else out.get("signal") or into.get("signal") or f"{a['id']}.{out.get('event') or 'tx'}"
            self._set_event(a, out, topic)
            self._set_event(b, into, topic)
            self._regraph()
            return {"connected": said, "bus": topic}

        def work() -> dict[str, Any]:
            nonlocal gain, offset
            if "event" in (out.get("kind"), into.get("kind")) and b["kind"] != "instrument":
                return event()
            if not out.get("signal"):
                if a["kind"] != "instance" or not out.get("mappable"):
                    raise ToolError(f"{a['id']}.{out['name']} has no signal")
                name = f"{a['id']}.{re.sub(r'[^A-Za-z0-9_]+', '_', out['name']).rstrip('_')}"
                out["signal"] = name
                a["spec"]["options"].setdefault("outputs", {})[out["name"]] = name
                graph["signals"].setdefault(name, {"domain": a.get("domain") or "environment", "unit": out.get("unit") or "", "initial": 0})
            signal, note = out["signal"], ""
            fixed = into.get("signal") if not into.get("mappable") else None
            for wire in [w for w in graph["wires"] if w["kind"] != "schematic" and w["target"] == ends["target"]]:
                self._drop_wire(wire)
            wire: dict[str, Any]
            if b["kind"] in ("instrument", "scene"):
                into["signal"] = signal
                wire = {"kind": "probe", "signal": signal}
            else:
                units = tuple((p.get("unit") or "").replace("·", "*") for p in (out, into))
                if gain is None and offset is None and all(units) and units[0] != units[1]:
                    found = unit_conversion(*units)
                    if found is None:
                        note = f"the units differ ({units[0]} into {units[1]}) and embeddyn knows no conversion: give a gain if one is needed"
                    else:
                        gain, offset = found[0], found[1] or None
                        note = f"converted from {units[0]} to {units[1]}"
                changed = {k: v for k, v in (("gain", gain), ("offset", offset), ("delay_steps", int(delay_steps) or None)) if v is not None}
                if into.get("mappable") and not changed:
                    into["signal"] = signal
                    b["spec"]["options"].setdefault("inputs", {})[into["name"]] = signal
                    into["unit"] = into.get("unit") or out.get("unit") or ""
                    wire = {"kind": "net", "signal": signal}
                else:
                    if into.get("mappable"):               # a signal of its own, that the coupling writes
                        fixed = f"{b['id']}.{re.sub(r'[^A-Za-z0-9_]+', '_', into['name']).rstrip('_')}"
                        into["signal"] = fixed
                        b["spec"]["options"].setdefault("inputs", {})[into["name"]] = fixed
                        graph["signals"].setdefault(fixed, {"domain": b.get("domain") or "environment", "unit": into.get("unit") or "", "initial": 0})
                    if not fixed:
                        raise ToolError(f"{b['id']}.{into['name']} has no signal that could be driven")
                    wire = {"kind": "net", "signal": signal} if fixed == signal else {"kind": "coupling", "signal": signal, "target_signal": fixed, "spec": changed}
            graph["wires"].append({"id": self._wire_id(), **wire, **ends})
            return {"connected": said, "signal": signal, **({"by": wire["spec"]} if wire.get("spec") else {}), **({"note": note} if note else {})}
        return self._edit(work)

    @tool("Take the wire off an input.", {"target": _s("the input, as part.pin")}, ("target",))
    def disconnect(self, target: str) -> dict[str, Any]:
        node, port = self._pin(target, "in")

        def work() -> dict[str, Any]:
            if port.get("kind") == "event" and node["kind"] == "instance":
                self._set_event(node, port, None)
                self._regraph()
                return {"disconnected": target}
            wires = [w for w in self._need()["wires"] if w["target"] == {"node": node["id"], "port": port["name"]}]
            if not wires:
                raise ToolError(f"nothing is connected to {target}")
            for wire in wires:
                self._drop_wire(wire)
            return {"disconnected": target}
        return self._edit(work)

    # runs ---------------------------------------------------------------------------------------------------------
    @tool("Run the open project as a simulation and wait for its end. Gives the metrics and, for each signal, its first, last, smallest and largest value. "
          "The run is kept; read_run shows more of it.",
          {"duration_seconds": _n("simulated time; without it the project's own"), "inputs": _o("values of sliders and switches for this run only, e.g. {\"target\": 50}"),
           "parameters": _o("other parameters of parts for this run only, to try them: {\"pi\": {\"kp\": 0.02}}"),
           "signals": _list("only these signals in the answer"), "wait_seconds": _n("give up after this much real time (default 120)")})
    def run(self, duration_seconds: float | None = None, inputs: dict[str, Any] | None = None, signals: list[str] | None = None, wait_seconds: float = 120.0,
            parameters: dict[str, Any] | None = None) -> dict[str, Any]:
        from ..mechatronics.gui.session import RunSession
        graph = copy.deepcopy(self._need())
        tried = {}
        if parameters:
            held, self.graph = self.graph, graph            # on a copy: the project keeps its values
            try:
                for name, values in parameters.items():
                    if not isinstance(values, dict):
                        raise ToolError('parameters are given part by part, e.g. {"pi": {"kp": 0.02}}')
                    node = self._node(name)
                    usual = {**self._defaults(node), **(((node.get("spec") or {}).get("options") or {}).get("parameters") or {})}
                    self._apply(node, values, {}, "")
                    tried.update({f"{name}.{k}": {"tried": v, "in_the_project": usual.get(k)} for k, v in values.items()})
            finally:
                self.graph = held
        if self._busy is not None and self._busy():
            raise ToolError("the user has a run going in the Lab: wait until it has ended, or ask the user to stop it")
        if not any(n["kind"] == "instance" for n in graph["nodes"]):
            raise ToolError("the project has no part that simulates anything: add one with part_add")
        if duration_seconds is not None and not duration_seconds > 0:
            raise ToolError("duration_seconds must be larger than 0")
        from ..mechatronics.gui.hardware import by_hand
        session = RunSession(by_hand(graph), duration=duration_seconds)    # only a person lets a run drive real hardware
        sliders = {n["id"]: n["ports"][0]["signal"] for n in graph["nodes"] if n["kind"] == "source" and n.get("ports") and n["ports"][0].get("signal")}
        for key, value in (inputs or {}).items():
            signal = sliders.get(key, key)
            if signal not in graph["signals"]:
                raise ToolError(f"there is no slider, switch or signal {key!r}. {_close(key, [*sliders, *graph['signals']])}")
            session.force(signal, float(value))
        if self._launch is not None:
            self._launch(session)                       # the Lab shows it like one of its own
        else:
            if self.history.place is not None:
                session.history = self.history
            session.start()
        self._session = session
        until = time.monotonic() + max(1.0, float(wait_seconds))
        while session._thread.is_alive() and time.monotonic() < until and not self.stopping():
            session.join(0.1)
        late = session._thread.is_alive()
        if late:
            session.stop()
            session.join(15)
        out = self._result(session.id, signals, None, None, 0)
        if tried:
            out = {"only_for_this_run": tried, **out}        # said with the result, so that nobody mixes up which run had what
        if late:
            out["note"] = "stopped by the user" if self.stopping() else f"stopped after {wait_seconds:g} s of real time: use a shorter duration_seconds or a longer wait_seconds"
        return out

    def _record(self, run: str) -> tuple[dict[str, Any], Any, list[dict[str, Any]]]:
        import numpy as np
        session = self._session
        if session is not None and run in ("", "last", session.id):
            names = list(session.names)
            rows = np.array(session.rows, dtype=float) if session.rows else np.zeros((0, 1 + len(names)))
            return ({"id": session.id, "status": session.status, "error": session.error, "names": names, "units": session.units, "metrics": session.metrics,
                     "log": session.log}, rows, session.events)
        if run in ("", "last"):
            held = self.history.listing()["runs"]
            if not held:
                raise ToolError("nothing has been run yet: call run")
            run = held[0]["id"]
        record = self.history.get(run)
        return record, self.history.rows(run), []

    def _result(self, run: str, signals: list[str] | None, start: float | None, end: float | None, points: int) -> dict[str, Any]:
        import numpy as np
        record, rows, events = self._record(run)
        names = list(record["names"])
        out: dict[str, Any] = {"run": record["id"], "status": record["status"]}
        if record.get("error"):
            out["error_in_run"] = _short(record["error"], 700)
            out["next"] = "read the message; project_check and the skill find-faults help"
        if record.get("metrics"):
            out["metrics"] = record["metrics"]
        if not len(rows):
            return out
        chosen = []
        for name in signals or names:
            if name not in names:
                raise ToolError(f"the run has no signal {name!r}. {_close(name, names)}")
            chosen.append(name)
        t = rows[:, 0]
        keep = (t >= (start if start is not None else -math.inf)) & (t <= (end if end is not None else math.inf))
        if not keep.any():
            raise ToolError(f"the run has no samples there: it goes from {t[0]:g} to {t[-1]:g} s")
        rows, t = rows[keep], t[keep]
        out["seconds"] = [float(t[0]), float(t[-1])]
        table = {}
        for name in chosen[:MANY]:
            values = rows[:, 1 + names.index(name)]
            good = values[np.isfinite(values)]
            unit = str((record.get("units") or {}).get(name) or "")
            key = f"{name} [{unit}]" if unit else name
            if not len(good):
                table[key] = "no number"
            elif good.min() == good.max():
                table[key] = f"stays at {good[0]:.5g}"
            else:
                table[key] = f"first {good[0]:.5g}, last {good[-1]:.5g}, min {good.min():.5g}, max {good.max():.5g}, mean {good.mean():.5g}"
        out["signals"] = table
        if len(chosen) > MANY:
            out["more_signals"] = f"{len(chosen) - MANY} more: name the ones you need"
        if points and chosen:
            at = np.unique(np.linspace(0, len(t) - 1, max(2, min(int(points), 60))).round().astype(int))
            out["samples"] = {"time": t[at].tolist(), **{n: rows[at, 1 + names.index(n)].tolist() for n in chosen[:6]}}
        text: dict[str, list[str]] = {}
        for item in events:
            if isinstance(item.get("payload"), str) and len(item["payload"]) < 400:
                text.setdefault(str(item["topic"]), []).append(item["payload"].rstrip())
        if text:
            out["text_output"] = {k: v[-12:] for k, v in list(text.items())[:6]}
        return out

    @tool("Read a run again: chosen signals, a stretch of time, and samples along it.",
          {"run": _s("the run's id from run or run_list; without it the last one"), "signals": _list("the signals to read"), "start": _n("from this time (s)"),
           "end": _n("to this time (s)"), "points": {"type": "integer", "description": "how many samples of each signal, up to 60 (default 12; six signals at most)"}})
    def read_run(self, run: str = "", signals: list[str] | None = None, start: float | None = None, end: float | None = None, points: int = 12) -> dict[str, Any]:
        return self._result(run, signals, start, end, points if signals else 0)

    @tool("List the runs that were kept, the newest first.", {"query": _s("only runs of projects with this word")})
    def run_list(self, query: str = "") -> dict[str, Any]:
        rows = [r for r in self.history.listing()["runs"] if query.lower() in f"{r.get('title')} {r.get('name')} {r.get('note')}".lower()]
        return {"runs": [{"id": r["id"], "project": r.get("title"), "started": str(r.get("started"))[:19], "status": r.get("status"), "seconds": r.get("seconds"),
                          **({"name": r["name"]} if r.get("name") else {}), **({"metrics": dict(list(r["metrics"].items())[:6])} if r.get("metrics") else {})} for r in rows[:15]],
                "kept": len(rows)}

    @tool("A production hall: when its orders are ready, how many tools they take, what holds it up and what changes would do. Without a name: the saved halls. "
          "To make or change one, write its file: hall_example gives one with all fields.",
          {"name": _s("a saved hall, or the path of a .hall.yaml file")})
    def hall(self, name: str = "") -> dict[str, Any]:
        from pathlib import Path

        from ..mechatronics.gui import hall as halls
        from ..mechatronics.hall import study
        if not name:
            return {"halls": halls.names(), "folder": str(halls.folder())}
        path = Path(name) if name.endswith((".yaml", ".yml")) else halls.path_of(name)
        return {"estimate": study.lines(study.study(halls.read(path), path.parent))}

    @tool("Cryostats: MRI magnets, dilution refrigerators for quantum computers, 4 K cryostats, dewars. Nothing given: the ready and the saved ones. `name`: its temperatures, heat loads, magnet, cool-down, "
          "checks; `design` (a document as `name` with `document` shows it) works out one that is given. `steps`: how to build it. `parts`: its material list. `drawings`: writes workshop drawings (SVG) and flat parts (DXF) of a closed 4 K cryostat into this folder and says what does not fit. `save` keeps a given design under this name.",
          {"name": _s("a ready design such as mri, dilution or dry, a saved one, or a .cryo.yaml file"), "design": {"type": "object"}, "document": {"type": "boolean"}, "steps": {"type": "boolean"}, "parts": {"type": "boolean"}, "drawings": _s("a folder for its drawings"), "save": _s("a name to save `design` under")})
    def cryo(self, name: str = "", design: dict[str, Any] | None = None, document: bool = False, steps: bool = False, parts: bool = False, drawings: str = "", save: str = "") -> dict[str, Any]:
        from pathlib import Path

        from ..mechatronics.cryo import drawings as sheets
        from ..mechatronics.cryo import ready, study
        from ..mechatronics.gui import cryo as lab
        if not name and not design:
            return {"ready": ready.cards(), "saved": lab.names(), "folder": str(lab.folder())}
        doc = design or (ready.design(name) if name in ready.READY else lab.read(Path(name) if name.endswith((".yaml", ".yml")) else lab.path_of(name)))
        if document:
            return {"design": doc}
        found = study.study(doc)
        out: dict[str, Any] = {"report": study.report(found)}
        if steps:
            out["steps"] = found["steps"]
        if parts:
            out["parts"] = [{k: p[k] for k in ("what", "material", "size", "amount", "unit", "price")} for p in found["parts"]]
        if drawings:
            files, folder = sheets.files(doc), Path(drawings)
            folder.mkdir(parents=True, exist_ok=True)
            for file, text in files.items():
                (folder / file).write_text(text, encoding="utf-8", newline="")
            out["drawings"] = {"folder": str(folder), "files": list(files), "does_not_fit": sheets.geometry(doc)["problems"]}
        if save:
            out["saved"] = lab.do({"do": "save", "name": save, "design": doc})
        return out

    @tool("Mechanical watches: train, lever escapement, balance, springs. Nothing given: the examples and the saved ones. `name`: its numbers and warnings. `settings`: changes to it, by setting name; `fields` shows the names, "
          "values and limits of all settings. `find`: looks for a train of so many beats an hour that runs `reserve` hours. `then`: fit (balance to the power), arrange (places of the parts), regulate (rate to zero), in this order. "
          "`strength`: stress and safety of teeth, arbors, springs and the balance in a knock, weakest first. `files`: writes parts, parts list or sound. `save`: keeps it under this name for the Lab.",
          {"name": _s("an example, a saved watch or a .watch.json file"), "settings": {"type": "object"}, "fields": {"type": "boolean"}, "find": _n("beats an hour, such as 18000, 21600 or 28800"), "reserve": _n("hours, 40 if not given"),
           "then": {"type": "array", "items": {"type": "string", "enum": ["fit", "arrange", "regulate"]}}, "strength": {"type": "boolean"}, "files": _s("a file that ends in .zip (STL), .step, .dxf, .svg, .csv or .wav"), "save": _s("a name; a watch that is there already is not replaced")})
    def watch(self, name: str = "", settings: dict[str, Any] | None = None, fields: bool = False, find: float = 0, reserve: float = 40, then: list[str] | None = None, strength: bool = False, files: str = "", save: str = "") -> dict[str, Any]:
        from pathlib import Path

        from ..mechatronics.gui import watch as lab
        from ..mechatronics.watch import design, wizard
        from ..mechatronics.watch import files as writing
        if not any((name, settings, fields, find)):
            return {"examples": list(design.EXAMPLES), "saved": lab.names(), "folder": str(lab.folder())}
        doc = design.new() if not name else design.example(name) if name in design.EXAMPLES else lab.read(Path(name) if name.endswith(".json") else lab.path_of(name))
        now = dict(doc.get("settings") or {})
        out: dict[str, Any] = {}
        if find:
            plans = wizard.plans({"beats": find, "reserve": reserve, "leaves": 7}, now)
            now, out["trains"] = dict(plans[0]["settings"]), [q["title"] for q in plans[:5]]
        known = {f["name"]: f for f in design.FIELDS}
        for key in settings or {}:
            if key not in known:
                raise ValueError(f"there is no setting {key!r}. {_close(key, known)}")
        now.update(settings or {})
        doc = {**doc, "settings": now}
        if fields:
            return {"fields": {f["name"]: " ".join(str(v) for v in (f["title"] + ":", now.get(f["name"], f["first"]), f.get("unit") or "", "of " + ", ".join(o[0] for o in f["options"]) if f["type"] == "choice" else f"({f['low']} to {f['high']})") if v != "") for f in design.FIELDS}}
        for step in [s for s in ("fit", "arrange", "regulate") if s in (then or ()) or (find and s != "regulate")]:
            now.update(lab.do({"do": step, "design": doc})["settings"])
        made = design.Watch(doc)
        state, course = made.at(), made.reserve(40)
        out["numbers"] = {g["title"]: {a: [v, u] if u else v for a, v, u in g["rows"]} for g in lab._plain(design.facts(made, state, course))}
        out["notes"] = [f"{n['level']}: {n['text']} (setting {n['field']})" for n in design.notes(made, state)]
        if find or then:
            out["settings"] = now
        if strength:
            found = lab.strong(doc)
            if not found["ready"]:
                if found["build"]["state"] in ("", "done"):
                    lab.build()
                out["strength"] = found["build"]["error"] or "SolidCraft's solvers are being built, which takes some minutes: ask again later"
            else:
                out["strength"] = [{"part": q["title"], "state": {"near": "close to its limit", "bad": "too weak"}.get(q["state"], q["state"]), "safety": q["safety"] and round(q["safety"], 2), "stress_MPa": q["stress"] and round(q["stress"], 1), "limit": q["limit"],
                                    "load": q["load"], "setting": q["setting"], **{k: q[k] for k in ("note", "error") if k in q}} for q in sorted(found["rows"], key=lambda q: q["safety"] or 0)]
        if files:
            to = Path(files).expanduser()
            data, _ = writing.write({**doc, "name": doc.get("name") or to.stem}, "stl" if to.suffix.lower() == ".zip" else to.suffix.lower().lstrip("."), None, 1)
            if to.exists():
                raise ValueError(f"{to} is there already: give another name")
            to.write_bytes(data)
            out["written"] = str(to)
        if save:
            kept = lab.do({"do": "save", "design": doc, "name": save, "over": False})
            if kept.get("exists"):
                raise ValueError(f"there is a watch {save!r} already: give another name")
            out["saved"] = kept["saved"]
        return out

    @tool("FPV drones and their tracks. Nothing given: the lists. `build` (a drone's document, or its name): weight, thrust, speed, flight time. `track` (its document, or its name): the autopilot flies it "
          "and says its time or where it failed. The lists show what a document looks like; `save` keeps a document that was given.",
          {"build": {"type": ["object", "string"]}, "track": {"type": ["object", "string"]}, "save": {"type": "boolean"}})
    def drone(self, build: Any = None, track: Any = None, save: bool = False) -> dict[str, Any]:
        from ..mechatronics.gui import drone as lab
        if not build and not track:
            found = lab.do({"do": "list"})
            return {"tracks": [{k: t.get(k) for k in ("id", "name", "text", "place", "problem")} | {"gates": len(t.get("gates", []))} for t in found["tracks"]], "drones": found["drones"],
                    "parts": {k: list(v) for k, v in found["parts"].items()}, "example_track": next(t for t in found["tracks"] if t["id"] == "oval")}
        out: dict[str, Any] = {}
        if build:
            doc = lab._build(build)
            out["build"] = lab.do({"do": "build", "drone": doc})["about"]
            if save and isinstance(build, dict):
                out["saved_drone"] = lab.do({"do": "save", "drone": doc})["saved"]["id"]
        if track:
            doc = lab._track(track)
            out["flown"] = {k: v for k, v in lab.do({"do": "prove", "track": doc, "drone": build}).items() if k != "way"}
            if save and isinstance(track, dict):
                out["saved_track"] = lab.do({"do": "save", "track": doc})["saved"]["id"]
        return out

    @tool("CDs, DVDs and Blu-rays in an emulated writer. Without a name: the discs and the kinds. `new`: take a new disc of a kind. `burn`: files or folders to write, at `speed`. "
          "`check`: how well it is written, from the inside to the rim, and what reading could not correct. `files`: what is on it.",
          {"name": _s("a disc"), "new": _s("a kind, for example cd-r"), "burn": {"type": "array", "items": {"type": "string"}}, "speed": {"type": "number"}, "check": {"type": "boolean"}, "files": {"type": "boolean"}})
    def disc(self, name: str = "", new: str = "", burn: list[str] | None = None, speed: float = 0, check: bool = False, files: bool = False) -> dict[str, Any]:
        import time as clock

        from ..mechatronics.gui import discs as lab
        if not name:
            found = lab.do({"do": "list"})
            return {"discs": found["discs"], "kinds": [{k: m[k] for k in ("key", "name", "speeds", "bytes")} for m in found["media"]]}

        def wait() -> dict[str, Any]:
            until = clock.monotonic() + 240
            while not (work := lab.do({"do": "frame", "name": name})["work"])["done"]:
                if clock.monotonic() > until:
                    raise ValueError("it is still going on: ask again later")
                clock.sleep(0.2)
            if work["problem"]:
                raise ValueError(work["problem"])
            return work
        out: dict[str, Any] = {}
        if new:
            lab.do({"do": "new", "name": name, "medium": new})
        if burn:
            lab.do({"do": "burn", "name": name, "source": "files", "paths": burn, "pace": 5000, "settings": {"speed": speed} if speed else {}})
            out["burn"] = wait().get("log")
        if check:
            lab.do({"do": "scan", "name": name, "points": 10})
            out["check"] = wait()["rows"]
        if files:
            out["files"] = lab.do({"do": "files", "name": name})["files"][:200]
        about = lab.do({"do": "open", "name": name})["disc"]
        return {**out, "disc": {k: about[k] for k in ("name", "kind", "used", "free", "closed", "ruined", "tracks")}}

    @tool("Floppies in an emulated drive. Without a name: the floppies and the kinds. `new`: take a new, formatted one of a kind. `add`: files or folders to copy to it. "
          "`check`: read every track, and tell what cannot be read. `files`: what is on it. `save`: a path for an image of it.",
          {"name": _s("a floppy"), "new": _s("a kind, for example 3.5-hd"), "add": {"type": "array", "items": {"type": "string"}}, "check": {"type": "boolean"}, "files": {"type": "boolean"}, "save": _s("path of an image file to write")})
    def floppy(self, name: str = "", new: str = "", add: list[str] | None = None, check: bool = False, files: bool = False, save: str = "") -> dict[str, Any]:
        from ..mechatronics.gui import floppies as lab
        if not name:
            found = lab.do({"do": "list"})
            return {"floppies": found["disks"], "kinds": [{k: m[k] for k in ("key", "name", "bytes")} for m in found["media"]]}
        out: dict[str, Any] = {}
        if new:
            lab.do({"do": "new", "name": name, "medium": new})
        if add:
            lab.do({"do": "add", "name": name, "paths": add})
        if check:
            out["not_well_read"] = [r for r in lab.drive.scan(lab.disks.find(name)) if r["bad"] or r["weak"]]
        if save:
            out["saved"] = lab.do({"do": "save", "name": name, "path": save})
        about = lab.do({"do": "open", "name": name})["disk"]
        if files:
            out["files"] = about["files"][:200]
        return {**out, "floppy": {k: about[k] for k in ("name", "kind", "free", "protect", "lost", "why")}}

    @tool("The example of a production hall as YAML, with machines, people, shifts, programs, tools and orders. `which`: shop, or heavy for large CNC machines and lasers with cranes and with people who walk, rest, tire, learn and make mistakes.",
          {"which": {"type": "string", "enum": ["shop", "heavy"]}})
    def hall_example(self, which: str = "shop") -> dict[str, Any]:
        import yaml

        from ..mechatronics.hall import ready
        return {"yaml": yaml.safe_dump(ready.of(which), sort_keys=False, allow_unicode=True)}

    @tool("A study of a quieter blower: its fans and how much louder or quieter each is at equal cooling. Without a name: the studies. With `changes` it adds a fan with other blades, "
          "chamber walls or tongue and queues it; a simulation takes the better part of an hour on the graphics card and goes on in the background.",
          {"name": _s("a study"), "changes": {"type": "object", "description": "measures of the new fan, mm and degrees, for example {\"tongue_gap\": 3.5, \"notch_depth\": 1}; the others are the first fan's"},
           "start": {"type": "boolean", "description": "simulate what waits"}})
    def fan(self, name: str = "", changes: dict[str, Any] | None = None, start: bool = False) -> dict[str, Any]:
        from ..mechatronics import fans
        from ..mechatronics.gui import fan as desk
        if not name:
            return {"studies": fans.names(), "measures": {k: f"{v[1]}{f', {v[2]}' if v[2] else ''}{f': {v[4]}' if v[4] else ''}" for k, v in fans.FIELDS.items() if v[0] != "openings"}}
        path, out = fans.path_of(name), {}
        if changes:
            unknown = set(changes) - set(fans.FIELDS)
            if unknown:
                raise ValueError(f"a fan has no {', '.join(sorted(unknown))}; it has {', '.join(fans.FIELDS)}")
            with fans.changing(path) as doc:
                look = fans.ask(do="change", base=doc["fans"][0]["design"], changes=[changes], run=doc["run"])["designs"][0]
                if look["problem"]:
                    raise ValueError(look["problem"])
                key = fans.new_id(doc, "ai")
                doc["fans"].append({"id": key, "name": ", ".join(f"{fans.FIELDS[k][1]} {v}" for k, v in changes.items())[:80], "basis": "Proposed by the AI assistant.", "design": look["design"], "by": "ai"})
                fans.queue(doc, key)
                fans.sync(path, doc)
            out = {"added": key, "outer_mm": look["outer_mm"], "too_small_for_the_cells": [d["what"] for d in look["details"] if d["cells"] < fans.LEAST_CELLS - 1e-6]}
        if start:
            desk.do({"do": "start", "name": name})
        return {**out, "study": fans.lines(path)}

    @tool("What the computer that embeddyn runs on is doing: temperatures, load, power, fans, memory, and the busiest programs. For questions such as why a simulation is slow "
          "or whether the graphics card is too hot. It is about this computer, not about the project's parts.",
          {"about": _s("only sensors with these words, for example: gpu temperature; empty: the ones that matter most")})
    def computer(self, about: str = "") -> dict[str, Any]:
        from ..mechatronics.gui import computer
        found = computer.readings()
        busy = [{k: p.get(k) for k in ("name", "cpu", "memory") if k in p} for p in (found.get("processes") or [])[:6]]
        return {"sensors": computer.digest(found, about), "busiest_programs": busy, "alerts": (found.get("alerts") or [])[:10], "cannot_be_read": (found.get("notes") or [])[:5]}

    @tool("Where, when and for what a run needs power: average, peak and its time, energy and share of every part, as a tree.",
          {"run": _s("the run's id, from run_list; empty: the latest")})
    def power(self, run: str = "") -> dict[str, Any]:
        from ..mechatronics.gui import power
        runs = self.history.listing()["runs"]
        if not run and not runs:
            raise ValueError("there is no run yet: use run first")
        record = self.history.get(run or runs[0]["id"])
        found = power.of_record(record, self.history.rows(record["id"]), self.graph, bins=1)
        return {"run": record["id"], "project": record.get("title"), "seconds": found["seconds"], "tree": power.lines(found),
                "note": "estimate: a usual rating, not a measurement. not counted: heat or a sum that is counted elsewhere."}

    @tool("Compare two runs: which signals and metrics differ, and what was changed in the project between them.",
          {"first": _s("the earlier run's id"), "second": _s("the later run's id")}, ("first", "second"))
    def run_compare(self, first: str, second: str) -> dict[str, Any]:
        found = self.history.compare(first, second)
        def few(items: list[dict[str, Any]], count: int) -> list[dict[str, Any]]:
            return [{k: v for k, v in i.items() if k != "where" and v not in (None, "")} for i in items[:count]]
        return {"changed_in_the_project": few(found["project"], 15), "metrics": few(found["metrics"], 15), "signals_that_differ_most": few(found["signals"], 10),
                "only_in_first": found["only_a"][:10], "only_in_second": found["only_b"][:10], "notes": found["notes"]}
