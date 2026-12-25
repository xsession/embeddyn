"""RouteCore (externals/route_core) inside the Lab: the Harness workspace.

RouteCore Offline Studio is a separate Node application: a wiring-harness editor (connectors and devices with pin
banks, wires and cables with routing patterns, bundles, a 3-D spatial view, BOM, formboard, revisions, exports) that
keeps a project in one SQLite ``.routecore`` file. It needs no packages at run time, so the Lab starts its server as
a child process on a free localhost port and shows it in a frame, like the pin configurator and the HDL designer.
The process stops with the Lab.

The Lab's schematic knows which pin is wired to which; RouteCore turns that into a harness. :func:`netlist` writes
the schematic as RouteCore's neutral netlist and :meth:`HarnessStudio.export` makes a project of it
(``scripts/import-netlist.mjs`` of RouteCore) and opens it in the running studio.

Where it comes from: ``$ROUTECORE_STUDIO_HOME``, else the ``externals/route_core`` submodule of this checkout. Node
22.5 or newer (its built-in SQLite): ``$ROUTECORE_NODE``, else ``node`` on the path. Its settings, libraries and
projects: ``$ROUTECORE_HOME``, else ``~/.local/share/embeddyn/routecore``.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import provision
from .pins import _free_port

MAIN = Path("apps") / "studio" / "server" / "main.mjs"
IMPORTER = Path("scripts") / "import-netlist.mjs"
CORE = Path("packages") / "harness-editor-core" / "dist" / "index.js"
PAGE = Path("apps") / "studio" / "public" / "js" / "main.js"
BUILD = "git submodule update --init references/editor-core && npm install && npm run build"
NODE_MINIMUM = (22, 5)


def home() -> Path | None:
    """The RouteCore source tree."""
    configured = os.environ.get("ROUTECORE_STUDIO_HOME")
    candidates = [Path(configured).expanduser()] if configured else []
    candidates.append(Path(__file__).resolve().parents[3] / "externals" / "route_core")
    for path in candidates:
        if (path / MAIN).is_file():
            return path.resolve()
    return None


def node() -> str | None:
    return os.environ.get("ROUTECORE_NODE") or shutil.which("node")


def node_version(executable: str | None = None) -> str:
    executable = executable or node()
    if not executable:
        return ""
    try:
        return subprocess.run([executable, "--version"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=15,
                              check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def data_dir() -> Path:
    configured = os.environ.get("ROUTECORE_HOME")
    if configured:
        return Path(configured).expanduser()
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "embeddyn" / "routecore"


def missing(path: Path | None = None) -> list[str]:
    """What stands between the checkout and a start: Node, the compiled editor core, the compiled page."""
    path = path or home()
    problems = []
    version = node_version()
    numbers = tuple(int(n) for n in re.findall(r"\d+", version)[:2])
    if not version:
        problems.append("node")
    elif numbers < NODE_MINIMUM:
        problems.append(f"node {NODE_MINIMUM[0]}.{NODE_MINIMUM[1]} or newer (found {version})")
    if path is not None:
        if not (path / CORE).is_file():
            problems.append("editor core build")
        if not (path / PAGE).is_file():
            problems.append("page build")
    return problems


def _name(value: Any, fallback: str) -> str:
    return re.sub(r"[^\w.:+\-\[\]]+", "_", str(value or "")).strip("_") or fallback


def netlist(graph: dict[str, Any], parts: dict[str, dict[str, Any]] | None = None, library: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The Lab schematic as RouteCore's neutral netlist: a component per part, a pin per port, a wire per wire.

    Inputs sit on the west side and outputs on the east, as on the schematic; positions are kept. A bus is a
    medium of the simulation and left out; a CAN bus or serial line between boards becomes cables from board to board
    (boardcables.py), their types from ``library``, RouteCore's cables, and the boards on the 3-D bench (``bodies``).
    A board linked over several ports gets a connector for each. What is soldered on a board (its buttons, lamps and
    display, as its picture shows them) is no wire of a harness and left out. The cables over the joints of a mechanism come
    with a servo driver, the servos and sensors at their ends, and their lengths (jointcables.py).

    A board with ``connectors`` in its board.yaml (partsbom.py) gets a plug per connector: the mating housing chosen in
    the Harness workspace (``extra.metadata.harness.connectors["node/J1"]``: mate, contact, wire, length_mm,
    loads: {pin: {current_a, voltage_v, fuse_a}}), else
    the first the catalogue lists. The ports a connector carries move onto the plug's pins, so the wires run from the
    plug, with the chosen wire part and cut length. ``parts`` gives the catalogue's records by MPN (for the plug's
    maker and contact). Components and wires carry links back to the Lab (``links``).
    """
    from .. import partsbom
    from . import boardcables, jointcables
    parts = parts or {}
    cables = boardcables.cables(graph, library)
    linked: dict[str, set[str]] = {}
    for cable in cables:
        for end in cable["ends"]:
            if not end["connector"]:
                linked.setdefault(end["node"], set()).add(end["port"])

    def place(end: dict[str, Any]) -> str:
        """The component a cable end is on: the plug of a board connector, a connector for the port, or the board."""
        if end["connector"]:
            return _name(f"P_{end['node']}_{end['connector']}", "P")
        return _name(f"L_{end['node']}_{end['port']}", "L") if len(linked[end["node"]]) > 1 else _name(end["node"], "")

    sockets: dict[str, dict[str, tuple[str, str, str]]] = {}      # component -> pin id: (label, class, side), for a cable without a connector
    across = {str(n.get("id")): float(n.get("x") or 0) for n in graph.get("nodes") or []}
    for cable in cables:
        for end, other in zip(cable["ends"], reversed(cable["ends"])):
            side = "west" if across[other["node"]] < across[end["node"]] else "east"      # towards the other board
            for role in dict.fromkeys(r for c in cable["conductors"] for r in (c["from"], c["to"])):
                if not end["connector"]:
                    sockets.setdefault(place(end), {}).setdefault(_name(f"{end['port']}_{role}", "p"), (
                        f"{end['port']} {role}", boardcables.pin_class(cable["kind"], role), side))
    project = graph.get("path") or ""
    plugs: dict[tuple[str, str], tuple[str, str]] = {}      # (node, port) -> (plug component, pin)
    plug_components: list[dict[str, Any]] = []
    wire_parts: dict[str, dict[str, Any]] = {}              # plug component -> {part, length_mm, gauge_awg, size_mm2}
    loads: dict[tuple[str, str], dict[str, float]] = {}     # (plug component, pin) -> {current_a, voltage_v, fuse_a}
    cabled = {(end["node"], end["connector"]) for cable in cables for end in cable["ends"]}
    for connector in partsbom.board_connectors(graph):
        if connector.get("fitted") and (connector["node"], connector["id"]) not in cabled:
            continue                                       # a bought board's connector that nothing plugs into
        pick = connector["pick"]
        header = parts.get(connector["mpn"]) or {}
        mate = str(pick.get("mate") or (header.get("mates") or [""])[0] or "")
        mate_part = parts.get(mate) or {}
        contact = str(pick.get("contact") or (mate_part.get("contacts") or [""])[0] or "")
        plug_id = _name(f"P_{connector['node']}_{connector['id']}", "P")
        pins = []
        for pin in connector["pins"]:
            loads[(plug_id, _name(pin["pin"], "1"))] = {k: pin[k] for k in partsbom.LOADS if pin.get(k)}
            pins.append({"id": _name(pin["pin"], "1"), "label": pin["pin"], "function": pin["signal"], "side": "east",
                         "class": "passive"})
            if pin["port"]:
                plugs[(connector["node"], pin["port"])] = (plug_id, _name(pin["pin"], "1"))
        links = [partsbom.link("Schematic", ws="design", node=connector["node"], project=project),
                 partsbom.link("Board connector", ws="harness", node=connector["node"], connector=connector["id"]),
                 *([partsbom.link("Board editor", board=connector["board"])] if connector.get("board") else [])]
        plug_components.append({"id": plug_id, "designator": f"P{connector['id'].lstrip('J') or ''}_{connector['node']}",
                                "kind": "connector", "title": f"{mate or 'plug'} → {connector['id']}",
                                "subtitle": f"{connector['node']} {connector['id']} {connector['label']}".strip(),
                                "manufacturer": mate_part.get("manufacturer") or connector["manufacturer"] if mate else "",
                                "mpn": mate, "description": mate_part.get("description") or f"mates {connector['mpn']}",
                                **({"contact": contact} if contact else {}), "links": links,
                                "source": {"app": "embeddyn", "node": connector["node"], "connector": connector["id"],
                                           "header": connector["mpn"]},
                                "pins": pins})
        wire = parts.get(str(pick.get("wire") or "")) or {}
        if pick.get("wire") or pick.get("length_mm"):
            wire_parts[plug_id] = {"part": {k: v for k, v in {"mpn": wire.get("mpn") or pick.get("wire"),
                                                            "manufacturer": wire.get("manufacturer"),
                                                            "description": wire.get("description")}.items() if v},
                                   "length_mm": float(pick.get("length_mm") or 0),
                                   "gauge_awg": (wire.get("specs") or {}).get("awg"),
                                   "size_mm2": (wire.get("specs") or {}).get("crossSectionMm2")}
    kinds = {"instance": "device", "terminal": "terminal-point", "source": "passive", "instrument": "passive",
             "component": "custom"}
    carried = {str(p.get("signal")) for n in graph.get("nodes") or [] for p in n.get("ports") or [] if (n["id"], str(p.get("name"))) in plugs}
    soldered, inside = boardcables.on_board(graph, carried)
    topics = {cable["topic"] for cable in cables}          # these ports are what the cables are made of
    components: list[dict[str, Any]] = []
    known: dict[tuple[str, str], str] = {}
    for node in graph.get("nodes") or []:
        if node.get("kind") in {"bus", "scene"} or str(node["id"]) in soldered:
            continue
        pins = []
        for port in node.get("ports") or []:
            if (str(node["id"]), str(port.get("name"))) in inside or port.get("kind") == "event" and port.get("signal") in topics:
                continue
            pin = _name(port.get("name"), f"p{len(pins) + 1}")
            if (node["id"], str(port.get("name"))) in plugs:          # carried by a board connector: on its plug
                known[(node["id"], str(port.get("name")))] = "@" + "|".join(plugs[(node["id"], str(port.get("name")))])
                continue
            if (node["id"], str(port.get("name"))) in known or any(p["id"] == pin for p in pins):
                continue
            output = port.get("direction") == "out"
            pins.append({"id": pin, "label": str(port.get("name"))[:24], "function": str(port.get("signal") or ""),
                         "side": "east" if output else "west",
                         "class": "signal-output" if output else "signal-input"})
            known[(node["id"], str(port.get("name")))] = pin
        for pin, (label, kind, side) in sockets.pop(_name(node["id"], ""), {}).items():
            pins.append({"id": f"link.{pin}", "label": label[:24], "function": label, "side": side, "class": kind})
        if not pins:
            continue
        spec = node.get("spec") or {}
        node_links = [{"label": "Schematic", "app": "embeddyn", "ws": "design", "node": str(node["id"]), "project": project}]
        subtitle = str(spec.get("domain") or node.get("part") or node.get("kind") or "")
        components.append({"id": _name(node["id"], f"N{len(components) + 1}"), "designator": str(node["id"]),
                           "kind": kinds.get(str(node.get("kind")), "device"),
                           "title": str(node.get("label") or node["id"]), "subtitle": subtitle,
                           "x": round(float(node.get("x", 0.0)) * 1.6, 1), "y": round(float(node.get("y", 0.0)) * 1.6, 1),
                           "links": node_links, "bom": False, "pins": pins})
    for ident, pins in sockets.items():                     # a board with several links: a connector for each, under the board
        end = next(end for cable in cables for end in cable["ends"] if place(end) == ident)
        owner = next(n for n in graph["nodes"] if str(n["id"]) == end["node"])
        components.append({"id": ident, "designator": f"{end['node']}.{end['port']}", "kind": "connector", "title": end["port"], "subtitle": end["node"],
                           "x": round(float(owner.get("x", 0.0)) * 1.6, 1), "y": round(float(owner.get("y", 0.0)) * 1.6 + 1, 1), "bom": False,
                           "links": [partsbom.link("Schematic", ws="design", node=end["node"], project=project)],
                           "pins": [{"id": f"link.{pin}", "label": label[:24], "function": label, "side": side, "class": kind} for pin, (label, kind, side) in pins.items()]})
    for index, plug in enumerate(plug_components):
        owner = next((c for c in components if c["id"] == _name(plug["source"]["node"], "")), None)
        plug["x"] = (owner["x"] + 300) if owner else 120 + index * 40
        plug["y"] = (owner["y"] + index * 160) if owner else 100 + index * 160
        components.append(plug)
    wires: list[dict[str, Any]] = []
    jointcables.add_to(graph, components, wires, _name, partsbom.link)
    _tell_apart(components)
    _make_room(components)
    for wire in graph.get("wires") or []:
        ends = []
        for side in ("source", "target"):
            end = wire.get(side) or {}
            pin = known.get((str(end.get("node")), str(end.get("port"))))
            if pin is None:
                break
            if pin.startswith("@"):                                   # a port on a board connector's plug
                component, pin = pin[1:].split("|", 1)
                ends.append({"component": component, "pin": pin})
            else:
                ends.append({"component": _name(end.get("node"), ""), "pin": pin})
        if len(ends) == 2:
            item: dict[str, Any] = {"id": f"W{len(wires) + 1}", "from": ends[0], "to": ends[1],
                                    "label": str(wire.get("signal") or wire.get("source", {}).get("port") or "")}
            chosen = wire_parts.get(ends[0]["component"]) or wire_parts.get(ends[1]["component"])
            if chosen:
                item.update({k: v for k, v in chosen.items() if v})
            ratings = [loads.get((end["component"], end["pin"])) or {} for end in ends]
            for field, worst in (("current_a", max), ("voltage_v", max), ("fuse_a", min)):     # two plugs that differ: the careful reading
                values = [r[field] for r in ratings if r.get(field)]
                if values:
                    item[field] = worst(values)
            wires.append(item)
    for cable in cables:
        a, b = cable["ends"]
        for index, conductor in enumerate(cable["conductors"]):
            ends = [{"component": place(end), "pin": _name(conductor["pins"][side] if conductor.get("pins") else end["pins"][role], "1") if end["connector"] else "link." + _name(f"{end['port']}_{role}", "p")}
                    for side, (end, role) in enumerate(((a, conductor["from"]), (b, conductor["to"])))]
            name = conductor["from"] if conductor["from"] == conductor["to"] else f"{conductor['from']}-{conductor['to']}"
            sender = a if conductor["from"] == "TX" else b
            item = {"id": f"{cable['tag']}_{index + 1}", "from": ends[0], "to": ends[1], "label": f"{cable['tag']} {name}" + (f" ({conductor['pins'][0]})" if conductor.get("pins") else ""), "bundle": cable["tag"], "key": cable["key"],
                    "signal": "GND" if name == "GND" else f"{cable['topic']} {name}" if cable["kind"] != "serial" else f"{sender['node']} {sender['port']} TX",
                    "links": [partsbom.link("Schematic", ws="design", node=a["node"], project=project)]}
            one = boardcables.core(cable["cable"], int(conductor["pins"][0]) - 1 if conductor.get("pins") else index, cable["tag"])       # a flat cable: wire 3 is on pin 3
            if one:
                item["cable"] = one
            lengths = [float(cable["pick"].get("length_mm") or 0), *(float((wire_parts.get(end["component"]) or {}).get("length_mm") or 0) for end in ends)]
            length = next((value for value in lengths if value > 0), 0)
            if length:
                item["length_mm"] = length
            wires.append(item)
    wired = {wire[end]["component"] for wire in wires for end in ("from", "to")}
    seated = {f"{p['source']['node']}/{p['source']['connector']}": p["id"] for p in plug_components if p["id"] in wired}
    bodies = boardcables.bodies(graph, cables, place, seated) if cables or seated else []
    held = jointcables.cables(graph)
    bodies += jointcables.bodies(graph) if held else []
    return {"name": str(graph.get("name") or "untitled"), "source": "embeddyn Lab", **({"cables": [jointcables.dressed(cable) for cable in held]} if held else {}),
            "description": str(graph.get("description") or "From the embeddyn Lab schematic."),
            "components": components, "wires": wires, **({"bodies": bodies} if bodies else {})}


def _tell_apart(components: list[dict[str, Any]], longest: int = 24) -> None:
    """Designators of at most ``longest`` characters, no two alike: a long name keeps its start and its end."""
    taken: set[str] = set()
    for item in components:
        name = full = str(item["designator"])
        if len(name) > longest:
            name = f"{full[:longest // 2 - 1]}…{full[-(longest - longest // 2):]}"
        k = 1
        while name in taken:
            k += 1
            name = f"{full[:longest - 4]}~{k}"
        taken.add(name)
        item["designator"] = name


def _make_room(components: list[dict[str, Any]], width: float = 390, gap: float = 60) -> None:
    """Move parts down that would lie on another: RouteCore draws a part higher than the schematic does, 80 units and 35
    for each row of pins, around its position. ``gap`` leaves room for wires between two parts."""
    done: list[tuple[float, float, float]] = []            # x, top, bottom
    for item in sorted(components, key=lambda c: (c["y"], c["x"])):
        half = (80 + 35 * max(sum(p["side"] == side for p in item["pins"]) for side in ("west", "east"))) / 2
        for x, top, bottom in sorted(done, key=lambda d: d[1]):
            if abs(x - item["x"]) < width and item["y"] - half < bottom + gap and top < item["y"] + half + gap:
                item["y"] = round(bottom + gap + half, 1)
        done.append((item["x"], item["y"] - half, item["y"] + half))


def wire_awg(specs: dict[str, Any]) -> float | None:
    """The size of a wire as an AWG number; a metric one (mm²) by its copper area."""
    if specs.get("awg") is not None:
        return float(specs["awg"])
    area = specs.get("crossSectionMm2")
    return round(36 - 39 * math.log(math.sqrt(4 * float(area) / math.pi) / 0.127, 92)) if area else None


class HarnessStudio:
    """One RouteCore process, started on demand."""

    def __init__(self, host: str = "127.0.0.1") -> None:
        self.host = host
        self.process: subprocess.Popen | None = None
        self.port: int | None = None
        self.log: list[str] = []
        self.lock = threading.Lock()
        self.embedders: list[str] = []          # the Lab's own origins: only they may show the studio in a frame
        self._missing: list[str] | None = None
        self._node = ""

    @property
    def url(self) -> str | None:
        return f"http://{self.host}:{self.port}/" if self.port else None

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def status(self, refresh: bool = False) -> dict[str, Any]:
        path = home()
        if refresh or self._missing is None:
            self._missing = missing(path)
            self._node = node_version()
        version = ""
        if path:
            try:
                version = json.loads((path / "package.json").read_text(encoding="utf-8")).get("version", "")
            except (OSError, ValueError):
                pass
        project = ""
        if self.running():
            try:
                project = str(self._call("project/workspace").get("meta", {}).get("name") or "")
            except (OSError, ValueError, RuntimeError):
                pass
        return {"available": path is not None, "path": str(path) if path else None, "version": version,
                "node": self._node, "missing": self._missing, "running": self.running(),
                "url": self.url if self.running() else None, "data": str(data_dir()), "project": project,
                "log": self.log[-40:], "build": BUILD, "setup": provision.state("harness"), "auto_setup": provision.enabled(), "auto_start": provision.autostart()}

    def start(self, project: str | Path | None = None, timeout: float = 30.0) -> dict[str, Any]:
        with self.lock:
            if self.running():
                return self.status()
            path = home()
            if path is None and provision.enabled() and not os.environ.get("ROUTECORE_STUDIO_HOME"):
                provision.run("harness", "RouteCore", provision.fetch_submodule("externals/route_core"), self.log)
                path = home()
            if path is None:
                raise FileNotFoundError("RouteCore not found: run `git submodule update --init externals/route_core` "
                                        "or set ROUTECORE_STUDIO_HOME")
            problems = missing(path)
            # RouteCore's built files are in its repository; only a damaged checkout lacks them. A tree the environment
            # names is the user's: the Lab builds nothing in it.
            if (any("build" in p for p in problems) and not any(p.startswith("node") for p in problems) and provision.enabled()
                    and not os.environ.get("ROUTECORE_STUDIO_HOME") and not provision.failed_before("harness", path)):
                self._missing = problems                     # not built yet: the Lab builds it
                steps = provision.npm_build(path, node())
                git = provision.program("git")
                if steps and git and (path / ".gitmodules").is_file() and not any((path / "references" / "editor-core").glob("*")):
                    steps.insert(0, provision.Step("fetch its editor core", (git, "submodule", "update", "--init", "references/editor-core"), path))
                try:
                    provision.run("harness", "RouteCore", steps, self.log)
                except provision.SetupFailed:
                    provision.note_failure("harness", path)
                    raise
                problems = missing(path)
            self._missing = problems
            self._node = node_version()
            if problems:
                raise RuntimeError(f"RouteCore needs {', '.join(problems)}: in {path} run `{BUILD}`")
            self.port = _free_port(self.host)
            data = data_dir()
            data.mkdir(parents=True, exist_ok=True)
            env = {**os.environ, "ROUTECORE_HOME": str(data), "ROUTECORE_EMBED_ORIGINS": " ".join(self.embedders)}
            command = [node() or "node", str(MAIN), "--host", self.host, "--port", str(self.port)]
            if project:
                command += ["--project", str(project)]
            self.log = [line for line in self.log if line.startswith("[setup]")]      # what was set up stays readable
            self.process = subprocess.Popen(command, cwd=path, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, text=True, start_new_session=True)
            threading.Thread(target=self._pump, args=(self.process,), daemon=True).start()
            deadline = time.time() + timeout
            while time.time() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError("RouteCore exited: " + " | ".join(self.log[-6:]))
                try:
                    with urllib.request.urlopen(f"{self.url}api/health", timeout=2) as response:
                        if response.status == 200:
                            return self.status()
                except (urllib.error.URLError, OSError):
                    time.sleep(0.3)
            self.stop()
            raise TimeoutError(f"RouteCore did not answer within {timeout:.0f} s")

    def _call(self, path: str, body: dict[str, Any] | None = None, timeout: float = 30.0, method: str | None = None) -> Any:
        if not self.running():
            raise RuntimeError("RouteCore is not running: press Start in the Harness workspace")
        request = urllib.request.Request(f"{self.url}api/{path}", method=method or ("POST" if body is not None else "GET"),
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"content-type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            try:
                message = json.loads(error.read().decode("utf-8")).get("error") or str(error)
            except ValueError:
                message = str(error)
            raise RuntimeError(f"RouteCore: {message}") from error

    def _text(self, path: str, timeout: float = 30.0) -> str:
        if not self.running():
            raise RuntimeError("RouteCore is not running: press Start in the Harness workspace")
        with urllib.request.urlopen(f"{self.url}api/{path}", timeout=timeout) as response:
            return response.read().decode("utf-8")

    def ensure(self) -> None:
        """Start the studio when it is not running (the parts store and the BOM live in it)."""
        if not self.running():
            self.start()

    def _with_href(self, value: Any) -> Any:
        """Give every Lab link (app "embeddyn") an address of the Lab: ``/?link=<the link>#open=<project>``, so it
        works from a RouteCore window of its own, or a CSV, too. In the frame the Lab opens the link in place."""
        origin = self.embedders[0] if self.embedders else ""
        if isinstance(value, list):
            return [self._with_href(item) for item in value]
        if not isinstance(value, dict):
            return value
        out = {key: self._with_href(item) for key, item in value.items()}
        if origin and out.get("app") == "embeddyn" and "label" in out and "href" not in out:
            target = {k: v for k, v in out.items() if k not in {"label", "href"}}
            out["href"] = (f"{origin}/?{urllib.parse.urlencode({'link': json.dumps(target, separators=(',', ':'))})}"
                           + (f"#open={urllib.parse.quote(str(out['project']))}" if out.get("project") else ""))
        return out

    @staticmethod
    def _quote(value: str) -> str:
        return urllib.parse.quote(str(value), safe="")

    # -- parts store and BOM (RouteCore's /api/parts and /api/bom) ----------------------------------------------------

    def parts(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        self.ensure()
        keep = {k: str(v) for k, v in query.items() if k in {"q", "kind", "family", "mates", "pins", "source", "limit"} and v not in (None, "")}
        return self._call("parts" + (f"?{urllib.parse.urlencode(keep)}" if keep else ""))

    def part(self, id_or_mpn: str) -> dict[str, Any] | None:
        self.ensure()
        try:
            return self._call(f"parts/{self._quote(id_or_mpn)}")
        except RuntimeError:
            return None

    def cable_library(self) -> list[dict[str, Any]]:
        """RouteCore's cables: the catalogue's and the user's own."""
        self.ensure()
        return self._call("library/cables")

    def _catalogue_for(self, graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """The store's records of every MPN the project's board connectors and their picks name."""
        from .. import partsbom
        wanted: set[str] = set()
        for connector in partsbom.board_connectors(graph):
            wanted.add(connector["mpn"])
            wanted.update(str(connector["pick"].get(k) or "") for k in ("mate", "contact", "wire"))
        found = {}
        for mpn in sorted(m for m in wanted if m):
            part = self.part(mpn)
            if part:
                found[mpn] = part
                for mate in part.get("mateParts") or []:
                    found.setdefault(mate["mpn"], self.part(mate["mpn"]) or mate)
        return found

    def plan(self, graph: dict[str, Any]) -> dict[str, Any]:
        """The board connectors of a project with what can plug into each: the mating housings, their crimp contacts,
        and the wires and cables whose gauge the contact takes. The Harness workspace's Connectors panel shows it."""
        from .. import partsbom
        self.ensure()
        catalogue = self._catalogue_for(graph)
        wires = self.parts({"kind": "wire,cable", "limit": 500})
        rows = []
        for connector in partsbom.board_connectors(graph):
            header = catalogue.get(connector["mpn"])
            mates = [catalogue.get(m["mpn"]) or m for m in (header or {}).get("mateParts") or []]
            mate = catalogue.get(str(connector["pick"].get("mate") or "")) or (mates[0] if mates else None)
            contacts = (mate or {}).get("contactParts") or []
            awg = [(c.get("specs") or {}) for c in contacts]
            lo = min((a.get("awgMin") or 99 for a in awg), default=None)      # AWG numbers: bigger is thinner
            hi = max((a.get("awgMax") or 0 for a in awg), default=None)
            fit = [w for w in wires if lo is None or not awg or ((size := wire_awg(w.get("specs") or {})) is not None and hi <= size <= lo)]
            rows.append({**connector, "header": header, "mates": mates, "contacts": contacts, "wires": fit,
                         "known": header is not None})
        from . import boardcables
        library = self.cable_library()
        cables = [{**{k: v for k, v in cable.items() if k != "cable"}, "types": [c["id"] for c in boardcables.types_for(cable["kind"], library)]}
                  for cable in boardcables.cables(graph, library)]
        self._lengths(graph, cables)
        types = {c["id"]: {"name": c.get("name"), "cores": len(boardcables.usable(c))} for c in library}
        return {"connectors": rows, "cables": cables, "types": types, "running": self.running(), "url": self.url}

    def bom(self, graph: dict[str, Any], harness: bool = True) -> dict[str, Any]:
        """Send the project's BOM lines (origin ``embeddyn``) to the store, add the harness's lines when the project
        open in RouteCore is this project's harness, and return the whole BOM of the assembly."""
        from .. import partsbom
        self.ensure()
        collected = partsbom.collect(graph)
        assembly = collected["assembly"]
        self._call(f"bom/{self._quote(assembly)}", {"origin": "embeddyn", "title": collected["title"],
                                                     "links": self._with_href(collected["links"]),
                                                     "lines": self._with_href(collected["lines"])}, method="PUT")
        synced = False
        if harness:
            try:
                open_name = str(self._call("project/workspace").get("meta", {}).get("name") or "")
            except RuntimeError:
                open_name = ""
            if open_name and open_name == assembly:
                self._call(f"bom/{self._quote(assembly)}/harness", {"title": collected["title"]})
                synced = True
        result = self._call(f"bom/{self._quote(assembly)}")
        return {**result, "harness": synced, "csv": f"bom/{self._quote(assembly)}.csv"}

    def get_bom(self, assembly: str, q: str = "") -> dict[str, Any]:
        self.ensure()
        return self._call(f"bom/{self._quote(assembly)}" + (f"?{urllib.parse.urlencode({'q': q})}" if q else ""))

    def bom_csv(self, assembly: str) -> str:
        self.ensure()
        return self._text(f"bom/{self._quote(assembly)}.csv")

    def assemblies(self) -> list[dict[str, Any]]:
        self.ensure()
        return self._call("bom")

    def export(self, graph: dict[str, Any], replace: bool = False) -> dict[str, Any]:
        """Make a RouteCore project of the Lab schematic and open it in the studio (started when it is not running).

        The project is ``<name>.routecore`` in the projects folder. An existing one is kept unless ``replace``: the
        harness work done on it (routes, lengths, parts) would be lost.
        """
        path = home()
        if path is None or not (path / IMPORTER).is_file():
            raise FileNotFoundError("this RouteCore has no netlist importer (scripts/import-netlist.mjs): update "
                                    "externals/route_core")
        from .. import partsbom
        from . import boardcables
        if not netlist(graph)["components"]:
            raise ValueError("the schematic has no parts with pins to make a harness of")
        catalogue: dict[str, dict[str, Any]] = {}
        if partsbom.board_connectors(graph):            # the catalogue's records of the board connectors and picks
            self.ensure()
            catalogue = self._catalogue_for(graph)
        library = self.cable_library() if boardcables.lines(graph) else None
        description = self._with_href(netlist(graph, catalogue, library))
        folder = data_dir() / "projects"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{_name(description['name'], 'untitled').lower()}.routecore"
        if target.exists() and not replace:
            raise FileExistsError(f"{target.name} exists in RouteCore's projects: replace it, or rename the Lab project")
        source = folder / f"{target.stem}.netlist.json"
        source.write_text(json.dumps({**description, **({"bodies": [{k: v for k, v in b.items() if k != "solids"} for b in description["bodies"]]} if description.get("bodies") else {})}, indent=2) + "\n", encoding="utf-8")
        models = Path(tempfile.mkdtemp(prefix="embeddyn-harness-"))
        given = models / "netlist.json"                # the same with the boards' 3-D models, which the project then holds
        given.write_text(json.dumps({**description, "bodies": self._with_models(description.get("bodies") or [], models)}), encoding="utf-8")
        if self.running() and target.exists():        # the studio may hold the file open: let go of it first
            self.stop()
        try:
            done = subprocess.run([node() or "node", str(IMPORTER), str(given), "--output", str(target), "--force", "--keep-bench"],
                                  cwd=path, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
        finally:
            shutil.rmtree(models, ignore_errors=True)
        if done.returncode != 0:
            raise RuntimeError("RouteCore's importer failed: " + (done.stderr or done.stdout).strip()[-400:])
        report = json.loads(done.stdout.strip().splitlines()[-1])
        if self.running():
            self._call("projects/open", {"path": str(target)})
        else:
            self.start(project=target)
        try:                                            # the BOM of the assembly follows the new harness
            self.bom(graph)
        except (RuntimeError, OSError, ValueError) as error:
            self.log.append(f"BOM: {error}")
        return {**self.status(), "file": str(target), "netlist": str(source), "components": report["components"],
                "wires": report["wires"], "estimated": int(report.get("estimated") or 0), "warnings": report.get("warnings") or [],
                "cables": len({w["bundle"] for w in description["wires"] if w.get("bundle")}),
                "plugs": sum(1 for c in description["components"] if c.get("source"))}

    def _with_models(self, bodies: list[dict[str, Any]], folder: Path) -> list[dict[str, Any]]:
        from . import boards
        out, files = [], {}
        links = self._link_models([b for b in bodies if b.get("solids") and not b.get("model")], folder)
        for body in bodies:
            if "solids" in body:                       # a link of a mechanism
                body = {k: v for k, v in body.items() if k != "solids"}        # with a model of its own (openmachines.py) or one that is drawn now
                out.append({**body, **({"model": links[body["id"]]} if body["id"] in links else {})})
                continue
            ident = body.get("board")
            if ident and ident not in files:
                try:
                    files[ident] = folder / f"{len(files)}.glb"
                    files[ident].write_bytes(boards.glb_of(ident)[1])
                except (KeyError, OSError, ValueError) as error:       # a plain board of its size stands for it
                    self.log.append(f"3-D model of {ident}: {error}")
                    files[ident] = None
            out.append({**body, **({"model": str(files[ident])} if ident and files[ident] else {})})
        return out

    def _link_models(self, bodies: list[dict[str, Any]], folder: Path) -> dict[str, str]:
        """GLB files of the links of the mechanisms, drawn as the Lab draws them (static/linkglb.mjs)."""
        if not bodies:
            return {}
        from ..arduino_parts import catalog_items
        given = folder / "links.json"
        given.write_text(json.dumps({"shapes": {item["id"]: {"shape": item["metadata"].get("shape")} for item in catalog_items()}, "links": [{"name": f"link{k}", "solids": b["solids"]} for k, b in enumerate(bodies)]}), encoding="utf-8")
        script = Path(__file__).with_name("static") / "linkglb.mjs"
        done = subprocess.run([node() or "node", str(script), str(given), str(folder)], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        if done.returncode != 0:
            self.log.append("3-D models of the links: " + (done.stderr or done.stdout).strip()[-300:])
        return {b["id"]: str(folder / f"link{k}.glb") for k, b in enumerate(bodies) if (folder / f"link{k}.glb").is_file()}

    def _lengths(self, graph: dict[str, Any], cables: list[dict[str, Any]]) -> None:
        """What each cable's length is in the harness now, when RouteCore has this project's harness open: ``{length_mm, estimated}``."""
        try:
            if str(self._call("project/workspace").get("meta", {}).get("name") or "") != str(graph.get("name") or "untitled"):
                return
            wires = self._call("project/document?viewKind=layout")["document"]["wires"]
        except (OSError, ValueError, RuntimeError, KeyError):
            return
        for cable in cables:
            meta = [(wires.get(f"{cable['tag']}_{k + 1}") or {}).get("metadata") or {} for k in range(len(cable["conductors"]))]
            if meta[0].get("cableKey") == cable["key"] and meta[0].get("lengthMm"):
                cable["harness"] = {"length_mm": meta[0]["lengthMm"], "estimated": meta[0].get("estimatedLengthMm") == meta[0]["lengthMm"]}

    # -- the cables of a machine, changed by hand on the bench (cablehand.py) ------------------------------------------------
    def _bench_of(self, graph: dict[str, Any]) -> dict[str, Any] | None:
        """The drawing open in RouteCore with its bench, when it is the harness of this project."""
        if not self.running() or str(self._call("project/workspace").get("meta", {}).get("name") or "") != str(graph.get("name") or "untitled"):
            return None
        return self._call("project/document?viewKind=layout")

    def joints(self, graph: dict[str, Any], known: str = "") -> dict[str, Any]:
        """``{open, stamp, cables}``: what was changed by hand; only the stamp when it is the ``known`` one."""
        import hashlib

        from . import cablehand, jointcables
        names = [str(node["id"]) for node in graph.get("nodes") or [] if jointcables.found(node)]
        if not names:
            return {"machines": [], "open": False, "stamp": "", "cables": []}
        drawing = self._bench_of(graph)
        if drawing is None:
            return {"machines": names, "open": False, "stamp": "", "cables": []}
        document = drawing["document"]
        lengths = [(k, (w.get("metadata") or {}).get("lengthMm")) for k, w in document.get("wires", {}).items()]
        given = [[jointcables.found(n)[0], jointcables.given(n)] for n in graph["nodes"] if jointcables.found(n)]
        stamp = hashlib.sha256(json.dumps([(document.get("metadata") or {}).get("workbench"), lengths, given], sort_keys=True, default=str).encode()).hexdigest()[:16]
        if stamp == known:
            return {"machines": names, "open": True, "stamp": stamp, "same": True}
        return {"machines": names, "open": True, "stamp": stamp, "cables": cablehand.compare(graph, document)}

    def take_joints(self, graph: dict[str, Any], keys: list[str], alike: list[str]) -> dict[str, Any]:
        """The hand changes into the machine, and the bench in line with it."""
        from . import cablehand
        drawing = self._bench_of(graph)
        if drawing is None:
            raise ValueError("RouteCore has another project open: make the harness from the schematic first")
        done = cablehand.take(graph, drawing["document"], keys, alike)
        if done["taken"] and cablehand.put(done["graph"], drawing["document"], done["taken"]):
            self._call("project/document", {**{k: drawing[k] for k in ("modelId", "pageId", "viewKind") if drawing.get(k)}, "document": drawing["document"], "selectedEntities": [], "reason": "taken into the machine"}, method="PUT")
        return done

    def _pump(self, process: subprocess.Popen) -> None:
        for line in process.stdout or []:
            self.log.append(line.rstrip())
            del self.log[:-400]

    def stop(self) -> bool:
        provision.cancel("harness")
        process = self.process
        self.process = None
        if process is None or process.poll() is not None:
            return False
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
        return True
