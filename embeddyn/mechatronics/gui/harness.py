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
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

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


def netlist(graph: dict[str, Any]) -> dict[str, Any]:
    """The Lab schematic as RouteCore's neutral netlist: a component per part, a pin per port, a wire per wire.

    Inputs sit on the west side and outputs on the east, as on the schematic; positions are kept. Buses and their
    pins are left out: a bus is a medium of the simulation, its cable is drawn in RouteCore.
    """
    kinds = {"instance": "device", "terminal": "terminal-point", "source": "passive", "instrument": "passive",
             "component": "custom"}
    components: list[dict[str, Any]] = []
    known: dict[tuple[str, str], str] = {}
    for node in graph.get("nodes") or []:
        if node.get("kind") in {"bus", "scene"}:
            continue
        pins = []
        for port in node.get("ports") or []:
            pin = _name(port.get("name"), f"p{len(pins) + 1}")
            if (node["id"], str(port.get("name"))) in known or any(p["id"] == pin for p in pins):
                continue
            output = port.get("direction") == "out"
            pins.append({"id": pin, "label": str(port.get("name"))[:24], "function": str(port.get("signal") or ""),
                         "side": "east" if output else "west",
                         "class": "signal-output" if output else "signal-input"})
            known[(node["id"], str(port.get("name")))] = pin
        if not pins:
            continue
        spec = node.get("spec") or {}
        subtitle = str(spec.get("domain") or node.get("part") or node.get("kind") or "")
        components.append({"id": _name(node["id"], f"N{len(components) + 1}"), "designator": str(node["id"])[:24],
                           "kind": kinds.get(str(node.get("kind")), "device"),
                           "title": str(node.get("label") or node["id"]), "subtitle": subtitle,
                           "x": round(float(node.get("x", 0.0)) * 1.6, 1), "y": round(float(node.get("y", 0.0)) * 1.6, 1),
                           "pins": pins})
    wires: list[dict[str, Any]] = []
    for wire in graph.get("wires") or []:
        ends = []
        for side in ("source", "target"):
            end = wire.get(side) or {}
            pin = known.get((str(end.get("node")), str(end.get("port"))))
            if pin is None:
                break
            ends.append({"component": _name(end.get("node"), ""), "pin": pin})
        if len(ends) == 2:
            wires.append({"id": f"W{len(wires) + 1}", "from": ends[0], "to": ends[1],
                          "label": str(wire.get("signal") or wire.get("source", {}).get("port") or "")})
    return {"name": str(graph.get("name") or "untitled"), "source": "embeddyn Lab",
            "description": str(graph.get("description") or "From the embeddyn Lab schematic."),
            "components": components, "wires": wires}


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
                "log": self.log[-40:], "build": BUILD}

    def start(self, project: str | Path | None = None, timeout: float = 30.0) -> dict[str, Any]:
        with self.lock:
            if self.running():
                return self.status()
            path = home()
            if path is None:
                raise FileNotFoundError("RouteCore not found: run `git submodule update --init externals/route_core` "
                                        "or set ROUTECORE_STUDIO_HOME")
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
            self.log = []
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

    def _call(self, path: str, body: dict[str, Any] | None = None, timeout: float = 30.0) -> Any:
        if not self.running():
            raise RuntimeError("RouteCore is not running: press Start in the Harness workspace")
        request = urllib.request.Request(f"{self.url}api/{path}", method="POST" if body is not None else "GET",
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

    def export(self, graph: dict[str, Any], replace: bool = False) -> dict[str, Any]:
        """Make a RouteCore project of the Lab schematic and open it in the studio (started when it is not running).

        The project is ``<name>.routecore`` in the projects folder. An existing one is kept unless ``replace``: the
        harness work done on it (routes, lengths, parts) would be lost.
        """
        path = home()
        if path is None or not (path / IMPORTER).is_file():
            raise FileNotFoundError("this RouteCore has no netlist importer (scripts/import-netlist.mjs): update "
                                    "externals/route_core")
        description = netlist(graph)
        if not description["components"]:
            raise ValueError("the schematic has no parts with pins to make a harness of")
        folder = data_dir() / "projects"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{_name(description['name'], 'untitled').lower()}.routecore"
        if target.exists() and not replace:
            raise FileExistsError(f"{target.name} exists in RouteCore's projects: replace it, or rename the Lab project")
        source = folder / f"{target.stem}.netlist.json"
        source.write_text(json.dumps(description, indent=2) + "\n", encoding="utf-8")
        if self.running() and target.exists():        # the studio may hold the file open: let go of it first
            self.stop()
        done = subprocess.run([node() or "node", str(IMPORTER), str(source), "--output", str(target), "--force"],
                              cwd=path, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
        if done.returncode != 0:
            raise RuntimeError("RouteCore's importer failed: " + (done.stderr or done.stdout).strip()[-400:])
        report = json.loads(done.stdout.strip().splitlines()[-1])
        if self.running():
            self._call("projects/open", {"path": str(target)})
        else:
            self.start(project=target)
        return {**self.status(), "file": str(target), "netlist": str(source), "components": report["components"],
                "wires": report["wires"], "warnings": report.get("warnings") or []}

    def _pump(self, process: subprocess.Popen) -> None:
        for line in process.stdout or []:
            self.log.append(line.rstrip())
            del self.log[:-400]

    def stop(self) -> bool:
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
