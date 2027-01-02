"""HTTP server of the Lab (standard library only).

JSON API under ``/api``, live data as Server-Sent Events, the single-page app
from ``static/``. Binds to 127.0.0.1 by default: the API reads and writes
project files and launches simulators, so it is a local tool.
"""
from __future__ import annotations

import copy
import hmac
import json
import mimetypes
import os
import re
import sys
import threading
import time
from functools import lru_cache
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse

import yaml

from . import bench, breadboard
from .document import graph_from_raw, instance_ports, load_graph, project_from_graph, raw_from_graph, to_yaml
from .parts import EXAMPLES, instantiate_part, part_library
from .runs import RunHistory
from .session import CaptureSession, RunSession

STATIC = Path(__file__).resolve().parent / "static"
_PATH_KEYS = ("script", "firmware", "firmware_fallback", "bindings", "log")
_NETLIST_SUFFIXES = {".cir", ".sp", ".spice", ".net", ".ckt"}


def _netlist_path(body: dict[str, Any], key: str = "path") -> Path:
    path = Path(str(body.get(key) or "")).expanduser()
    if not str(body.get(key) or "") or path.suffix.lower() not in _NETLIST_SUFFIXES:
        raise ValueError(f"a SPICE netlist ({', '.join(sorted(_NETLIST_SUFFIXES))}) is needed")
    if not path.is_absolute():
        path = Path(str(body.get("root") or os.getcwd())) / path
    return path.resolve()


@lru_cache(maxsize=512)
def _heading(path: Path, changed: int, size: int) -> tuple[str, str]:
    """(name, description) of a project, read again only when its file changed: some are 150 kB, and the Lab lists all of them at its start."""
    raw = yaml.load(path.read_text(encoding="utf-8"), getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
    return str(raw.get("name", path.stem)), " ".join(str((raw.get("metadata") or {}).get("description", "")).split())[:240]


def _examples() -> list[dict[str, Any]]:
    """The projects that come with embeddyn: single files, then the complete ones, each in a folder with its firmware, jobs and CAD."""
    result = []
    complete = [p for p in (*EXAMPLES.glob("projects/*/*.yaml"), *EXAMPLES.glob("laptop-cooling/laptop-cooling.yaml"))
                if not p.name.endswith((".hall.yaml", ".cryo.yaml"))]
    for path in (*sorted(EXAMPLES.glob("*.yaml")), *sorted(complete, key=lambda p: p.name)):
        try:
            there = path.stat()
            name, description = _heading(path, there.st_mtime_ns, there.st_size)
        except (OSError, yaml.YAMLError):
            continue
        result.append({"name": name, "file": path.name, "path": str(path), "group": "" if path.parent == EXAMPLES else "projects", "description": description})
    return result


def _library_list() -> list[dict[str, Any]]:
    from .boards import library_list
    return library_list()


def _designs() -> list[dict[str, Any]]:
    """The projects of the private libraries (libraries.py)."""
    from ..libraries import libraries
    return [{"name": str((yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("name") or path.stem), "path": str(path), "library": library.name,
             "file": path.relative_to(library.folder("designs")).as_posix()} for library in libraries() for path in library.designs()]


def _rebase(graph: dict[str, Any], new_root: Path) -> None:
    """Keep relative model/script/firmware/bindings paths valid after Save As elsewhere."""
    old_root = Path(graph.get("root") or new_root)
    if old_root.resolve() == new_root.resolve():
        return

    def move(value: Any) -> Any:
        if not isinstance(value, str) or not value or os.path.isabs(value):
            return value
        try:
            return os.path.relpath((old_root / value).resolve(), new_root)
        except ValueError:                       # another drive on Windows
            return str((old_root / value).resolve())

    for node in graph.get("nodes") or []:
        spec = node.get("spec")
        if not spec:
            continue
        model = spec.get("model")
        if isinstance(model, str) and model and ":" not in model:
            spec["model"] = move(model)
        elif isinstance(model, str) and model.split(":")[0].endswith(".py"):
            location, cls = model.rsplit(":", 1)
            spec["model"] = f"{move(location)}:{cls}"
        options = spec.get("options") or {}
        for key in _PATH_KEYS:
            if key in options:
                options[key] = move(options[key])
    graph["root"] = str(new_root.resolve())


class LabState:
    def __init__(self, startup: Path | None = None) -> None:
        self.startup = startup
        self.sessions: dict[str, RunSession] = {}
        self.history = RunHistory()                  # every run, kept on disk (runs.py)
        self.lock = threading.Lock()
        self.scan_images: set[str] = set()          # overlay pictures the Scan view may fetch
        self.boards: dict[str, Any] = {}             # board-photo reads kept for marking edits
        self._live: Any = None                       # the breadboard that runs (livecircuit.py)
        self._spice: Any = None                      # analyses and their waveforms (spiceview.py)
        self._studio: Any = None                     # the Studio workspaces' services, started on first use
        from .performance import Performance
        self.performance = Performance(self)
        from .power import Power
        self.power = Power(self)                     # where, when and for what a run needs power (power.py)
        self.pins: Any = None                        # the pin configurator process (Pins workspace)
        self.hdl: Any = None                         # the OpenHDL Designer process (HDL workspace)
        self.harness: Any = None                     # the RouteCore process (Harness workspace)
        self.rffield: Any = None                     # antenna studies run for the RF workspace (rffield.py)
        self._assistant: Any = None                  # the AI assistant's conversation (embeddyn/agents/assistant.py)
        self.tube: Any = None                        # the anode study of a scan (fieldlink.py)
        self.mechanical: Any = None                  # SolidCraft: designs, CLI and window (Mechanical workspace)
        self.uidesign: Any = None                    # the UI designer process (UI workspace)
        self.bench: Any = None                       # the test bench process, pyontrust (Bench workspace)
        self.computer: Any = None                    # System Monitor: this computer (Computer workspace)
        self._states: Any = None                     # CHSM's editor (States workspace), in this process
        self.programmers: dict[str, Any] = {}        # OpenOCD Studio and openFPGALoader Control Center processes
        self.token: str | None = None                # access token: required when the Lab listens beyond localhost
        self.service_log: list[str] = []             # automatic workspace-service starts (the desktop app)
        self._services_started = False
        self.instance: Any = None                    # this Lab among the Labs that run (instances.py)
        self.can_restart = False                     # the program that serves it knows how (cli.py, local/desktop.py)
        self.restarting = False
        self.project_stamps: dict[str, int] = {}     # project file -> its time on disk when this Lab read or wrote it

    @property
    def live_circuit(self) -> Any:
        with self.lock:
            if self._live is None:
                from .livecircuit import LiveCircuit
                self._live = LiveCircuit()
            return self._live

    @property
    def spice(self) -> Any:
        with self.lock:
            if self._spice is None:
                from .spiceview import SpiceView
                self._spice = SpiceView()
            return self._spice

    def studio(self) -> Any:
        with self.lock:
            if self._studio is None:
                from .studio import Studio
                self._studio = Studio()
            return self._studio

    def states(self) -> Any:
        """The service behind the state machine editor (statechart/live.py)."""
        with self.lock:
            if self._states is None:
                from ..statechart.live import make_service
                # the editor's Open and Save As dialogs browse these folders: also the project's own folder and home
                project = [self.startup.resolve().parent] if self.startup else []
                roots = [EXAMPLES / "statecharts", *(Path(lib["path"]) for lib in _library_list() if lib.get("path")), Path.cwd(),
                         *project, Path.home()]
                self._states = make_service(self.latest_session, roots)
            return self._states

    def workspace_services(self, port: int) -> dict[str, Any]:
        """The frameable workspace tools, with this Lab's origins filled in."""
        from .testbench import TestBench
        from .harness import HarnessStudio
        from .hdl import HdlDesigner
        from .pins import PinConfigurator
        from .uidesign import UiDesigner

        origins = [f"http://127.0.0.1:{port}", f"http://localhost:{port}"]
        with self.lock:
            if self.pins is None:
                self.pins = PinConfigurator()
            if self.hdl is None:
                self.hdl = HdlDesigner()
            if self.harness is None:
                self.harness = HarnessStudio()
            self.harness.embedders = origins
            if self.uidesign is None:
                self.uidesign = UiDesigner()
            self.uidesign.embedders = origins
            if self.bench is None:
                self.bench = TestBench()
            self.bench.embedders = origins
            return {"pins": self.pins, "hdl": self.hdl, "harness": self.harness, "uidesign": self.uidesign, "bench": self.bench}

    def _service_note(self, text: str) -> None:
        with self.lock:
            self.service_log.append(text)
            del self.service_log[:-80]

    def programmer(self, key: str, port: int) -> Any:
        """OpenOCD Studio ("probe") or the openFPGALoader Control Center ("loader"); only this Lab may frame it."""
        from .programmers import TOOLS
        with self.lock:
            if key not in self.programmers:
                self.programmers[key] = TOOLS[key]()
            self.programmers[key].embedders = [f"http://127.0.0.1:{port}", f"http://localhost:{port}"]
            return self.programmers[key]

    def autostart_workspace_services(self, port: int) -> None:
        """Start every workspace tool in the background: pin configurator, HDL designer, harness, UI designer,
        OpenOCD Studio, the openFPGALoader Control Center and the test bench. Every way of starting the Lab calls this (the
        command line, the desktop app, the VS Code extension, the local studio); EMBEDDYN_AUTOSTART_SERVICES=0
        or ``--no-services`` turns it off.

        A tool that is not ready is made ready first (provision.py): its submodule fetched, its packages installed,
        its page built; one tool at a time, in the background, so the Lab opens at once. What cannot be set up here
        is noted, and the workspace shows the reason. SolidCraft is a CAD window, not a service: it is not started,
        but its programs are built when they are missing.
        """
        with self.lock:
            if self._services_started:
                return
            self._services_started = True
        from .programmers import TOOLS
        from ... import modules
        services = {name: tool for name, tool in {**self.workspace_services(port), **{key: self.programmer(key, port) for key in TOOLS}}.items()
                    if modules.starts(name)}             # not those of modules nobody chose

        def launch(name: str, service: Any) -> None:
            try:
                status = service.start()
            except Exception as error:                 # noqa: BLE001 - one optional tool must not stop the others
                self._service_note(f"{name}: not auto-started: {type(error).__name__}: {error}")
                return
            self._service_note(f"{name}: started{(' at ' + status['url']) if status.get('url') else ''}")

        starting = [threading.Thread(target=launch, args=(name, service), name=f"{name}-autostart", daemon=True)
                    for name, service in services.items()]
        for thread in starting:
            thread.start()

        def build_cad() -> None:                       # no service to start, but its programs are built if they are not
            for thread in starting:                    # last: a cold Rust build takes long, and set-ups go one at a time
                thread.join()
            try:
                from .mechanical import Mechanical
                with self.lock:
                    if self.mechanical is None:
                        self.mechanical = Mechanical()
                if not self.mechanical.prepare():
                    self._service_note("mechanical: SolidCraft is not built, and could not be built here")
                if not self.mechanical.prepare_web():
                    self._service_note(f"mechanical: SolidCraft is not in the tab: {self.mechanical.web_error or 'its browser edition is not built'}")
            except Exception as error:                 # noqa: BLE001
                self._service_note(f"mechanical: not set up: {type(error).__name__}: {error}")

        if modules.starts("mechanical"):
            threading.Thread(target=build_cad, name="mechanical-setup", daemon=True).start()

    def latest_session(self) -> RunSession | None:
        runs = [s for s in list(self.sessions.values()) if isinstance(s, RunSession)]
        return runs[-1] if runs else None

    def session(self, session_id: str) -> RunSession:
        try:
            return self.sessions[session_id]
        except KeyError:
            raise LookupError(f"unknown run session {session_id}") from None

    def new_session(self, session: RunSession) -> RunSession:
        with self.lock:
            for old in list(self.sessions.values()):     # one live run at a time: simulators share ports
                if not old.finished:
                    old.stop()
            finished = [k for k, s in self.sessions.items() if s.finished]
            for key in finished[:-4]:
                self.sessions.pop(key, None)
            self.sessions[session.id] = session
        if self.history.place is not None:
            session.history = self.history
        return session.start()

    def assistant(self) -> Any:
        from ...agents.assistant import Assistant
        with self.lock:
            if self._assistant is None:
                self._assistant = Assistant(self.history, self.new_session, lambda: any(not s.finished for s in list(self.sessions.values())))
            return self._assistant

    def runs(self) -> dict[str, Any]:
        for session in list(self.sessions.values()):     # one that has just ended is still being written
            if session.finished:
                session.join(10)
        return self.history.listing()

    def stop_all(self) -> None:
        from . import provision
        provision.cancel()                               # a build that runs must not outlive the Lab
        if self.instance is not None:
            self.instance.close()
        if self._assistant is not None:                  # before its run and its model end
            self._assistant.stop()
            from ...agents import llama
            llama.download.cancel()
            llama.server.stop()
        for session in self.sessions.values():
            session.stop()
        for session in self.sessions.values():
            session.join(10)
        if self._live is not None:
            self._live.stop()
        self.performance.close()                         # before the OpenOCDs of the sessions end
        if self._studio is not None:
            self._studio.close()
        if self._states is not None:
            self._states.close()
        if self.pins is not None:
            self.pins.stop()
        if self.hdl is not None:
            self.hdl.stop()
        if self.harness is not None:
            self.harness.stop()
        if self.tube is not None:
            self.tube.cancel()
        if self.rffield is not None:
            self.rffield.cancel()
        if self.mechanical is not None:
            self.mechanical.stop()
        if self.uidesign is not None:
            self.uidesign.stop()
        if self.bench is not None:
            self.bench.stop()
        if "embeddyn.mechatronics.gui.stations" in sys.modules:
            sys.modules["embeddyn.mechatronics.gui.stations"].stop_all()
        for name in ("laser", "slicer"):                 # a laser's job must not run on with nobody to stop it
            if f"embeddyn.mechatronics.gui.{name}" in sys.modules:
                sys.modules[f"embeddyn.mechatronics.gui.{name}"].stop()
        if self.computer is not None:
            self.computer.stop()
        for tool in self.programmers.values():
            tool.stop()


def make_handler(state: LabState):
    class Handler(BaseHTTPRequestHandler):
        server_version = "EmbeddynLab/1.0"

        def log_message(self, format: str, *args: Any) -> None:        # quiet by default
            if os.environ.get("EMBEDDYN_LAB_VERBOSE"):
                super().log_message(format, *args)

        # helpers -------------------------------------------------------------
        def _send(self, status: int, body: bytes, content_type: str, extra: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, payload: Any, status: int = 200) -> None:
            if status >= 400:                              # every error is a problem details object (problems.py)
                from ...problems import CONTENT_TYPE, as_problem
                body = as_problem(payload, status)
                body.setdefault("instance", urlparse(self.path).path)
                return self._send(status, json.dumps(body, allow_nan=False, default=str).encode(), CONTENT_TYPE)
            self._send(status, json.dumps(payload, allow_nan=False, default=str).encode(), "application/json")

        def _body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length > 32 * 1024 * 1024:
                raise ValueError("request too large")
            data = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(data, dict):
                raise ValueError("expected a JSON object")
            return data

        def _same_origin(self) -> bool:
            """Reject cross-site requests: another web page must not drive the local API."""
            origin = self.headers.get("Origin")
            if not origin:
                return True
            host = self.headers.get("Host", "")
            return urlparse(origin).netloc == host

        def _authorized(self) -> bool:
            """With an access token set (server, Docker, desktop), every request carries it: an
            ``Authorization: Bearer`` header, or the cookie that opening ``/?token=...`` once sets."""
            token = state.token
            if not token or urlparse(self.path).path == "/api/health":
                return True
            header = self.headers.get("Authorization", "")
            if header.startswith("Bearer ") and hmac.compare_digest(header[7:].strip(), token):
                return True
            for item in self.headers.get("Cookie", "").split(";"):
                name, _, value = item.strip().partition("=")
                if name in (self._cookie(), COOKIE) and hmac.compare_digest(value, token):   # COOKIE: set before the name had the port
                    return True
            return False

        def _cookie(self) -> str:
            """The cookie's name carries the port the browser uses: cookies are shared by every port of a host, and
            two Labs side by side, each with a token of its own, must not overwrite each other's."""
            port = self.headers.get("Host", "").rpartition(":")[2]
            return f"{COOKIE}_{port}" if port.isdigit() else COOKIE

        def _plugin_answer(self, method: str, path: str, given: dict[str, Any]) -> None:
            """What a route of a plugin gives (embeddyn/plugins.py): JSON, or (bytes, content type)."""
            from ... import plugins
            made = plugins.answer(method, path, given)
            if isinstance(made, tuple) and len(made) == 2 and isinstance(made[0], bytes):
                return self._send(200, made[0], str(made[1]))
            return self._json(made)

        def _computer_page(self) -> None:
            """System Monitor's dashboard and its API, under the Lab's own address (computer.py)."""
            from . import computer
            rest = self.path.removeprefix("/computer")
            if not rest.startswith("/"):
                return self._send(302, b"", "text/plain", {"Location": "/computer/"})
            length = int(self.headers.get("Content-Length") or 0)
            if length > computer.LARGEST:
                self.close_connection = True
                return self._json({"error": "request too large"}, 413)
            body = self.rfile.read(length) if length else None
            try:
                status, headers, answer = self._computer().pass_on(self.command, rest.lstrip("/"), self.headers, body)
            except OSError as error:
                return self._json({"error": f"System Monitor does not answer: {error}"}, 502)
            self.send_response(status)
            for key, value in {"Cache-Control": "no-store", **headers, "Content-Length": str(len(answer))}.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(answer)

        def _discard_body(self) -> None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return
            while length > 0:
                chunk = self.rfile.read(min(length, 65536))
                if not chunk:
                    break
                length -= len(chunk)

        def _refuse(self) -> None:
            self._discard_body()
            url = urlparse(self.path)
            query = {k: v[-1] for k, v in parse_qs(url.query).items()}
            given = query.pop("token", None)
            if self.command == "GET" and given and state.token and hmac.compare_digest(given, state.token):
                target = url.path + (f"?{urlencode(query)}" if query else "")
                return self._send(303, b"", "text/plain", {
                    "Location": target or "/",
                    "Set-Cookie": f"{self._cookie()}={state.token}; Path=/; HttpOnly; SameSite=Strict"})
            if self.command == "GET" and not url.path.startswith("/api/"):
                return self._send(401, LOGIN_PAGE, "text/html; charset=utf-8")
            self._json({"error": "this Lab needs its access token (open it as /?token=...)"}, 401)

        def _refuse_origin(self) -> None:
            # drain the request body first: answering with unread body bytes still
            # in the socket makes Windows reset the connection before the reply lands
            self._discard_body()
            self._json({"error": "cross-origin request refused"}, 403)

        def _studio(self, method: str) -> None:
            """The Studio workspaces' API (/api/studio/...): see studio.py."""
            from .studio import Reply, StudioError
            url = urlparse(self.path)
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length > 600 * 1024 * 1024:
                    return self._json({"detail": "request too large"}, 413)
                body = self.rfile.read(length) if length else b""
                result = state.studio().handle(method, url.path.removeprefix("/api/studio"), parse_qs(url.query),
                                               self.headers.get("Content-Type", ""), body)
                if isinstance(result, Reply):
                    return self._send(200, result.body, result.content_type, result.headers)
                return self._json(result)
            except StudioError as error:
                self._json({"detail": str(error)}, error.status)
            except LookupError as error:
                self._json({"detail": str(error)}, 404)
            except Exception as error:                 # noqa: BLE001
                self._json({"detail": f"{type(error).__name__}: {error}"}, 500)

        # routing -------------------------------------------------------------
        def do_DELETE(self) -> None:
            if not self._authorized():
                return self._refuse()
            if not self._same_origin():
                return self._refuse_origin()
            if self.path.startswith("/api/studio/"):
                return self._studio("DELETE")
            if self.path.startswith("/computer/"):
                return self._computer_page()
            self._json({"error": "not found"}, 404)

        def do_PUT(self) -> None:                      # only System Monitor's page uses it
            if not self._authorized():
                return self._refuse()
            if not self._same_origin():
                return self._refuse_origin()
            if self.path.startswith("/computer/"):
                return self._computer_page()
            self._discard_body()
            self._json({"error": "not found"}, 404)

        def _live_pictures(self, query: dict[str, str]) -> None:
            from . import pictures
            signal, chosen = query.get("signal", ""), query.get("session", "")
            if not signal:
                return self._json({"error": "which camera? ?signal=<its signal>"}, 400)
            scale = min(8, max(1, int(query.get("scale") or 1)))
            self.send_response(200)
            self.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={pictures.BOUNDARY}")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                for part in pictures.stream(lambda: state.sessions.get(chosen) if chosen else next(reversed(list(state.sessions.values())), None), signal, scale):
                    self.wfile.write(part)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionError, OSError):
                pass                                             # the player has gone

        def do_GET(self) -> None:
            if not self._authorized():
                return self._refuse()
            url = urlparse(self.path)
            query = {k: v[-1] for k, v in parse_qs(url.query).items()}
            if url.path.startswith("/api/studio/"):
                return self._studio("GET")
            if url.path == "/computer" or url.path.startswith("/computer/"):
                return self._computer_page()
            try:
                if url.path == "/api/health":
                    return self._json({"ok": True, "app": "embeddyn-lab", "version": _version(), "installed": bool(getattr(sys, "frozen", False))})
                if url.path.startswith(("/api/help/", "/help/files/")):   # the documentation in the Lab (helpdocs.py)

                    from . import helpdocs
                    try:
                        if url.path == "/api/help/index":
                            return self._json(helpdocs.index(query.get("refresh") == "1"))
                        if url.path == "/api/help/page":
                            return self._json(helpdocs.page(query.get("path", "")))
                        if url.path.startswith("/help/files/"):
                            body, kind = helpdocs.asset(unquote(url.path.removeprefix("/help/files/")))
                            return self._send(200, body, kind, {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
                                                                "X-Content-Type-Options": "nosniff"})
                        return self._json({"error": "no such help request"}, 404)
                    except ValueError as error:
                        return self._json({"error": str(error)}, 400)
                    except FileNotFoundError as error:
                        return self._json({"error": str(error)}, 404)
                if url.path == "/api/fs":                  # the Browse buttons' folder listings
                    if not self._same_origin():
                        return self._refuse_origin()
                    from .filebrowse import listing
                    return self._json(listing(query.get("path", ""), query.get("kind", "file"), query.get("ext", ""),
                                              query.get("hidden") == "1"))
                if url.path == "/api/v1/tools" or url.path.startswith("/api/v1/tools/"):   # tool manifests (tools.py)
                    from .tools import BY_ID, listing
                    wanted = url.path.removeprefix("/api/v1/tools").strip("/")
                    if wanted and wanted not in BY_ID:
                        return self._json({"error": f"no tool {wanted!r} (tools: {', '.join(BY_ID)})"}, 404)
                    items = listing(self._tool_status, wanted)
                    return self._json(items[0] if wanted else {"tools": items})
                if url.path == "/api/pins":
                    return self._json(self._pins().status(refresh=query.get("refresh") == "1"))
                if url.path == "/api/hdl":
                    return self._json(self._hdl().status(refresh=query.get("refresh") == "1"))
                if url.path == "/api/harness":
                    return self._json(self._harness().status(refresh=query.get("refresh") == "1"))
                if url.path == "/api/harness/connectors":            # a board's connectors (board.yaml): no RouteCore needed
                    from .. import devboards, partsbom
                    try:
                        return self._json(partsbom.connectors(devboards.board(query.get("board", ""))))
                    except KeyError as error:
                        return self._json({"error": str(error)}, 404)
                if url.path in ("/api/harness/parts", "/api/harness/part", "/api/harness/bom", "/api/harness/bom.csv"):
                    return self._harness_get(url.path.rsplit("/", 1)[-1], query)
                if url.path == "/api/arduino/parts":
                    return self._json(self._arduino_parts())
                if url.path == "/api/arduino/proto":
                    from ..arduino_parts import BY_ID, proto_name, webots_proto
                    part_id = query.get("id", "")
                    if part_id not in BY_ID:
                        return self._json({"error": f"unknown part {part_id!r}"}, 404)
                    return self._send(200, webots_proto(part_id).encode(), "text/plain; charset=utf-8",
                                      {"Content-Disposition": f'attachment; filename="{proto_name(part_id)}.proto"'})
                if url.path in ("/api/probe", "/api/loader"):
                    return self._json(self._programmer(url.path[5:]).status(refresh=query.get("refresh") == "1"))
                if url.path == "/api/mechanical":
                    return self._json({**self._mechanical().status(), "job": self._rffield().status()})
                if url.path in ("/api/slicer/mesh", "/api/slicer/paths", "/api/slicer/gcode"):
                    from . import slicer
                    try:
                        file = slicer.store().path(query.get("name", "")) if url.path.endswith("mesh") else slicer.result("paths.bin" if url.path.endswith("paths") else "plate.gcode")
                    except LookupError as error:
                        return self._json({"error": str(error)}, 404)
                    called = re.sub(r"[^\w.+-]+", "-", query.get("name", "") or "plate")
                    more = {"Content-Disposition": f'attachment; filename="{called}.gcode"'} if url.path.endswith("gcode") else {"Cache-Control": "max-age=86400"} if url.path.endswith("mesh") else {}
                    return self._send(200, file.read_bytes(), "application/octet-stream", {**more, "X-Content-Type-Options": "nosniff"})
                if url.path in ("/api/gears/mesh", "/api/watch/mesh"):
                    from . import gears, watch
                    try:
                        return self._send(200, (watch if "watch" in url.path else gears).mesh(query.get("name", "")), "application/octet-stream", {"Cache-Control": "max-age=86400", "X-Content-Type-Options": "nosniff"})
                    except LookupError as error:
                        return self._json({"error": str(error)}, 404)
                if url.path == "/api/mechanical/file":           # a design, for SolidCraft in the tab
                    try:
                        body, tag = self._mechanical().read(query.get("name", ""))
                    except (ValueError, OSError) as error:
                        return self._json({"error": str(error)}, 404)
                    return self._send(200, body, "application/octet-stream", {"ETag": tag, "X-Content-Type-Options": "nosniff"})
                if url.path == "/cad" or url.path.startswith("/cad/"):
                    return self._cad(url.path)
                if url.path == "/api/mechanical/preview":
                    try:
                        picture = self._mechanical().preview(query.get("name", ""))
                    except (FileNotFoundError, RuntimeError, ValueError, OSError) as error:
                        return self._json({"error": str(error)}, 404)
                    return self._send(200, picture.read_bytes(), "image/png", {"Cache-Control": "no-store"})
                if url.path == "/api/uidesign":
                    return self._json(self._uidesign().status(refresh=query.get("refresh") == "1"))
                if url.path == "/api/computer":
                    return self._json(self._computer().status(refresh=query.get("refresh") == "1"))
                if url.path == "/api/bench":
                    from .testbench import measurements
                    bench = self._bench()
                    now = bench.status(refresh=query.get("refresh") == "1")
                    return self._json({**now, "measurements": measurements(bench.place) if now["running"] or not bench.place else []})
                if url.path == "/api/leds":                  # the LEDs workspace: presets and playlists (leds.py)
                    from . import leds
                    return self._json(leds.load())
                if url.path == "/api/builder":
                    from . import builder
                    return self._json({"templates": builder.TEMPLATES, "parts": builder.all_saved(),
                                       "folder": str(builder.parts_dir()), "libraries": _library_list(), "domains": list(builder.DOMAINS)})
                if url.path == "/api/identify":               # the actuator identifier (identifier.py)
                    from ..identify import guided
                    return self._json({"kinds": guided.KINDS, "libraries": _library_list()})
                if url.path == "/api/identify/parts":
                    from . import identifier
                    return self._json(identifier.parts())
                if url.path == "/api/identify/now":
                    from . import identifier
                    return self._json({"fit": identifier.now(), "listen": identifier.LISTENER.now()})
                if url.path == "/api/identify/ports":
                    from . import identifier
                    return self._json(identifier.ports())
                if url.path == "/api/partlooks":              # what the parts look like (partlooks.py)
                    from . import partlooks
                    return self._json(partlooks.everything())
                if url.path == "/api/partkinds":             # the specialised part editors (partkinds.py)
                    from . import machines, partkinds
                    from .parts import setup_parts
                    return self._json({"saved": partkinds.all_saved(), "starts": machines.starts(), "libraries": _library_list(), "bases": setup_parts(),
                                       "folder": str(partkinds.builder.parts_dir())})
                if url.path == "/api/boards":
                    from . import boards
                    return self._json(boards.status())
                if url.path == "/api/board":
                    from . import boards
                    return self._json(boards.open_board(query.get("id", "")))
                if url.path == "/api/plugins":
                    from ... import plugins
                    return self._json({"plugins": plugins.listing()})
                if url.path == "/api/modules":              # what of embeddyn this computer has (embeddyn/modules.py)
                    from ... import modules
                    return self._json({**modules.status(), "absent": modules.absent_workspaces()})
                if url.path.startswith("/api/plugin/"):
                    return self._plugin_answer("GET", url.path.removeprefix("/api/plugin/"), query)
                if url.path.startswith("/plugin/"):
                    from ... import plugins
                    return self._file(plugins.web_file(unquote(url.path.removeprefix("/plugin/"))))
                if url.path == "/api/labsettings":           # the Settings workspace (labsettings.py)
                    from . import labsettings
                    return self._json(labsettings.status())
                if url.path == "/api/rfdesigns":             # the RF design page (rfdesign.py)
                    from . import rfdesign
                    return self._json(rfdesign.status())
                if url.path == "/api/rfdesign":
                    from . import rfdesign
                    return self._json(rfdesign.open_design(query.get("id", "")))
                if url.path == "/api/rfdesign/part":
                    from . import rfdesign
                    return self._json(rfdesign.part_file(query.get("name", "")))
                if url.path == "/api/rffield":               # RF studies in SolidCraft (rffield.py)
                    return self._json(self._rffield_status())
                if url.path == "/api/rfkicad":
                    from ...rf import kicad
                    return self._json(kicad.status())
                if url.path == "/api/rfboard":
                    from ...rf.board import service
                    return self._json(service.status())
                if url.path == "/api/rfkicad/layout":
                    from ...rf import kicad
                    return self._json(kicad.layout())
                if url.path == "/api/rffield/open":
                    from . import rffield
                    try:
                        return self._json(self._mechanical_do(lambda: rffield.open_design(self._mechanical(), query.get("design", ""))))
                    except ValueError as error:
                        return self._json({"error": str(error)}, 400)
                if url.path == "/api/controls":              # the Control workspace (control.py)
                    from . import control
                    return self._json(control.status())
                if url.path == "/api/control":
                    from . import control
                    return self._json(control.open_design(query.get("id", "")))
                if url.path == "/api/emulations":            # the emulation assigner (emulationmods.py)
                    from . import emulationmods
                    return self._json(emulationmods.status())
                if url.path == "/api/emulation":
                    from . import emulationmods
                    return self._json(emulationmods.open_emulation(query.get("id", "")))
                if url.path == "/api/emulation-platforms":
                    from . import emulationmods
                    return self._json(emulationmods.platforms())
                if url.path == "/api/actuators":             # the actuator designer (actuatormods.py)
                    from . import actuatormods
                    return self._json(actuatormods.status())
                if url.path == "/api/actuator":
                    from . import actuatormods
                    return self._json(actuatormods.open_actuator(query.get("id", "")))
                if url.path == "/api/displays":              # the display editor (displaymods.py)
                    from . import displaymods
                    return self._json(displaymods.status())
                if url.path == "/api/display-module":
                    from . import displaymods
                    return self._json(displaymods.open_module(query.get("id", "")))
                if url.path == "/api/display-model":
                    from . import displaymods
                    return self._json(displaymods.model(query))
                if url.path == "/api/board-search":
                    from . import boards
                    return self._json(boards.search(query.get("q", "")))
                if url.path == "/api/board-progress":
                    from . import boards
                    return self._json(boards.progress())
                if url.path == "/api/board-document":
                    from ..boardkit import documents
                    pdf = documents.inside(query.get("file", ""))
                    return self._send(200, pdf.read_bytes(), "application/pdf", {"Content-Disposition": f"inline; filename*=UTF-8''{quote(pdf.name)}"})
                if url.path == "/api/board-3d":
                    from . import boards
                    return self._json(boards.solid_of(query.get("board", "")))
                if url.path == "/api/board-models":
                    from . import boards
                    return self._json({"boards": boards.with_models()})
                if url.path == "/api/board-glb":
                    from . import boards
                    title, data = boards.glb_of(query.get("board", ""))
                    return self._send(200, data, "model/gltf-binary", {"Content-Disposition": f"inline; filename*=UTF-8''{quote(title)}.glb"})
                if url.path == "/api/board3d-file":          # an imported board's exact 3-D model, beside its project
                    project = Path(query.get("project", "")).expanduser().resolve()
                    model = project.parent / "board3d.json"
                    if query.get("file", "board3d.json") != "board3d.json" or project.suffix not in (".yaml", ".yml") \
                            or not project.is_file() or not model.is_file():
                        return self._json({"error": "no exact 3-D board beside this project"}, 404)
                    return self._send(200, model.read_bytes(), "application/json")
                if url.path == "/api/board-photo":
                    from . import boards
                    picture = boards.photo_file(query.get("board", ""))
                    return self._send(200, picture.read_bytes(), mimetypes.guess_type(picture)[0] or "image/jpeg")
                if url.path == "/api/stream":
                    return self._stream(state.session(query.get("session", "")), int(query.get("from", 0)))
                if url.path == "/api/instance":             # this Lab and the others that run (instances.py)
                    from . import instances
                    from .boardlink import boards_stamp
                    return self._json({**(state.instance.info() if state.instance else {"name": "Lab", "number": 1, "others": []}),
                                       "boards": boards_stamp(), "outdated": instances.outdated(), "pages": instances.pages(), "can_restart": state.can_restart})
                if url.path == "/api/state":
                    return self._json({"examples": _examples(), "designs": _designs(), "libraries": _library_list(), "parts": part_library(), "cwd": os.getcwd(),
                                       "startup": str(state.startup) if state.startup else None,
                                       "renode": bool(os.environ.get("RENODE_BIN")), "services": list(state.service_log)})
                if url.path == "/api/session":
                    return self._json(state.session(query.get("session", "")).info())
                if url.path == "/api/analyzer":
                    return self._json(_analyzer_rows(state.session(query.get("session", "")), int(query.get("from", 0))))
                if url.path == "/api/buses":
                    return self._json(_bus_activity(state.session(query.get("session", ""))))
                if url.path == "/api/pcap":
                    session = state.session(query.get("session", ""))
                    return self._send(200, _pcap(session, query.get("proto", "can")), "application/vnd.tcpdump.pcap",
                                      {"Content-Disposition": f'attachment; filename="run-{session.id}-'
                                                              f'{query.get("proto", "can")}.pcap"'})
                if url.path == "/api/scan/image":
                    path = str(Path(query.get("path", "")).resolve())
                    if path not in state.scan_images or not Path(path).is_file():
                        return self._json({"error": "not found"}, 404)
                    kind = mimetypes.guess_type(path)[0] or "application/octet-stream"
                    return self._send(200, Path(path).read_bytes(), kind)
                if url.path == "/api/display":
                    png = state.session(query.get("session", "")).display_png(query.get("signal", ""))
                    if png is None:
                        return self._json({"error": "no frame yet"}, 404)
                    return self._send(200, png, "image/png", {"Cache-Control": "no-store"})
                if url.path == "/api/solid":                     # a block that is milled from several sides (solidwork.py)
                    made = state.session(query.get("session", "")).solid_shape(query.get("signal", ""), query.get("view", ""))
                    if made is None:
                        return self._json({"error": "nothing yet"}, 404)
                    return self._send(200, made, "application/octet-stream", {"Cache-Control": "no-store"})
                if url.path == "/api/depth":                     # a time-of-flight camera: mm, 16 bits, low byte first
                    mm = state.session(query.get("session", "")).depth(query.get("signal", ""))
                    if mm is None:
                        return self._json({"error": "no picture yet"}, 404)
                    return self._send(200, mm.astype("<u2").tobytes(), "application/octet-stream", {"X-Width": str(mm.shape[1]), "X-Height": str(mm.shape[0])})
                if url.path == "/api/camera.mjpg":               # Motion JPEG, for a browser, VLC, ffmpeg, OpenCV
                    return self._live_pictures(query)
                if url.path == "/api/recording":
                    from .pictures import recorded
                    film = recorded(query.get("name", ""))
                    return self._send(200, film.read_bytes(), "video/mp4" if film.suffix == ".mp4" else "video/x-msvideo",
                                      {"Content-Disposition": f'attachment; filename="{film.name}"'})
                if url.path == "/api/audio":
                    rate, first, samples = state.session(query.get("session", "")).audio(
                        query.get("signal", ""), int(query.get("from", -1)), float(query.get("gain", 1.0)))
                    return self._send(200, samples.astype("<i2").tobytes(), "application/octet-stream",
                                      {"X-Sample-Rate": str(rate), "X-First-Sample": str(first)})
                if url.path == "/api/audio.wav":
                    wav = state.session(query.get("session", "")).audio_wav(query.get("signal", ""),
                                                                            float(query.get("gain", 1.0)))
                    return self._send(200, wav, "audio/wav", {"Content-Disposition": 'attachment; filename="speaker.wav"'})
                if url.path.startswith("/api/performance/"):     # what the firmware spends its instructions on
                    return self._json(state.performance.get(url.path.removeprefix("/api/performance/"), query))
                if url.path == "/api/runs":
                    return self._json(state.runs())
                if url.path == "/api/runs/csv":
                    run = query.get("id", "")
                    return self._send(200, state.history.csv(run).encode(), "text/csv",
                                      {"Content-Disposition": f'attachment; filename="run-{run}.csv"'})
                if url.path == "/api/csv":
                    session = state.session(query.get("session", ""))
                    return self._send(200, session.csv().encode(), "text/csv",
                                      {"Content-Disposition": f'attachment; filename="run-{session.id}.csv"'})
                if url.path.startswith("/chsm/"):
                    return self._states_get(url.path.removeprefix("/chsm/"))
                return self._static(url.path)
            except LookupError as error:
                self._json({"error": str(error)}, 404)
            except Exception as error:                 # noqa: BLE001
                self._json({"error": f"{type(error).__name__}: {error}"}, 500)

        def do_POST(self) -> None:
            if not self._authorized():
                return self._refuse()
            if not self._same_origin():
                return self._refuse_origin()
            url = urlparse(self.path)
            if url.path.startswith("/api/studio/"):
                return self._studio("POST")
            if url.path.startswith("/computer/"):
                return self._computer_page()
            if url.path.startswith("/chsm/api/"):
                return self._states_post(url.path.removeprefix("/chsm/api/"))
            if url.path == "/api/mechanical/file":
                return self._mechanical_save({k: v[-1] for k, v in parse_qs(url.query).items()}.get("name", ""))
            if url.path in ("/api/slicer/file", "/api/slicer/look", "/api/laser/file", "/api/laser/paths", "/api/laser/write", "/api/laser/picture", "/api/gears/write", "/api/watch/write", "/api/watch/listen"):
                return self._workshop(url.path, query := {k: v[-1] for k, v in parse_qs(url.query).items()}, query.get("name", ""))
            try:
                body = self._body()
                if url.path.startswith("/api/plugin/"):
                    return self._plugin_answer("POST", url.path.removeprefix("/api/plugin/"), body)
                handler = getattr(self, "_post_" + url.path.removeprefix("/api/").replace("/", "_"), None)
                if not url.path.startswith("/api/") or handler is None:
                    return self._json({"error": "not found"}, 404)
                return self._json(handler(body))
            except LookupError as error:
                self._json({"error": str(error)}, 404)
            except (ValueError, KeyError, TypeError, FileNotFoundError, yaml.YAMLError) as error:
                self._json({"error": f"{type(error).__name__}: {error}"}, 400)
            except Exception as error:                 # noqa: BLE001
                self._json({"error": f"{type(error).__name__}: {error}"}, 500)

        # API -----------------------------------------------------------------
        def _tool_status(self, tool: str) -> Any:
            """The status of a framed tool by its manifest id (tools.py)."""
            if tool in ("probe", "loader"):
                return self._programmer(tool).status()
            return {"pins": self._pins, "hdl": self._hdl, "harness": self._harness, "uidesign": self._uidesign,
                    "bench": self._bench, "computer": self._computer}[tool]().status()

        def _computer(self) -> Any:
            from .computer import Computer
            with state.lock:
                if state.computer is None:
                    state.computer = Computer()
                return state.computer

        def _post_computer_start(self, body: dict[str, Any]) -> dict[str, Any]:
            try:
                return self._computer().start()
            except (FileNotFoundError, RuntimeError, TimeoutError, OSError) as error:
                raise ValueError(str(error)) from error

        def _post_computer_stop(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"stopped": self._computer().stop(), **self._computer().status()}

        def _pins(self) -> Any:
            from .pins import PinConfigurator
            with state.lock:
                if state.pins is None:
                    state.pins = PinConfigurator()
                return state.pins

        def _post_pins_start(self, body: dict[str, Any]) -> dict[str, Any]:
            try:
                return self._pins().start()
            except (FileNotFoundError, RuntimeError, TimeoutError) as error:
                raise ValueError(str(error)) from error

        def _post_pins_stop(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"stopped": self._pins().stop(), **self._pins().status()}

        def _bench(self) -> Any:
            return state.workspace_services(self.server.server_address[1])["bench"]

        def _post_bench_start(self, body: dict[str, Any]) -> dict[str, Any]:
            try:
                return self._bench().start()
            except (FileNotFoundError, RuntimeError, TimeoutError) as error:
                raise ValueError(str(error)) from error

        def _post_bench_stop(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"stopped": self._bench().stop(), **self._bench().status()}

        def _post_bench_place(self, body: dict[str, Any]) -> dict[str, Any]:
            self._bench().move(str(body.get("place") or ""))        # the bench of a station (stations/), or of this computer
            return self._bench().status()

        def _post_bench_measured(self, body: dict[str, Any]) -> dict[str, Any]:
            """A measurement (``id`` of the bench's, or the text of a ``csv``): what is in it, or with ``signals`` into the
            run history of the open project."""
            from . import testbench
            table = (testbench.measurement(str(body["id"]), self._bench().place) if body.get("id") else
                     {**testbench.read_table(str(body["csv"])), "title": str(body.get("name") or "Measurement"),
                      "source": f"file: {body.get('name') or 'CSV'}"})
            if "signals" not in body:
                rows = table["rows"]
                return {**{k: table[k] for k in ("title", "names", "units")}, "rows": len(rows),
                        "from": float(rows[0, 0]), "to": float(rows[-1, 0]), "note": table.get("note", ""),
                        "error": table.get("error", "")}
            placed = testbench.arrange(table, dict(body["signals"]), float(body.get("start") or 0))
            return {"run": state.history.keep_measured(body["graph"], placed), **state.history.listing()}

        def _post_leds_save(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import leds
            return leds.save(body)

        def _post_leds_export(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import leds
            return leds.export(body)

        def _hdl(self) -> Any:
            from .hdl import HdlDesigner
            with state.lock:
                if state.hdl is None:
                    state.hdl = HdlDesigner()
                return state.hdl

        def _post_hdl_start(self, body: dict[str, Any]) -> dict[str, Any]:
            try:
                return self._hdl().start()
            except (FileNotFoundError, RuntimeError, TimeoutError) as error:
                raise ValueError(str(error)) from error

        def _post_hdl_stop(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"stopped": self._hdl().stop(), **self._hdl().status()}

        def _harness(self) -> Any:
            from .harness import HarnessStudio
            with state.lock:
                if state.harness is None:
                    state.harness = HarnessStudio()
                port = self.server.server_address[1]       # only the Lab's own page may show the studio in a frame
                state.harness.embedders = [f"http://127.0.0.1:{port}", f"http://localhost:{port}"]
                return state.harness

        def _arduino_parts(self) -> dict[str, Any]:
            """The Arduino bench by id: what the 3-D views draw (shape, size) and what a part is (pins, backends)."""
            from ..arduino_parts import catalog_items
            return {item["id"]: {"id": item["id"], "kind": item["kind"], "model": item["model"], "vendor": item["vendor"],
                                 "bus": item["bus"], "tier": item["tier"], "class": item["class"],
                                 **{k: v for k, v in item["metadata"].items() if k != "source"}}
                    for item in catalog_items()}

        def _post_arduino_webots(self, body: dict[str, Any]) -> dict[str, Any]:
            """Webots files for the given parts (all of them without ``ids``): a PROTO each and a world that shows them.
            They go to ``folder`` (default: ``webots/arduino`` under the project's folder, else the Lab data folder)."""
            from ..arduino_parts import BY_ID, webots_world
            ids = [str(i) for i in body.get("ids") or []] or None
            unknown = [i for i in ids or [] if i not in BY_ID]
            if unknown:
                raise ValueError(f"unknown parts: {', '.join(unknown)}")
            if body.get("folder"):
                base = Path(str(body["folder"])).expanduser()
            elif body.get("root"):
                base = Path(str(body["root"])) / "webots" / "arduino"
            else:
                data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
                base = data / "embeddyn" / "webots" / "arduino"
            world = webots_world(base / "arduino_parts.wbt", ids)
            return {"world": str(world), "protos": str(base / "protos"), "count": len(ids or BY_ID)}

        def _programmer(self, key: str) -> Any:
            return state.programmer(key, self.server.server_address[1])   # only the Lab's own page may frame it

        def _programmer_start(self, key: str, body: dict[str, Any]) -> dict[str, Any]:
            """Start the tool's GUI. A ``choice`` (target, board, part, …) comes back as ``link``: its page with that chosen."""
            tool = self._programmer(key)
            try:
                status = tool.start()
            except (FileNotFoundError, RuntimeError, TimeoutError) as error:
                raise ValueError(str(error)) from error
            choice = {str(name): str(value) for name, value in (body.get("choice") or {}).items()}
            return {**status, "link": tool.link(**choice) if choice else None}

        def _post_probe_start(self, body: dict[str, Any]) -> dict[str, Any]:
            return self._programmer_start("probe", body)

        def _post_probe_stop(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"stopped": self._programmer("probe").stop(), **self._programmer("probe").status()}

        def _post_loader_start(self, body: dict[str, Any]) -> dict[str, Any]:
            return self._programmer_start("loader", body)

        def _post_loader_stop(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"stopped": self._programmer("loader").stop(), **self._programmer("loader").status()}

        def _post_harness_start(self, body: dict[str, Any]) -> dict[str, Any]:
            try:
                return self._harness().start()
            except (FileNotFoundError, RuntimeError, TimeoutError) as error:
                raise ValueError(str(error)) from error

        def _post_harness_stop(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"stopped": self._harness().stop(), **self._harness().status()}

        def _harness_get(self, what: str, query: dict[str, str]) -> None:
            """RouteCore's parts store and BOM, through the Lab: parts?q&kind&family&mates&pins, part?id,
            bom?assembly[&q] (no assembly: the list of assemblies), bom.csv?assembly (a download)."""
            studio = self._harness()
            try:
                if what == "parts":
                    return self._json(studio.parts(query))
                if what == "part":
                    part = studio.part(query.get("id", ""))
                    return self._json(part if part else {"error": f"no part {query.get('id', '')}"}, 200 if part else 404)
                if what == "bom":
                    return self._json(studio.get_bom(query["assembly"], query.get("q", "")) if query.get("assembly") else studio.assemblies())
                name = query.get("assembly", "")
                return self._send(200, studio.bom_csv(name).encode("utf-8"), "text/csv; charset=utf-8",
                                  {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name or 'bom')}-bom.csv"})
            except (FileNotFoundError, RuntimeError, TimeoutError, OSError) as error:
                return self._json({"error": str(error)}, 400)

        def _post_harness_plan(self, body: dict[str, Any]) -> dict[str, Any]:
            """The open project's board connectors with what can plug into each (Harness workspace, Connectors)."""
            try:
                return self._harness().plan(body["graph"])
            except (FileNotFoundError, RuntimeError, TimeoutError, OSError) as error:
                raise ValueError(str(error)) from error

        def _post_harness_joints(self, body: dict[str, Any]) -> dict[str, Any]:
            """The cables of the project's machines, and what was changed on them by hand in RouteCore."""
            return self._harness().joints(body["graph"], str(body.get("known") or ""))

        def _post_harness_joints_take(self, body: dict[str, Any]) -> dict[str, Any]:
            done = self._harness().take_joints(body["graph"], [str(k) for k in body.get("cables") or []], [str(k) for k in body.get("alike") or []])
            return {**done, "parts": part_library()}

        def _post_harness_bom(self, body: dict[str, Any]) -> dict[str, Any]:
            """The open project's BOM sent to RouteCore's store (with the harness's lines), and the whole BOM back."""
            try:
                return self._harness().bom(body["graph"], harness=body.get("harness", True) is not False)
            except (FileNotFoundError, RuntimeError, TimeoutError, OSError) as error:
                raise ValueError(str(error)) from error

        def _post_harness_export(self, body: dict[str, Any]) -> dict[str, Any]:
            """The schematic as a RouteCore project, opened in the studio."""
            try:
                return self._harness().export(body["graph"], replace=bool(body.get("replace")))
            except FileExistsError as error:
                return {"exists": True, "message": str(error)}
            except (FileNotFoundError, RuntimeError, TimeoutError, OSError) as error:
                raise ValueError(str(error)) from error

        def _mechanical(self) -> Any:
            from .mechanical import Mechanical
            with state.lock:
                if state.mechanical is None:
                    state.mechanical = Mechanical()
                return state.mechanical

        def _mechanical_do(self, action: Any) -> dict[str, Any]:
            import subprocess
            try:
                return action()
            except FileExistsError as error:
                raise ValueError(str(error)) from error
            except (FileNotFoundError, RuntimeError, TimeoutError, OSError, subprocess.SubprocessError) as error:
                raise ValueError(str(error)) from error

        def _mechanical_save(self, name: str) -> None:
            """A design saved by SolidCraft in the tab: the file as it is, with the version it was made from."""
            from .mechanical import Changed
            length = int(self.headers.get("Content-Length") or 0)
            if length > 512 * 1024 * 1024:
                self.close_connection = True
                return self._json({"error": "the design is too large to save from the tab"}, 413)
            data = self.rfile.read(length)
            job = state.rffield.status() if state.rffield is not None else {}
            if job.get("state") == "running" and job.get("design") == name:
                return self._json({"error": f"a study of {name} is running and will write its results into it: save when it has finished, or use Save As"}, 409)
            try:
                if len(data) != length:
                    raise ValueError("the design did not arrive whole: nothing was saved")
                tag = self._mechanical().write(name, data, self.headers.get("If-Match") or "")
            except Changed as error:
                return self._json({"error": str(error)}, 409)
            except (ValueError, OSError) as error:
                return self._json({"error": str(error)}, 400)
            self._send(200, b"{}", "application/json", {"ETag": tag})

        def _cad(self, path: str) -> None:
            """SolidCraft's browser edition (solidcraft_web.py). Its program is large: the browser keeps it, with what
            it compiled of it, and only asks whether it is still the same."""
            from . import solidcraft_web
            if path == "/cad":
                self.send_response(302)
                self.send_header("Location", "/cad/")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            try:
                file, kind, tag = solidcraft_web.asset(path.removeprefix("/cad/"))
            except OSError as error:
                return self._json({"error": str(error)}, 404)
            same = self.headers.get("If-None-Match") == tag
            self.send_response(304 if same else 200)
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", "no-cache")
            if not same:
                body = file.read_bytes()
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not same:
                self.wfile.write(body)

        def _post_mechanical_web(self, body: dict[str, Any]) -> dict[str, Any]:
            """Build SolidCraft for the tab, in the background (the status says how far it is)."""
            mechanical = self._mechanical()
            if not mechanical.status()["setup"]:
                threading.Thread(target=mechanical.prepare_web, name="mechanical-web", daemon=True).start()
            return mechanical.status()

        def _post_mechanical_browser(self, body: dict[str, Any]) -> dict[str, Any]:
            """Open this workspace in the computer's own web browser: from a browser pane that cannot draw 3-D."""
            import webbrowser
            from urllib.parse import quote
            key = f"token={quote(state.token)}&" if state.token else ""
            if not webbrowser.open(f"http://127.0.0.1:{self.server.server_address[1]}/?{key}detach=mechanical"):
                raise ValueError("no web browser could be opened on this computer: open the Lab's address in one yourself")
            return {"opened": True}

        def _post_mechanical_new(self, body: dict[str, Any]) -> dict[str, Any]:
            created = self._mechanical_do(lambda: self._mechanical().create(str(body.get("name") or "")))
            return {**self._mechanical().status(), "created": created["name"]}

        def _post_mechanical_add(self, body: dict[str, Any]) -> dict[str, Any]:
            """Copy a design or STEP file from this computer into the designs folder."""
            added = self._mechanical_do(lambda: self._mechanical().add(str(body.get("path") or "")))
            return {**self._mechanical().status(), "created": added["name"]}

        def _post_mechanical_inspect(self, body: dict[str, Any]) -> dict[str, Any]:
            return self._mechanical_do(lambda: self._mechanical().inspect(str(body.get("name") or "")))

        def _post_mechanical_export(self, body: dict[str, Any]) -> dict[str, Any]:
            return self._mechanical_do(lambda: self._mechanical().export(str(body.get("name") or ""),
                                                                         str(body.get("format") or "")))

        def _post_mechanical_open(self, body: dict[str, Any]) -> dict[str, Any]:
            return self._mechanical_do(lambda: self._mechanical().open(body.get("name") or None))

        def _post_mechanical_close(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"stopped": self._mechanical().stop(), **self._mechanical().status()}

        def _post_mechanical_request(self, body: dict[str, Any]) -> dict[str, Any]:
            """One control request to the open SolidCraft window (its docs/control-protocol.md)."""
            result = self._mechanical_do(lambda: self._mechanical().request(str(body.get("method") or ""),
                                                                            body.get("params") or {}))
            return {"result": result}

        # state machines: the page and the service of externals/chsm, under /chsm/ ------------------------------
        def _states_get(self, name: str) -> None:
            from ..statechart import Missing
            try:
                service = state.states()
            except Missing as error:
                return self._json({"error": str(error)}, 404)
            if name == "api/events":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.close_connection = True
                events = service.events()
                try:
                    for batch in events:
                        self.wfile.write(f"data: {json.dumps(batch)}\n\n".encode() if batch else b": still here\n\n")
                        self.wfile.flush()
                except OSError:
                    return None
                finally:
                    events.close()
            found = service.page(name)
            return self._send(200, *found) if found else self._json({"error": "not found"}, 404)

        def _states_post(self, name: str) -> None:
            from ..statechart import Missing, library
            try:
                return self._json(state.states().call(name, self._body()))
            except (Missing, ValueError) as error:
                return self._json({"error": str(error)}, 400)
            except Exception as error:                 # noqa: BLE001
                told = isinstance(error, library().service.ServiceError)
                return self._json({"error": str(error) if told else f"{type(error).__name__}: {error}"}, 400 if told else 500)

        def _post_states_part(self, body: dict[str, Any]) -> dict[str, Any]:
            """A drawing as a node of the schematic; its path is kept relative to the project where it can be."""
            from .parts import state_machine_part
            path = state.states()._path(str(body["path"]))
            return instantiate_part(state_machine_part(path), str(body["id"]), Path(str(body.get("root") or os.getcwd())),
                                    dict(body.get("signals") or {}))

        def _uidesign(self) -> Any:
            from .uidesign import UiDesigner
            with state.lock:
                if state.uidesign is None:
                    state.uidesign = UiDesigner()
                port = self.server.server_address[1]       # only the Lab's own page may show the designer in a frame
                state.uidesign.embedders = [f"http://127.0.0.1:{port}", f"http://localhost:{port}"]
                # the frame keeps its session in a cookie, which a browser only sends when the designer is on the
                # same host name as the page around it: follow the name the Lab was opened with
                named = str(self.headers.get("Host") or "").lower().startswith("localhost")
                if not state.uidesign.running():
                    state.uidesign.host = "localhost" if named else "127.0.0.1"
                return state.uidesign

        def _post_uidesign_start(self, body: dict[str, Any]) -> dict[str, Any]:
            try:
                return self._uidesign().start(body.get("workspace") or None)
            except (FileNotFoundError, RuntimeError, TimeoutError, OSError) as error:
                raise ValueError(str(error)) from error

        def _post_uidesign_stop(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"stopped": self._uidesign().stop(), **self._uidesign().status()}

        def _post_uidesign_open(self, body: dict[str, Any]) -> dict[str, Any]:
            try:
                return self._uidesign().open(str(body.get("folder") or ""))
            except (FileNotFoundError, RuntimeError, OSError) as error:
                raise ValueError(str(error)) from error

        # the screen of a display on a board, designed in the UI workspace and run with LVGL (lvglscreens.py)
        def _post_lvgl_design(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import lvglscreens
            from .. import lvglkit
            try:
                return lvglscreens.design(body, self._uidesign())
            except (lvglkit.LvglError, FileNotFoundError, RuntimeError, TimeoutError, OSError) as error:
                raise ValueError(str(error)) from error

        def _post_lvgl_screen(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import lvglscreens
            return lvglscreens.screen(body)

        def _post_lvgl_render(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import lvglscreens
            return lvglscreens.render(body)

        def _post_lvgl_run(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import lvglscreens
            from .. import lvglkit
            try:
                return lvglscreens.run(body)
            except lvglkit.LvglError as error:
                raise ValueError(str(error)) from error

        def _post_hdl_projects(self, body: dict[str, Any]) -> dict[str, Any]:
            try:
                return {"projects": self._hdl().projects()}
            except (RuntimeError, OSError) as error:
                raise ValueError(str(error)) from error

        def _post_hdl_emulation(self, body: dict[str, Any]) -> dict[str, Any]:
            """A designer project becomes the FPGA of the FPGA boards dropped from now on."""
            from .. import devboards, fpga
            try:
                result = self._hdl().emulation(str(body.get("project") or ""))
            except (RuntimeError, OSError, fpga.FpgaError) as error:
                raise ValueError(str(error)) from error
            devboards.fpga_design_for_new_boards = Path(result["design"])
            result["boards"] = [b.name for b in devboards.BOARDS if b.fpga]
            return result

        def _post_pins_match(self, body: dict[str, Any]) -> dict[str, Any]:
            """Board packages of the pin configurator for the project's dev boards (by their MCU)."""
            from .. import devboards
            from .pins import board_matches
            mcus = []
            for part in body.get("parts") or []:          # dev board parts (devboard_<id>) name their MCU
                board = devboards.BY_ID.get(str(part).removeprefix("devboard_"))
                if board and board.mcu not in mcus:
                    mcus.append(board.mcu)
            for mcu in body.get("mcus") or []:           # or MCU names / board ids straight (identity.py resolves them)
                if str(mcu) not in mcus:
                    mcus.append(str(mcu))
            packages = [b.get("id") or b.get("name", "") for b in self._pins().boards()]
            return {"packages": packages, "matches": board_matches(mcus, packages)}

        def _pin_link(self, body: dict[str, Any], package: str = "") -> tuple[dict[str, Any], list[str], str, list[dict[str, Any]], Path]:
            """One firmware instance against the configurator: (instance, fitting packages, chosen one, its pins, plan file)."""
            from . import pinlink
            from .pins import board_matches
            graph = body["graph"]
            entry = next((n for n in pinlink.nodes(graph, Path(graph.get("root") or ".")) if n["node"] == body.get("node")), None)
            if entry is None:
                raise LookupError(f"{body.get('node')} is no firmware instance of this project")
            ids = [str(b.get("id") or b.get("name", "")) for b in self._pins().boards()]
            fitting = board_matches([entry["mcu"]], ids)[entry["mcu"]] if entry["mcu"] else []
            if entry["board"] in ids:                       # the configurator knows this very board
                fitting = [entry["board"], *(p for p in fitting if p != entry["board"])]
            file = pinlink.plan_path(graph, entry["node"], entry["plan"])
            try:
                planned = str((pinlink.load_plan(file) or {}).get("board_id") or "")
            except ValueError:
                planned = ""
            chosen = package or planned or entry["package"] or (fitting[0] if fitting else "")
            return entry, fitting, chosen, self._pins().pinout(chosen) if chosen else [], file

        def _post_pins_board(self, body: dict[str, Any]) -> dict[str, Any]:
            """The board builder's drawing as a board of the Lab ({document, path, part})."""
            from . import boardlink
            return {**boardlink.to_lab(body, self._uidesign() if body.get("part") else None), "parts": part_library()}

        def _post_pins_sync(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import boardlink
            done = boardlink.saved_plan(str(body["path"]))
            return {**done, "parts": part_library()} if done.get("board_changed") else done

        def _post_pins_of_board(self, body: dict[str, Any]) -> dict[str, Any]:
            """The pin plan of a Lab board, made when it has none."""
            from . import boardlink
            from .pins import board_matches
            if not self._pins().running():
                self._pins().start()
            mcu = str(body.get("mcu") or "")
            fitting = board_matches([mcu], [str(b.get("id") or b.get("name", "")) for b in self._pins().boards()])[mcu] if mcu else []
            return boardlink.open_plan(str(body["board"]), fitting[0] if fitting else "")

        def _post_pins_firmware(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import boardlink
            return {**boardlink.use_firmware(str(body["board"]), str(body["display"]), str(body["firmware"])), "parts": part_library()}

        def _post_pins_link(self, body: dict[str, Any]) -> dict[str, Any]:
            """The project's firmware instances, each compared with its pin plan (pinlink.py). Works without the
            configurator too: then only the instances and what they ask for."""
            from . import pinlink
            graph = body["graph"]
            running, found = self._pins().running(), []
            for entry in pinlink.nodes(graph, Path(graph.get("root") or ".")):
                item = {key: entry[key] for key in ("node", "label", "mcu", "board", "fixed")}
                item.update(signals=len(entry["wishes"]), packages=[], package=entry["package"], rows=[], problem="")
                file = pinlink.plan_path(graph, entry["node"], entry["plan"])
                item.update(plan=str(file), planned=file.is_file())
                if running and entry["wishes"]:
                    try:
                        _, item["packages"], item["package"], pins, _ = self._pin_link({"graph": graph, "node": entry["node"]})
                        if pins:
                            item["rows"] = pinlink.compare(entry, pins, pinlink.load_plan(file))
                    except (ValueError, LookupError, OSError) as error:
                        item["problem"] = str(error.args[0] if error.args else error)
                found.append(item)
            return {"running": running, "nodes": found}

        def _post_pins_plan(self, body: dict[str, Any]) -> dict[str, Any]:
            """Write the schematic's signals into the instance's plan; what the plan already says stays as it is."""
            from . import pinlink
            entry, _, package, pins, file = self._pin_link(body, str(body.get("package") or ""))
            if not package:
                raise ValueError(f"the pin configurator has no package for {entry['mcu'] or entry['label']}: make one from its data sheet")
            plan, added = pinlink.merge(entry, package, pins, pinlink.load_plan(file), body.get("picks") or {})
            pinlink.save_plan(file, plan)
            base = Path(body["graph"]["path"]).expanduser().resolve().parent if body["graph"].get("path") else None
            kept = os.path.relpath(file, base).replace(os.sep, "/") if base else str(file)
            return {"path": str(file), "saved": {"package": package, "plan": kept}, "added": added,
                    "rows": pinlink.compare(entry, pins, plan)}

        def _post_pins_moved(self, body: dict[str, Any]) -> dict[str, Any]:
            """The binding of a signal as the plan has it, for the schematic to take over."""
            from . import pinlink
            entry, _, _, pins, file = self._pin_link(body)
            return pinlink.moved_binding(entry, pins, pinlink.load_plan(file) or {}, str(body.get("signal") or ""))

        # board editor (boardkit): import, draw, try in Renode, save as a dev board part
        def _post_board_import(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import boards
            return boards.import_board(body)

        def _post_board_fetch(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import boards
            return boards.fetch(body)

        def _post_board_datasheets(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import boards
            return boards.datasheets(body)

        def _post_board_photo(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import boards
            return boards.photo(body)

        def _post_board_preview(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import boards
            result = boards.preview(body)
            if result.get("photo") and result["panel"] and (mimetypes.guess_type(result["photo"])[0] or "").startswith("image/"):
                with state.lock:
                    state.scan_images.add(result["photo"])
                result["panel"]["photo"] = f"/api/scan/image?path={quote(result['photo'])}&v={int(os.path.getmtime(result['photo']))}"
            return result

        def _post_board_check(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import boards
            return boards.try_board(body)

        def _post_board_spice(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import boards
            return boards.spice_of(body)

        def _post_board_save(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import boards
            from . import boardlink
            saved = boards.save(body)
            try:
                plan = boardlink.saved_board(saved["folder"])          # its pin plan follows
            except (OSError, ValueError, KeyError) as error:
                plan = {"problem": f"the pin plan could not follow: {error}"}
            return {**saved, "plan": plan, "parts": part_library()}

        def _post_libraries(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import boards
            return {**boards.library_change(body), "parts": part_library(), "designs": _designs()}

        def _post_modules(self, body: dict[str, Any]) -> dict[str, Any]:
            """{modules: [names], remove: take away the downloaded tools of the others}. The work goes on in the background."""
            from ... import modules
            names = body.get("modules")
            if not isinstance(names, list):
                raise ValueError("modules: a list of names is needed")
            ids = modules.resolve(str(n) for n in names)
            modules.work.start(lambda note: modules.apply(ids, note, remove=bool(body.get("remove"))))
            return {**modules.status(), "absent": modules.absent_workspaces()}

        def _post_plugins(self, body: dict[str, Any]) -> dict[str, Any]:
            """{do: add | clone | new | on | off | install | remove | update | reload | settings, plugin, path, url, name, values}"""
            from ... import plugins
            what, name = str(body.get("do") or ""), str(body.get("plugin") or "")
            path = str(body.get("path") or "").strip()
            if what in ("add", "new") and not path:
                raise ValueError("enter the folder of the plugin")
            made, said = None, ""
            if what == "add":
                made = plugins.add(Path(path))
                said = f"{made.name} added. It is off until you switch it on"
            elif what == "new":
                made = plugins.new(Path(path), str(body.get("name") or ""))
                said = f"{made.name} is in {made.path}. It is off until you switch it on"
            elif what == "clone":
                made = plugins.clone(str(body.get("url") or "").strip())
                said = f"{made.name} is in {made.path}. It is off until you switch it on"
            elif what in ("on", "off"):
                made = plugins.switch(name, what == "on")
                said = f"{made.name} is {what}"
            elif what == "install":
                made = plugins.install(name)
                said = f"{made.name} has the packages it needs" + ("" if made.on else ". It is off until you switch it on")
            elif what == "remove":
                said = f"no longer used; its files stay in {plugins.forget(name)}"
            elif what == "update":
                said = plugins.update(name)
            elif what == "reload":
                plugins.reload()
                said = "The plugins are loaded again"
            elif what == "settings":
                made = plugins.save_settings(name, dict(body.get("values") or {}))
                said = f"The settings of {made.name} are saved"
            else:
                raise ValueError(f"unknown: {what}")
            return {"said": said, "plugins": plugins.listing(), "parts": part_library(), "designs": _designs()}

        def _post_board_delete(self, body: dict[str, Any]) -> dict[str, Any]:
            from ..boardkit import library
            return {"deleted": library.delete(str(body["id"]), str(body.get("library") or "")), "parts": part_library()}

        # the RF / EMC workspace and SolidCraft's antenna studies (rffield.py) -----------------------------------
        def _rffield(self) -> Any:
            from .rffield import Runner
            mechanical = self._mechanical()
            with state.lock:
                if state.rffield is None:
                    state.rffield = Runner(mechanical)
                return state.rffield

        def _rffield_status(self) -> dict[str, Any]:
            from . import mechanical, rffield
            return {"cli": bool(mechanical.cli()), "solver": bool(mechanical.solver()), "job": self._rffield().status(),
                    "designs": rffield.studies(self._mechanical()), "build": [mechanical.BUILD, mechanical.BUILD_SOLVER]}

        def _post_rffield_layout(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rffield
            doc = body.get("doc") or {}
            return self._mechanical_do(lambda: rffield.build(self._mechanical(), rffield.layout_model(doc), str(body.get("name") or "rf_layout"),
                                                             str(doc.get("name") or "RF layout"), bool(body.get("replace"))))

        def _post_rffield_patch(self, body: dict[str, Any]) -> dict[str, Any]:
            from ...rf.models import RectangularPatchSpec
            from . import rffield
            keys = ("target_frequency_hz", "dielectric_constant", "substrate_thickness_m", "loss_tangent", "reference_impedance_ohms", "width_m", "length_m", "feed_offset_m", "sweep_span_hz")
            spec = RectangularPatchSpec(**{k: float(body[k]) for k in keys if body.get(k) is not None})
            return self._mechanical_do(lambda: rffield.build(self._mechanical(), rffield.patch_model(spec), str(body.get("name") or "patch_antenna"),
                                                             "Patch antenna", bool(body.get("replace"))))

        def _post_rffield_antenna(self, body: dict[str, Any]) -> dict[str, Any]:
            from ...rf.design import antennas, service
            from . import rffield
            kind = str(body.get("kind") or "")
            model = {"h": 0.0, **antennas.model(kind, service.antenna_args(body))}
            return self._mechanical_do(lambda: rffield.build(self._mechanical(), model, str(body.get("name") or f"{kind}_antenna"), "Antenna", bool(body.get("replace"))))

        def _post_rffield_source(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rffield
            return self._mechanical_do(lambda: rffield.add_source(self._mechanical(), str(body.get("design") or ""), body))

        def _post_rffield_run(self, body: dict[str, Any]) -> dict[str, Any]:
            return self._mechanical_do(lambda: self._rffield().start(str(body.get("design") or ""), str(body.get("study") or "")))

        def _post_rffield_cancel(self, body: dict[str, Any]) -> dict[str, Any]:
            return self._rffield().cancel()

        def _post_rffield_result(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rffield
            return self._mechanical_do(lambda: rffield.result(self._mechanical(), str(body.get("design") or ""), str(body.get("study") or ""), body.get("doc")))

        def _post_rffield_field(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rffield
            return self._mechanical_do(lambda: rffield.field(self._mechanical(), str(body.get("design") or ""), str(body.get("study") or "")))

        # KiCad's plugin (rf/kicad_plugin) and what the page does with it ----------------------------------------
        def _post_rfkicad_install(self, body: dict[str, Any]) -> dict[str, Any]:
            from ...rf import kicad
            return kicad.install(str(body.get("version") or ""))

        def _post_rfkicad_send(self, body: dict[str, Any]) -> dict[str, Any]:
            from ...rf import kicad
            return kicad.send(body.get("doc") or {})

        def _post_rfkicad_placed(self, body: dict[str, Any]) -> dict[str, Any]:
            from ...rf import kicad
            return kicad.placed(body)

        def _post_rfkicad_study(self, body: dict[str, Any]) -> dict[str, Any]:
            from ...rf import kicad
            from . import mechanical, rffield
            model = kicad.board_model(body)
            made = self._mechanical_do(lambda: rffield.build(self._mechanical(), model, kicad.free_name(kicad.study_name(body), mechanical.data_dir()), "Copper from KiCad"))
            return {**made, "ports": len(model["ports"])}

        def _post_rfboard_act(self, body: dict[str, Any]) -> dict[str, Any]:       # a whole KiCad board (rf/board)
            from ...rf.board import service
            return service.plain(service.act(str(body.get("what") or ""), body))

        def _post_rffield_emission(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rffield
            return rffield.emission(body.get("emission") or {}, float(body.get("power") or 1), body.get("args") or {}, float(body.get("z0") or 50))

        def _post_rffield_heat(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rffield
            return self._mechanical_do(lambda: rffield.heat(self._mechanical(), body))

        def _post_rffield_airflow(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rffield
            return self._mechanical_do(lambda: rffield.airflow(self._mechanical(), str(body.get("design") or ""), str(body.get("study") or "")))

        def _post_detector_look(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import detectordesign
            return detectordesign.look(body)

        def _post_detector_modules(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import detectordesign
            return detectordesign.modules()

        def _post_rfdesign_run(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rfdesign
            return rfdesign.run(body)

        def _post_rfdesign_act(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rfdesign
            return rfdesign.act(body)

        def _post_rfdesign_tool(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rfdesign
            return rfdesign.tool(body)

        def _post_rfdesign_save(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rfdesign
            return rfdesign.save(body)

        def _post_rfdesign_keep(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rfdesign
            return rfdesign.keep(body)

        def _post_rfdesign_delete(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import rfdesign
            return rfdesign.delete(body)

        def _post_control_compute(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import control
            return control.compute(body)

        def _post_control_save(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import control
            return control.save(body)

        def _post_control_delete(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import control
            return control.delete(body)

        def _post_emulationmod_preview(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import emulationmods
            return emulationmods.preview(body)

        def _post_emulationmod_trial(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import emulationmods
            return emulationmods.trial(body)

        def _post_emulationmod_save(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import emulationmods
            return emulationmods.save(body)

        def _post_emulationmod_delete(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import emulationmods
            return emulationmods.delete(body)

        def _post_emulationmod_node(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import emulationmods
            return emulationmods.node(body)

        def _post_actuatormod_preview(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import actuatormods
            return actuatormods.preview(body)

        def _post_labsettings_save(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import labsettings
            return labsettings.save(dict(body.get("values") or {}))

        def _post_actuatormod_save(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import actuatormods
            return actuatormods.save(body)

        def _post_actuatormod_delete(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import actuatormods
            return actuatormods.delete(body)

        def _post_displaymod_preview(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import displaymods
            return displaymods.preview(body)

        def _post_displaymod_upload(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import displaymods
            return displaymods.upload(body)

        def _post_displaymod_save(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import displaymods
            return displaymods.save(body)

        def _post_displaymod_delete(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import displaymods
            return displaymods.delete(body)

        def _post_record(self, body: dict[str, Any]) -> dict[str, Any]:
            return state.session(str(body.get("session") or "")).record(str(body["signal"]), bool(body.get("on")))

        def _post_builder_test(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import builder
            return builder.simulate(dict(body["spec"]), dict(body.get("inputs") or {}),
                                    float(body.get("duration") or 1.0), body.get("step"))

        def _post_builder_save(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import builder
            result = builder.save(dict(body["spec"]), builder.home(body.get("library")))
            return {**result, "parts": part_library()}

        def _post_builder_delete(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import builder
            return {"deleted": builder.delete(str(body["id"]), builder.home(str(body.get("library") or ""))), "parts": part_library()}

        def _post_firmware_source(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import firmwaresource                   # the source, build script and pin plans of a placed firmware part
            return firmwaresource.look(body)

        def _post_firmware_edit(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import firmwaresource                   # ... opened in VS Code
            return firmwaresource.edit(body)

        def _post_nodeform_look(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import nodeform                         # a placed firmware part as a form (nodeform.js)
            return nodeform.look(body)

        def _post_nodeform_apply(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import nodeform                         # its signals and consoles
            return nodeform.apply(body)

        def _post_nodeform_firmware(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import nodeform                         # another program
            return nodeform.firmware(body)

        def _post_body_mesh(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import bodymodel                        # a model file in a 3-D body of one's own
            file, root = str(body.get("file") or ""), Path(str(body.get("root") or "."))
            stamp = bodymodel.stamp(file, root)
            if stamp and stamp == body.get("have"):         # the page has it as it is
                return {"stamp": stamp, "same": True}
            read = bodymodel.assembly if body.get("parts") else bodymodel.mesh
            return {**read(file, root, str(body.get("unit") or "")), "stamp": stamp}

        def _post_body_design(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import bodymodel                        # a shape of a 3-D body, to edit in SolidCraft
            return self._mechanical_do(lambda: bodymodel.design(self._mechanical(), str(body.get("file") or ""), Path(str(body.get("root") or ".")),
                                                                body.get("shape"), str(body.get("name") or "")))

        def _post_nodeform_attach(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import nodeform                         # CAN bridges and chips on its buses
            return nodeform.attach(body)

        def _post_milling(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import millingjobs                      # the G-code optimizer (gcodeopt.py)
            return millingjobs.do(body)

        def _post_nodeform_devices(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import nodeform                         # the chips there are models of
            return nodeform.devices(body)

        def _post_nodeform_detach(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import nodeform                         # signals from a file
            return nodeform.detach(body)

        def _post_identify_work(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import identifier
            return identifier.work(str(body["kind"]), dict(body.get("answers") or {}))

        def _post_identify_part(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import identifier
            return identifier.part(str(body["id"]))

        def _post_identify_read(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import identifier                       # a table: written, from a file, or a kept run of the Lab
            text = state.history.csv(str(body["run"])) if body.get("run") else str(body.get("text") or "")
            return identifier.keep(text, str(body.get("name") or ""))

        def _post_identify_assign(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import identifier
            return identifier.assign(str(body["record"]), str(body["part"]))

        def _post_identify_choose(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import identifier
            return identifier.choose(body)

        def _post_identify_fit(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import identifier
            return identifier.begin(body)

        def _post_identify_stop(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import identifier
            if body.get("what") == "listen":
                identifier.LISTENER.stop()
                return identifier.LISTENER.now()
            return identifier.stop()

        def _post_identify_sketch(self, body: dict[str, Any]) -> dict[str, Any]:
            from ..identify import record
            return {"text": record.sketch(body)}

        def _post_identify_listen(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import identifier
            return identifier.listen(body)

        def _post_partkind_check(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import partkinds
            return partkinds.check(dict(body["doc"]))

        def _post_machine_models(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import openmachines                     # the CAD of an open machine: how far it is, or fetch it
            which = str(body["id"])
            if which not in openmachines.MACHINES:
                raise ValueError(f"there is no machine {which!r}")
            return openmachines.start(which) if body.get("fetch") else openmachines.state(which)

        def _post_machine_import(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import machineimport                    # a machine from its CAD and the settings of its firmware
            if body.get("do") == "look":
                return machineimport.look(str(body["path"]))
            if body.get("do") in ("draft", "save"):
                return machineimport.start(dict(body["given"]), body["do"] == "save")
            now = machineimport.state(str(body["cad"]))
            return {**now, "parts": part_library()} if now.get("result") else now

        def _post_partkind_test(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import partkinds
            return partkinds.test(dict(body["doc"]), dict(body.get("inputs") or {}), float(body.get("duration") or 1.0))

        def _post_partkind_save(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import partkinds
            return {**partkinds.save(dict(body["doc"]), partkinds.builder.home(body.get("library"))), "parts": part_library()}

        def _post_partkind_place(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import systemparts                      # a system of parts: all of them, wired
            return systemparts.place(dict(body["graph"]), str(body["part"]), float(body.get("x") or 0), float(body.get("y") or 0))

        def _post_partkind_delete(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import partkinds
            return {"deleted": partkinds.delete(str(body["id"]), partkinds.builder.home(str(body.get("library") or ""))), "parts": part_library()}

        def _post_builder_catalog(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import builder
            return builder.from_catalog(dict(body["component"]))

        def _post_restart(self, body: dict[str, Any]) -> dict[str, Any]:
            """The Lab starts again, with the code that is on the disk now (instances.start_again)."""
            if not state.can_restart:
                raise ValueError("this Lab cannot start itself again: close it and open it")
            state.restarting = True
            threading.Timer(0.3, self.server.shutdown).start()      # after this answer is out
            return {"ok": True}

        def _post_instance_project(self, body: dict[str, Any]) -> dict[str, Any]:
            """The page says which project it has open, for the other Labs' list."""
            if state.instance is not None:
                state.instance.set_project(str(body.get("project") or ""))
            return {"ok": True}

        def _post_open(self, body: dict[str, Any]) -> dict[str, Any]:
            path = Path(str(body["path"])).expanduser()
            if not path.is_absolute():
                path = (Path(os.getcwd()) / path)
            if path.suffix not in {".yaml", ".yml"}:
                raise ValueError("open a .yaml project file")
            from ..boardkit import library
            library.use_project(path.parent)               # its own boards/ folder
            graph = load_graph(path)
            self._stamp(path)
            return graph

        def _stamp(self, path: Path) -> None:
            try:
                state.project_stamps[str(path.resolve())] = path.stat().st_mtime_ns
            except OSError:
                pass

        def _post_emusetup(self, body: dict[str, Any]) -> dict[str, Any]:
            """Emulation environment of a firmware project (emusetup.setup): env.sh, debug.sh, gdb.sh, VS Code
            tasks + cortex-debug launch and lab.yaml. Body: {board, project, elf, pinout?, port?, build?, force?}."""
            from ..emusetup import setup
            pinout = str(body.get("pinout") or "").strip()
            project = Path(str(body["project"])).expanduser()
            if pinout and not Path(pinout).expanduser().is_absolute():
                pinout = str(project / pinout)
            try:
                return setup(str(body["board"]), project, str(body["elf"]), pinout=Path(pinout).expanduser() if pinout
                             else None, port=int(body.get("port") or 3333), build_command=body.get("build") or None,
                             force=bool(body.get("force")))
            except FileNotFoundError as error:
                raise ValueError(str(error)) from error

        def _post_wokwi_import(self, body: dict[str, Any]) -> dict[str, Any]:
            """A Wokwi project as an unsaved Lab project: {path} of its folder (or diagram.json) on this computer,
            or {diagram, toml, root, name} uploaded from the browser."""
            from . import wokwi
            if body.get("path"):
                path = Path(str(body["path"])).expanduser()
                if not path.is_absolute():
                    path = Path(os.getcwd()) / path
                diagram, toml, folder = wokwi.read_folder(path)
                name = folder.name
            else:
                diagram, toml = body.get("diagram"), str(body.get("toml") or "")
                folder = Path(str(body.get("root") or os.getcwd())).expanduser().resolve()
                name = str(body.get("name") or "wokwi-project")
            result = wokwi.import_project(diagram, toml, folder, name)
            return {"graph": graph_from_raw(result["raw"], folder), "report": result["report"]}

        def _post_wokwi_export(self, body: dict[str, Any]) -> dict[str, Any]:
            """diagram.json (+ wokwi.toml) for the graph; written into {folder} when one is given."""
            from . import wokwi
            folder = None
            if body.get("folder"):
                folder = Path(str(body["folder"])).expanduser()
                if not folder.is_absolute():
                    folder = Path(body["graph"].get("root") or os.getcwd()) / folder
            result = wokwi.export_project(body["graph"], folder)
            if folder is not None:
                result["written"] = wokwi.write_folder(folder, result)
            return result

        def _post_new(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import labsettings                  # the defaults of a new project (Settings workspace)
            root = Path(str(body.get("root") or labsettings.value("projects_dir") or os.getcwd())).expanduser().resolve()
            graph = graph_from_raw({"name": body.get("name") or "untitled", "step_seconds": labsettings.value("step_seconds"),
                                    "duration_seconds": labsettings.value("duration_seconds"), "signals": {}}, root)
            return graph

        def _post_instantiate(self, body: dict[str, Any]) -> dict[str, Any]:
            return instantiate_part(str(body["part"]), str(body["id"]), Path(str(body.get("root") or os.getcwd())),
                                    dict(body.get("signals") or {}))

        def _post_ports(self, body: dict[str, Any]) -> dict[str, Any]:
            spec = dict(body["spec"])
            return {"ports": instance_ports(spec, Path(str(body.get("root") or os.getcwd())),
                                            dict(body.get("signals") or {}), list(body.get("couplings") or []))}

        def _post_enginepins(self, body: dict[str, Any]) -> dict[str, Any]:
            """The pins that a simulator of a plugin has with the settings in `spec`; {"pins": None} for another part."""
            from ..adapters.engine import pins
            spec = dict(body["spec"])
            return {"pins": pins(str(spec.get("model") or ""), (spec.get("options") or {}).get("parameters") or {}, Path(str(body.get("root") or os.getcwd())))}

        def _post_regraph(self, body: dict[str, Any]) -> dict[str, Any]:
            """The graph re-derived from its project document (after bus edits): bus nodes and wires follow
            the boards' event options; layout, view and the path are kept."""
            graph = body["graph"]
            path = Path(graph["path"]) if graph.get("path") else None
            fresh = graph_from_raw(raw_from_graph(graph), Path(str(graph.get("root") or os.getcwd())), path)
            fresh["path"] = graph.get("path")
            return {"graph": fresh}

        def _post_group_copies(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import groups
            return groups.copies(body["graph"], str(body.get("group") or ""), int(body.get("count") or 0), str(body.get("outside") or "same"))

        def _post_group_duplicate(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import groups
            return groups.duplicate(body["graph"], [str(i) for i in body.get("nodes") or []])

        def _post_group_sync(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import groups
            return groups.sync(body["graph"], str(body.get("prefer") or ""))

        def _post_group_follow(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import groups
            return groups.follow(body["graph"], str(body.get("group") or ""))

        def _post_wiring(self, body: dict[str, Any]) -> dict[str, Any]:
            from .document import wiring_issues
            return {"issues": wiring_issues(body["graph"])}

        def _post_yaml(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"yaml": to_yaml(raw_from_graph(body["graph"]))}

        def _post_yaml_parse(self, body: dict[str, Any]) -> dict[str, Any]:
            value = yaml.safe_load(str(body.get("text") or "")) or {}
            if not isinstance(value, dict):
                raise ValueError("expected a mapping")
            return {"value": value}

        def _post_yaml_dump(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"text": to_yaml(body.get("value") or {})}

        def _post_validate(self, body: dict[str, Any]) -> dict[str, Any]:
            graph = body["graph"]
            errors: list[str] = []
            warnings: list[str] = []
            try:
                project = project_from_graph(graph)
                from ..bindings import validate_project_bindings
                errors += validate_project_bindings(project)["errors"]
            except Exception as error:                 # noqa: BLE001
                errors.append(f"{type(error).__name__}: {error}")
            for node in graph.get("nodes") or []:
                for port in node.get("ports") or []:
                    if node.get("kind") == "instance" and port["direction"] == "in" and not port.get("signal") \
                            and port.get("mappable"):
                        warnings.append(f"{node['id']}.{port['name']} is unconnected (plant default applies)")
                    if node.get("kind") in {"instrument", "scene"} and not port.get("signal") and port["name"] == "A":
                        warnings.append(f"{node['id']} has no signal on channel A")
            from .document import wiring_issues
            for issue in wiring_issues(graph):
                (errors if issue["severity"] == "error" else warnings).append(issue["text"])
            return {"ok": not errors, "errors": errors, "warnings": warnings}

        # the design rule check (embeddyn/mechatronics/drc) ------------------------------------------------------
        def _post_drc(self, body: dict[str, Any]) -> dict[str, Any]:
            """Check the project. ``gate``: only when the settings ask for a check before a run."""
            from .. import drc
            if body.get("gate"):
                before = drc.settings(body["graph"])["before_run"]
                if before == "off":
                    return {"before_run": "off", "ok": True}
            return drc.run(body["graph"])

        def _post_drc_settings(self, body: dict[str, Any]) -> dict[str, Any]:
            """The rules, the settings as they add up for this project, and what they would be without its own."""
            from .. import drc
            graph = body["graph"]
            metadata = dict((graph.get("extra") or {}).get("metadata") or {})
            own = drc.clean(metadata.get("drc"), "the project")
            bare = {**graph, "extra": {**(graph.get("extra") or {}), "metadata": {**metadata, "drc": {"extends": own["extends"]} if own.get("extends") else {}}}}
            return {**drc.describe(), "project": own, "settings": drc.settings(graph), "below": drc.settings(bare)}

        def _post_drc_defaults(self, body: dict[str, Any]) -> dict[str, Any]:
            """Keep this project's rules as the user's defaults."""
            from .. import drc
            return {"path": str(drc.save_defaults(drc.settings_to_keep(body["graph"])))}

        def _post_drc_placement(self, body: dict[str, Any]) -> dict[str, Any]:
            from ..drc import physical
            return physical.views(body["graph"], arrange=bool(body.get("arrange")))

        def _post_save(self, body: dict[str, Any]) -> dict[str, Any]:
            graph = body["graph"]
            path = Path(str(body.get("path") or graph.get("path") or "")).expanduser()
            if not str(path) or path.suffix not in {".yaml", ".yml"}:
                raise ValueError("save as a .yaml file")
            if not path.is_absolute():
                path = Path(graph.get("root") or os.getcwd()) / path
            path = path.resolve()
            source = ((graph.get("extra") or {}).get("metadata") or {}).get("system", {}).get("source")
            if source and Path(source).resolve() == path:
                raise ValueError("this project is a system file built from blocks: Save would replace it with the "
                                 "flat project. Change the block files, or use Save as to write a flat copy.")
            _rebase(graph, path.parent)
            if source:                                     # a flat copy of a system: say where it came from
                metadata = graph.setdefault("extra", {}).setdefault("metadata", {})
                metadata["compiled_from"] = source
                metadata.pop("system", None)
            text = to_yaml(raw_from_graph(graph))
            project_from_graph(graph)                     # refuse to write an invalid project
            known = state.project_stamps.get(str(path))
            if known is not None and not body.get("overwrite") and path.is_file() and path.stat().st_mtime_ns != known:
                # another Lab (or an editor) wrote the file since this Lab read it: saving would drop that work
                where = [o["name"] for o in (state.instance.info()["others"] if state.instance else [])
                         if o.get("project") and Path(o["project"]).resolve() == path]
                raise ValueError("changed on disk: " + path.name + " was written since this Lab opened it"
                                 + (f' (it is also open in the Lab "{where[0]}")' if where else ""))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# Saved by embeddyn Lab. Layout and instruments live in metadata.gui.\n" + text,
                            encoding="utf-8")
            self._stamp(path)
            return {"path": str(path), "graph": load_graph(path), "designs": _designs()}

        # breadboard view -----------------------------------------------------
        def _post_breadboard_circuits(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"circuits": breadboard.circuit_instances(body["graph"]), "palette": breadboard.palette(),
                    "examples": [str(p) for p in sorted((EXAMPLES / "circuits").glob("*.cir"))]}

        def _post_breadboard_open(self, body: dict[str, Any]) -> dict[str, Any]:
            return breadboard.open_board(_netlist_path(body))

        def _post_breadboard_new(self, body: dict[str, Any]) -> dict[str, Any]:
            """An empty board: a netlist with nothing in it yet, to build on."""
            path = _netlist_path(body)
            if path.exists():
                raise FileExistsError(f"{path} exists already: open it")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"* {path.stem}: built on the breadboard\n.end\n", encoding="utf-8")
            return breadboard.open_board(path)

        def _post_breadboard_layout(self, body: dict[str, Any]) -> dict[str, Any]:
            path = _netlist_path(body)
            result = breadboard.open_board(path)
            board = breadboard.auto_layout(breadboard.parse_netlist(result["netlist"]), name=path.stem)
            board["saved"] = False
            return {**result, "board": board, "check": breadboard.check_board(board)}

        def _post_breadboard_bench(self, body: dict[str, Any]) -> dict[str, Any]:
            # the whole project on the bench: the schematic's parts as modules around its circuit (bench.py)
            result = bench.bench_from_graph(body["graph"], fresh=bool(body.get("fresh")))
            models = {k: v[0] for k, v in breadboard.parse_netlist(result["netlist"]).models.items()} if result["netlist"] else {}
            return {**result, "models": models, "check": breadboard.check_board(result["board"])}

        def _post_breadboard_bench_save(self, body: dict[str, Any]) -> dict[str, Any]:
            return {"sidecar": str(bench.save_bench(body.get("project") or "", body["board"]))}

        def _post_breadboard_check(self, body: dict[str, Any]) -> dict[str, Any]:
            return breadboard.check_board(body["board"])

        def _post_breadboard_save(self, body: dict[str, Any]) -> dict[str, Any]:
            path = _netlist_path(body)
            if not path.exists():
                raise FileNotFoundError(str(path))
            return {"sidecar": str(breadboard.save_board(path, body["board"]))}

        def _post_breadboard_netlist(self, body: dict[str, Any]) -> dict[str, Any]:
            path = _netlist_path(body)
            original = path.read_text(encoding="utf-8") if path.exists() else None
            return {"text": breadboard.export_netlist(body["board"], original)}

        def _post_breadboard_export(self, body: dict[str, Any]) -> dict[str, Any]:
            path = _netlist_path(body)
            target = _netlist_path({"path": body.get("target") or str(path), "root": str(path.parent)})
            original = path.read_text(encoding="utf-8") if path.exists() else None
            target.write_text(breadboard.export_netlist(body["board"], original), encoding="utf-8")
            return {"path": str(target)}

        def _post_circuit_rewire(self, body: dict[str, Any]) -> dict[str, Any]:
            """The circuit schematic was wired: the breadboard follows (circuit.py)."""
            from . import circuit
            return {"board": circuit.rewire(body["board"], body.get("nets") or {})}

        def _post_circuit_save(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import circuit
            path = _netlist_path(body)
            if not path.exists():
                raise FileNotFoundError(str(path))
            return circuit.save_circuit(path, body["board"])

        def _post_breadboard_live(self, body: dict[str, Any]) -> dict[str, Any]:
            """The board as a running circuit: start (or go on after a change), run a while, repair a burnt part, stop."""
            live, action = state.live_circuit, body.get("do")
            if action == "start":
                path = _netlist_path(body)
                original = path.read_text(encoding="utf-8") if path.exists() else None
                return live.start(body["board"], original, body.get("values"), keep=bool(body.get("keep")))
            if action == "run":
                return live.run(float(body.get("seconds", 0.05)), body.get("set"), body.get("scope"))
            if action == "repair":
                live.repair(body.get("part"))
            else:
                live.stop()
            return {"ok": True}

        # analyses as in LTspice: AC, DC, noise, transient runs with steps and measurements ------------------
        def _post_spice_run(self, body: dict[str, Any]) -> dict[str, Any]:
            return state.spice.run(body, _netlist_path(body))

        def _post_spice_progress(self, body: dict[str, Any]) -> dict[str, Any]:
            return state.spice.progress()

        def _post_spice_stop(self, body: dict[str, Any]) -> dict[str, Any]:
            return state.spice.stop()

        def _post_spice_traces(self, body: dict[str, Any]) -> dict[str, Any]:
            return state.spice.traces(body)

        def _post_spice_at(self, body: dict[str, Any]) -> dict[str, Any]:
            return state.spice.at(body)

        def _post_spice_csv(self, body: dict[str, Any]) -> dict[str, Any]:
            step = body.get("step")
            return {"text": state.spice.result(body).csv(list(body.get("expressions") or []), int(step) if step is not None else None)}

        def _post_spice_import(self, body: dict[str, Any]) -> dict[str, Any]:
            from .spiceview import import_asc
            path = Path(str(body.get("path") or "")).expanduser()
            if path.suffix.lower() != ".asc":
                raise ValueError("an LTspice drawing (.asc) is needed")
            return import_asc(path.resolve(), _netlist_path(body, "target") if body.get("target") else None)

        # scan view: printed schematics (PDF, pictures) to a netlist and an imported board -----------------
        def _post_scan_run(self, body: dict[str, Any]) -> dict[str, Any]:
            from .scanview import run_scan
            result = run_scan(body)
            with state.lock:
                state.scan_images.update(str(Path(p["overlay"]).resolve()) for p in result["pages"] if p["overlay"])
            return result

        def _post_scan_board(self, body: dict[str, Any]) -> dict[str, Any]:
            from .pcbview import read
            result = read(body, state.boards)
            self._allow_images(result)
            return result

        def _post_scan_files(self, body: dict[str, Any]) -> dict[str, Any]:
            from .pcbview import read_files
            result = read_files(body, state.boards)
            self._allow_images(result)
            return result

        def _post_scan_marking(self, body: dict[str, Any]) -> dict[str, Any]:
            from .pcbview import marking
            result = marking(body, state.boards)
            self._allow_images(result)
            return result

        def _post_scan_crops(self, body: dict[str, Any]) -> dict[str, Any]:
            from .pcbview import crops
            result = crops(body, state.boards)
            with state.lock:
                state.scan_images.update(str(Path(crop["image"]).resolve()) for crop in result["crops"])
            return result

        def _post_smd_decode(self, body: dict[str, Any]) -> dict[str, Any]:
            from .pcbview import decode_marking
            return decode_marking(body)

        def _allow_images(self, result: dict[str, Any]) -> None:
            with state.lock:
                state.scan_images.update(str(Path(p["overlay"]).resolve()) for p in result["pages"] if p["overlay"])

        def _post_scan_import(self, body: dict[str, Any]) -> dict[str, Any]:
            from .scanview import import_board
            return import_board(body)

        # analyzer: frame sender, captures, decoder settings ------------------------------------------
        def _post_analyzer_inject(self, body: dict[str, Any]) -> dict[str, Any]:
            session = state.session(str(body["session"]))
            payload = body.get("payload")
            if not isinstance(payload, dict) or "data" not in payload:
                raise ValueError("payload must be an object with hex `data` (and `id` for CAN)")
            bytes.fromhex(str(payload["data"]))                      # refuse malformed hex here
            if payload.get("proto", "can") == "can":
                payload = {**payload, "proto": "can", "id": int(str(payload.get("id", 0)), 0)
                           if isinstance(payload.get("id"), str) else int(payload.get("id", 0))}
                if not 0 <= payload["id"] <= 0x1FFFFFFF or len(bytes.fromhex(payload["data"])) > 8:
                    raise ValueError("CAN id must be 0..0x1FFFFFFF and data at most 8 bytes")
            if not hasattr(session, "inject"):
                raise LookupError("captures cannot take frames: run the project")
            return session.inject(str(body.get("topic") or ""), payload, float(body.get("period_ms") or 0) / 1000.0,
                                  int(body.get("count") or 0))

        def _post_analyzer_inject_stop(self, body: dict[str, Any]) -> dict[str, Any]:
            session = state.session(str(body["session"]))
            if not hasattr(session, "stop_injection"):
                return {"injections": []}
            return session.stop_injection(body.get("id"))

        def _post_analyzer_medium(self, body: dict[str, Any]) -> dict[str, Any]:
            """Change a topic's impairments in the running simulation."""
            session = state.session(str(body["session"]))
            orchestrator = getattr(session, "_orchestrator", None)
            if orchestrator is None or session.finished:
                raise LookupError("the run is not active")
            spec = body.get("spec")
            if spec is not None and not isinstance(spec, dict):
                raise ValueError("spec must be an object or null")
            orchestrator.media.update(str(body.get("topic") or ""), spec)
            return {"media": orchestrator.media.specs()}

        def _post_analyzer_medium_check(self, body: dict[str, Any]) -> dict[str, Any]:
            """Link budget, cable and I2C checks for medium settings, without a run."""
            from ..comms.medium import Medium
            from ..comms.physical import RADIO, radio_link
            topic = str(body.get("topic") or "")
            spec = dict(body.get("spec") or {})
            medium = Medium(topic, spec)
            derived = medium.derived()
            link = spec.get("link")
            if link:
                proto = topic.split(".")[0]
                kinds = {"rfid": [("em4100", {"proto": "rfid", "air": "em4100"}), ("gen2 tag", {"proto": "rfid", "air": "gen2", "dir": "tag"})],
                         "lora": [(f"SF{sf}", {"proto": "lora", "sf": sf, "freq": 868.1}) for sf in (7, 9, 12)]}.get(
                    proto, [(proto, {"proto": proto if proto in RADIO else "ble", "channel": 6})])
                links = {}
                for name, sample in kinds:
                    for source, extra in [("", {}), *[(s, v) for s, v in (link.get("sources") or {}).items()]]:
                        budget = radio_link({**sample, "src": source}, link)
                        label = f"{source} {name}".strip() if source else name
                        links[label] = {k: budget[k] for k in ("distance_m", "rssi", "margin_db", "tag_power_dbm", "ber", "lost", "why")
                                        if k in budget}
                derived["links"] = links
            return {"derived": derived}

        def _post_analyzer_import(self, body: dict[str, Any]) -> dict[str, Any]:
            from ..comms.captures import read_capture
            path = Path(str(body.get("path") or "")).expanduser()
            if not str(body.get("path") or ""):
                raise ValueError("a capture path is needed")
            if not path.is_absolute():
                path = Path(str(body.get("root") or os.getcwd())) / path
            path = path.resolve()
            if path.suffix.lower() not in {".pcap", ".pcapng", ".cap", ".log", ".txt", ".candump", ".asc"}:
                raise ValueError("open a .pcap, .pcapng or candump .log capture")
            events = read_capture(path)
            graph = copy.deepcopy(dict(body.get("graph") or {}))
            if not body.get("canopen", True):                    # plain CAN: drop the CANopen decoder settings
                analyzer = ((graph.get("extra") or {}).get("metadata") or {}).get("analyzer")
                if isinstance(analyzer, dict):
                    analyzer.pop("canopen", None)
                    analyzer.pop("topics", None)
            else:
                analyzer = ((graph.get("extra") or {}).get("metadata") or {}).get("analyzer")
                if isinstance(analyzer, dict):
                    analyzer.pop("topics", None)                 # a capture has its own topics
            session = CaptureSession(graph, events, str(path))
            with state.lock:
                state.sessions[session.id] = session
            topics: dict[str, int] = {}
            for event in events:
                topics[event["topic"]] = topics.get(event["topic"], 0) + 1
            return {**session.info(), "topics": topics}

        def _post_analyzer_config(self, body: dict[str, Any]) -> dict[str, Any]:
            """New decoder settings for a run's analyzer (named fields...): decode it again."""
            session = state.session(str(body["session"]))
            config = dict(body.get("config") or {})
            graph = session.graph
            extra = graph.setdefault("extra", {})
            metadata = extra.setdefault("metadata", {})
            metadata["analyzer"] = config
            session.__dict__.pop("_analyzer", None)
            return {"ok": True}

        def _post_analyzer_dbc(self, body: dict[str, Any]) -> dict[str, Any]:
            from ..comms.analyzer import dbc
            return {"text": dbc(dict(body.get("config") or {}))}

        def _post_run(self, body: dict[str, Any]) -> dict[str, Any]:
            session = RunSession(body["graph"], mock=bool(body.get("mock")), realtime=bool(body.get("realtime")),
                                 speed=float(body.get("speed") or 1.0), duration=body.get("duration"), measure=body.get("measure") or False,
                                 debug=str(body.get("debug") or ""), debug_model=str(body.get("debug_model") or ""))
            state.new_session(session)
            return session.info()

        def _post_ai(self, body: dict[str, Any]) -> dict[str, Any]:
            """The AI assistant (embeddyn/agents): its conversation, its settings, and the model that embeddyn runs itself."""
            from ...agents import llama, llm
            do, assistant = str(body.get("do") or ""), state.assistant()
            if do == "poll":
                return assistant.poll(int(body.get("since") or 0), int(body.get("graph_since") or 0))
            if do == "ask":
                return assistant.ask(str(body.get("text") or ""), body.get("graph"))
            if do == "stop":
                assistant.stop()
                return {"stopped": True}
            if do == "clear":
                return assistant.clear()
            if do == "settings":
                return llm.shown()
            if do == "nearby":
                return {"servers": llm.nearby()}
            if do == "save":
                return llm.save(dict(body.get("values") or {}))
            use = {**llm.stored(), **{k: v for k, v in dict(body.get("values") or {}).items() if k in ("provider", "net_url", "ollama_url", "models_dir")}}
            try:
                if do == "models":                       # the key goes only to the address it was saved for
                    for key in ("net_url", "ollama_url"):
                        use[key] = llm.address(str(use[key]), "the server's address")
                    if use["net_url"] != llm.stored()["net_url"]:
                        use.pop("net_key", None)
                    return {"models": llm.models(use)}
                if do == "test":
                    if use["provider"] == "llamacpp":
                        llama.server.ensure(use)
                    return llm.test(use)
                if do == "llama-start":
                    llama.server.ensure(use)
            except llm.ModelError as error:
                raise ValueError(str(error)) from error
            if do == "llama-stop":
                llama.server.stop()
            elif do == "llama-builds":
                return {k: v for k, v in llama.builds().items() if k != "runtimes"}
            elif do == "llama-get-engine":
                llama.get_engine(use, str(body.get("name") or ""))
            elif do == "llama-get-model":
                llama.get_model(use, str(body.get("url") or ""))
            elif do == "llama-cancel":
                llama.download.cancel()
            elif do not in ("llama", "llama-start"):
                raise ValueError(f"unknown action {do!r}")
            return {"server": llama.server.status(), "log": list(llama.server.log)[-80:], "download": llama.download.status(), "engines": llama.engines(use),
                    "binary": llama.binary(use), "models": llama.model_files(use), "models_dir": str(llama.models_dir(use)), "presets": llama.PRESETS}

        def _post_performance(self, body: dict[str, Any]) -> dict[str, Any]:
            return state.performance.do(str(body.get("source") or ""), str(body.get("do") or ""), body)

        def _post_power(self, body: dict[str, Any]) -> dict[str, Any]:
            return state.power.look(body)

        def _post_hall(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import hall                              # a production hall: run time and tool wear (mechatronics/hall/)
            return hall.do(body)

        def _post_fpgadebug(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import fpgadebug                         # the design in the emulated FPGA: signals, clock edges, the program of its processor
            return fpgadebug.do(state, body)

        def _post_laser(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import laser                             # drawings that a laser cuts and engraves (mechatronics/laser/)
            return laser.do(body)

        def _post_watch(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import watch                             # mechanical watches (mechatronics/watch/)
            return watch.do(body)

        def _post_gears(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import gears                             # drives of gears and pulleys (mechatronics/gears/)
            return gears.do(body)

        def _post_slicer(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import slicer                            # plates for a 3-D printer, sliced by OrcaSlicer (mechatronics/slicing/)
            return slicer.do(body)

        def _workshop(self, path: str, query: dict[str, str], name: str) -> None:
            """What the Laser and the Slicer send and get that is not JSON: models, drawings, pictures, paths."""
            from . import gears, laser, slicer, watch
            length = int(self.headers.get("Content-Length") or 0)
            try:
                if length > (slicer.MOST_BYTES if path.startswith("/api/slicer/") else gears.MOST_BYTES if path.startswith("/api/gears/") else watch.MOST_BYTES if path.startswith("/api/watch/") else laser.MOST_BYTES):
                    self.close_connection = True                 # the rest of it is not read
                    return self._json({"error": "this file is too large"}, 413)
                data = self.rfile.read(length)
                if path == "/api/slicer/file":
                    return self._json(slicer.added(name, data))
                if path == "/api/slicer/look":
                    return self._send(200, slicer.looked_at(name, data), "application/octet-stream")
                if path == "/api/watch/listen":
                    return self._json(watch.listen(data, query))
                if path in ("/api/gears/write", "/api/watch/write"):
                    body, called = (watch if "watch" in path else gears).answer(json.loads(data))
                    return self._send(200, body, "application/octet-stream", {"Content-Disposition": f'attachment; filename="{called}"', "X-Content-Type-Options": "nosniff"})
                if path == "/api/laser/file":
                    return self._json(laser.files.read(name, data))
                body, kind = laser.answer(path.rsplit("/", 1)[-1], json.loads(data))
                return self._send(200, body, kind, {"X-Content-Type-Options": "nosniff"})
            except LookupError as error:
                self._json({"error": str(error.args[0] if error.args else error)}, 404)
            except (ValueError, KeyError, TypeError, OSError) as error:
                self._json({"error": f"{type(error).__name__}: {error}"}, 400)
            except Exception as error:                           # noqa: BLE001
                self._json({"error": f"{type(error).__name__}: {error}"}, 500)

        def _post_cryo(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import cryo                              # cryostats: temperatures, magnets, material lists (mechatronics/cryo/)
            return cryo.do(body)

        def _post_fan(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import fan                               # quieter blowers: shapes, runs and search (mechatronics/fans/)
            return fan.do(body)

        def _post_drone(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import drone                             # an FPV drone and its training ground (mechatronics/drones/)
            return drone.do(body)

        def _post_disc(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import discs                             # discs and their writer (mechatronics/discs/)
            return discs.do(body)

        def _post_floppy(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import floppies                          # floppies and their drive (mechatronics/floppy/)
            return floppies.do(body)

        def _post_hardware(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import hardware
            return hardware.look(state, body)

        def _post_station(self, body: dict[str, Any]) -> dict[str, Any]:
            from . import stations                          # boards and tools of other computers in the VPN (mechatronics/stations/)
            return stations.do(body)

        def _post_runs(self, body: dict[str, Any]) -> dict[str, Any]:
            history, do = state.history, body.get("do")
            if do == "compare":
                return history.compare(str(body["a"]), str(body["b"]), body["specs"] if isinstance(body.get("specs"), dict) else None)
            if do == "curves":
                return history.curves(str(body["a"]), str(body["b"]), str(body["signal"]))
            if do == "rows":
                return history.table(str(body["id"]))
            if do == "change":
                return history.change(str(body["id"]), **{k: body[k] for k in ("name", "note", "reference") if k in body})
            if do == "delete":
                return history.delete(str(body["id"]))
            if do in ("signals", "loadcase", "loadcase-save"):
                return self._load_case(str(body["id"]), do, body)
            if do in ("tube", "tube-start", "tube-stop", "tube-use"):
                return self._tube_study(do, body)
            raise ValueError(f"unknown action {do!r}")

        def _load_case(self, run: str, do: str, body: dict[str, Any]) -> dict[str, Any]:
            """What a run put on the machine, for a field study (loadcase.py): its signals, a look at the case, the files."""
            from .. import loadcase
            if do == "signals":
                record = state.history.get(run)
                return {"names": record["names"], "units": record["units"], "seconds": record["seconds"], "statistics": list(loadcase.STATISTICS)}
            case = loadcase.make(loadcase.kept_run(state.history, run), body.get("mapping") or {})
            if do == "loadcase-save":
                path = Path(str(body.get("path") or "")).expanduser()
                if not path.is_absolute() or path.suffix != ".json":
                    raise ValueError("the load file is a .json in a folder")
                there = [p.name for p in (path, path.with_suffix(".csv")) if p.exists()]
                if there and not body.get("replace"):
                    return {"exists": there}
                try:
                    return {"saved": [str(p) for p in (loadcase.write(case, path), path.with_suffix(".csv"))]}
                except OSError as error:
                    raise ValueError(f"the load file cannot be written: {error}") from error
            return {"hash": case["hash"], "windows": len(case["table"]["start_s"]), "span_s": case["span_s"],
                    "loads": [{k: row.get(k) for k in ("signal", "statistic", "unit", "total")} | ({"pulses": len(row["pulses"])} if "pulses" in row else {}) for row in case["loads"]]}

        def _tube_study(self, do: str, body: dict[str, Any]) -> dict[str, Any]:
            """The heat of a scan in the X-ray tube's anode, solved by SolidCraft, and its values for the Lab's tube (fieldlink.py)."""
            from .. import loadcase
            from . import fieldlink, mechanical
            tool = self._mechanical()
            with state.lock:
                if state.tube is None:
                    state.tube = fieldlink.TubeStudy(tool)
            if do == "tube-stop":
                return state.tube.cancel()
            if do == "tube-use":
                return fieldlink.use_values(body["graph"], body["values"])
            if do == "tube-start":
                case = loadcase.make(loadcase.kept_run(state.history, str(body["id"])),
                                     {"loads": [{"signal": str(body["signal"]), "statistic": "pulses", "quantity": "electron_power_w"}]})
                return self._mechanical_do(lambda: state.tube.start(case, str(body.get("design") or ""), float(body.get("kilovolt") or 120), bool(body.get("replace"))))
            return {**state.tube.status(), "ready": bool(mechanical.cli() and mechanical.solver())}

        def _post_metrics(self, body: dict[str, Any]) -> dict[str, Any]:
            """The metrics of a run, also ones that were written after it: {name: {figures} or {error}}."""
            specs, run = body.get("specs"), str(body.get("run") or "")
            if not isinstance(specs, dict):
                raise ValueError("'specs' must be a mapping of metrics")
            session = state.sessions.get(run)
            if session is None:
                return {"metrics": state.history.evaluate(run, specs)}
            from ..metrics import evaluate
            return {"metrics": evaluate(list(session.dict_rows), specs)}

        def _post_control(self, body: dict[str, Any]) -> dict[str, Any]:
            session = state.session(str(body["session"]))
            action = body.get("action")
            if action == "pause":
                session.pause()
            elif action == "resume":
                session.resume()
            elif action == "stop":
                session.stop()
            elif action == "speed":
                session.set_speed(float(body["value"]), body.get("realtime"))
            else:
                raise ValueError(f"unknown action {action!r}")
            return session.info()

        def _post_uart(self, body: dict[str, Any]) -> dict[str, Any]:
            session = state.session(str(body["session"]))
            text = str(body.get("text", ""))
            if len(text) > 4096:
                raise ValueError("text too long")
            return session.uart_write(str(body["signal"]), text)

        def _post_force(self, body: dict[str, Any]) -> dict[str, Any]:
            session = state.session(str(body["session"]))
            value = body.get("value")
            session.force(str(body["signal"]), None if value is None else float(value))
            return {"forced": session.forced}

        def _post_microphone(self, body: dict[str, Any]) -> dict[str, Any]:
            session = state.session(str(body["session"]))
            settings = body.get("settings")
            return session.sound.hear(str(body["signal"]), settings if isinstance(settings, dict) else None,
                                      body.get("pcm"), float(body.get("rate") or 16000))

        # streaming and files -----------------------------------------------------
        def _stream(self, session: RunSession, cursor: int) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            last_status = None
            event_cursor = 0
            try:
                while True:
                    rows, cursor_next = session.snapshot(cursor)
                    if session.status != last_status or (rows and cursor == 0):
                        last_status = session.status          # before the events: with the first one the page empties its lists
                        self._event("status", session.info())
                    events, event_cursor = session.events_since(event_cursor)
                    if events:
                        self._event("events", {"events": events})
                    for start in range(0, len(rows), 2000):
                        self._event("rows", {"from": cursor + start, "rows": rows[start:start + 2000]})
                    cursor = cursor_next
                    if session.finished and cursor >= len(session.rows):
                        events, event_cursor = session.events_since(event_cursor)
                        if events:
                            self._event("events", {"events": events})
                        self._event("status", session.info())
                        self._event("end", {"rows": cursor})
                        return
                    time.sleep(0.05)
            except (BrokenPipeError, ConnectionResetError):
                return

        def _event(self, name: str, payload: Any) -> None:
            data = json.dumps(payload, allow_nan=False, default=str)
            self.wfile.write(f"event: {name}\ndata: {data}\n\n".encode())
            self.wfile.flush()

        def _static(self, path: str) -> None:
            relative = "index.html" if path in {"", "/"} else path.lstrip("/")
            file = (STATIC / relative).resolve()
            if STATIC not in file.parents or not file.is_file():
                return self._json({"error": "not found"}, 404)
            if file == STATIC / "index.html":
                return self._send(200, _with_plugins(file.read_text(encoding="utf-8")).encode(), "text/html; charset=utf-8")
            self._file(file)

        def _file(self, file: Path) -> None:
            content_type = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            if file.suffix in (".js", ".mjs"):
                content_type = "text/javascript"
            self._send(200, file.read_bytes(), content_type + ("; charset=utf-8" if content_type.startswith("text") else ""))

    return Handler


_PUZZLE = ('<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
           '<path d="M4 8h5V6.5a2 2 0 1 1 4 0V8h5v4.5h1.500a2 2 0 1 1 0 4H18V21H4z"/></svg>')


def _with_plugins(page: str) -> str:
    """The Lab's page with the workspaces and scripts of the plugins that are on: a button in the activity bar and a frame,
    so everything that knows workspaces (the bar, the search, windows of their own) knows these too."""
    from html import escape
    from ... import plugins
    buttons, frames, scripts = [], [], []
    for one in plugins.working():
        if one.workspace:
            ws, title = f"plugin-{one.id}", escape(f"{one.workspace['name'].replace(':', ' ')}: {one.workspace['about']}")
            icon = ""
            if one.workspace["icon"]:
                text = (one.path / "web" / one.workspace["icon"]).read_text(encoding="utf-8", errors="replace")
                icon = text[text.find("<svg"):] if "<svg" in text else ""
            buttons.append(f'  <button data-ws="{ws}" title="{title}">{icon or _PUZZLE}</button>\n')
            frames.append(f'<div class="workspace ws-plugin" id="ws-{ws}" aria-label="{escape(one.workspace["name"])}">'
                          f'<iframe title="{escape(one.workspace["name"])}" data-src="/plugin/{one.id}/{escape(quote(one.workspace["page"]))}"></iframe></div>\n')
        if one.script:
            scripts.append(f'<script type="module" src="/plugin/{one.id}/{escape(quote(one.script))}"></script>\n')
    for mark, added in (('  <span class="act-spacer"></span>', buttons), ('<div class="workspace ws-studio" id="ws-settings"', frames), ("</body>", scripts)):
        page = page.replace(mark, "".join(added) + mark, 1)
    return page


def _analyzer_config(session: RunSession) -> dict[str, Any]:
    metadata = ((session.graph.get("extra") or {}).get("metadata") or {})
    return dict(metadata.get("analyzer") or {})


def _analyzer_rows(session: RunSession, start: int) -> dict[str, Any]:
    """Decoded bus and radio packets of a run, from packet `start` on (decoded once, cached on the session)."""
    from ..comms.analyzer import decode_event
    config = _analyzer_config(session)
    topics = set(config.get("topics") or [])
    cache = session.__dict__.setdefault("_analyzer", {"rows": [], "cursor": 0, "lock": threading.Lock()})
    with cache["lock"]:
        return _decode_new(session, cache, config, topics, start, decode_event)


def _decode_new(session: RunSession, cache: dict[str, Any], config: dict[str, Any], topics: set[str], start: int,
                decode_event: Any) -> dict[str, Any]:
    status = session.info().get("status")                # before reading: a finished run has no more events
    events, cursor = session.events_since(cache["cursor"])
    # Keep the list in time order: hold back events that are newer than what the run has finished.
    events = sorted(cache.pop("held", []) + list(events), key=lambda event: float(event.get("time_seconds", 0.0)))
    if status not in {"done", "stopped", "error"} and events:
        horizon = float(events[-1].get("time_seconds", 0.0)) - 0.002
        cache["held"] = [e for e in events if float(e.get("time_seconds", 0.0)) > horizon]
        events = [e for e in events if float(e.get("time_seconds", 0.0)) <= horizon]
    for event in events:
        if topics and event.get("topic") not in topics:
            continue
        row = decode_event(event, config, cache.setdefault("context", {}))
        if row is not None:
            row["no"] = len(cache["rows"]) + 1
            row["source_instance"] = event.get("source")
            cache["rows"].append(row)
    cache["cursor"] = cursor
    return {"packets": cache["rows"][start:], "total": len(cache["rows"]), "status": status,
            "pending": len(cache.get("held", [])), "injections": session.injection_list(),
            "media": (session._orchestrator.media.specs() if getattr(session, "_orchestrator", None) is not None else None),
            "capture": getattr(session, "path", None)}


def _bus_activity(session: RunSession) -> dict[str, Any]:
    """Traffic per event topic of a run, for the schematic's bus nodes: frames, frames per second over the
    last 0.1 s of simulated time, frames the medium lost, error frames and frames it corrupted."""
    cache = session.__dict__.setdefault("_buses", {"cursor": 0, "topics": {}, "lock": threading.Lock()})
    with cache["lock"]:
        events, cursor = session.events_since(cache["cursor"])
        cache["cursor"] = cursor
        for event in events:
            topic = str(event.get("topic") or "")
            payload = event.get("payload")
            if not topic or not isinstance(payload, dict):
                continue
            t = float(event.get("time_seconds", 0.0))
            item = cache["topics"].setdefault(topic, {"frames": 0, "lost": 0, "errors": 0, "impaired": 0, "recent": [], "last": 0.0})
            item["frames"] += 1
            item["last"] = max(item["last"], t)
            medium = payload.get("medium") or {}
            item["lost"] += bool(medium.get("lost"))
            item["errors"] += bool(payload.get("error"))
            item["impaired"] += bool(medium) and not medium.get("lost") and not payload.get("error")
            item["recent"].append(t)
        window = 0.1
        out = {}
        last = max((i["last"] for i in cache["topics"].values()), default=0.0)
        for topic, item in cache["topics"].items():
            item["recent"] = [t for t in item["recent"] if t > last - window]
            out[topic] = {k: item[k] for k in ("frames", "lost", "errors", "impaired", "last")}
            out[topic]["rate_hz"] = round(len(item["recent"]) / window, 1)
    return {"status": session.info().get("status"), "topics": out}


def _pcap(session: RunSession, proto: str) -> bytes:
    import io
    from ..comms.analyzer import write_pcap
    config = _analyzer_config(session)
    topics = set(config.get("topics") or [])
    events = [e for e in session.events_since(0)[0] if not topics or e.get("topic") in topics]
    buffer = io.BytesIO()
    write_pcap(events, buffer, proto)
    return buffer.getvalue()


COOKIE = "embeddyn_lab"
LOGIN_PAGE = b"""<!DOCTYPE html><meta charset="utf-8"><title>embeddyn Lab</title>
<body style="font:14px system-ui;background:#16181b;color:#d5d9de;display:grid;place-content:center;height:90vh">
<form onsubmit="location.href='/?token='+encodeURIComponent(this.t.value);return false">
<p><b style="color:#e3a12f">&#9672; embeddyn Lab</b> needs its access token.</p>
<input name="t" type="password" autofocus placeholder="token" style="width:320px;padding:4px">
<button>Open</button></form>"""


def _version() -> str:
    try:
        from importlib.metadata import version
        return version("embeddyn")
    except Exception:                                  # noqa: BLE001 - a source checkout that is not installed
        return "0+unknown"


class LabServer(ThreadingHTTPServer):
    daemon_threads = True
    # The page asks for more than a hundred files at once. The library lets only 5 connections wait; Windows refuses the
    # next one, and on a busy computer the page came up without its styles and scripts.
    request_queue_size = 256

    def server_bind(self) -> None:
        """Without the standard library's look-up of the computer's full name, which takes half a minute on some Macs."""
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def autostart_enabled() -> bool:
    """Whether the Lab starts its workspace tools by itself (EMBEDDYN_AUTOSTART_SERVICES, default on)."""
    return os.environ.get("EMBEDDYN_AUTOSTART_SERVICES", "1").strip().lower() not in {"0", "false", "no", "off"}


def serve(project: Path | None = None, host: str = "127.0.0.1", port: int = 8710,
          token: str | None = None, name: str | None = None) -> ThreadingHTTPServer:
    """Create the server (not yet serving). `serve_forever()` runs it. With `token` every request must carry it
    (see ``_authorized``): give one whenever the Lab listens beyond localhost."""
    from . import labsettings
    try:
        labsettings.apply()                          # the saved settings' folders and tools, before anything reads them
    except labsettings.SettingsError as error:
        print(f"embeddyn lab: settings not used: {error}")
    state = LabState(project)
    state.token = token or None
    server = LabServer((host, port), make_handler(state))
    server.lab_state = state                     # type: ignore[attr-defined]
    from ... import plugins
    plugins.hosted(state)                        # Plugin.run: the runs of this Lab
    from . import instances
    state.instance = instances.Instance(server.server_address[1], host, name, project).register()
    return server
