"""OpenHDL Designer (externals/openhdl-designer) inside the Lab: the HDL workspace.

OpenHDL Designer is a separate Node application: an IP-XACT style component and design editor (bus interfaces, memory
maps, registers), HDL and register bank generation, a pin planner, simulation with a wave window and an FPGA build
flow (Yosys, nextpnr), and debug sessions on an emulator or on the physical FPGA. Its built server serves both its API and its page, so the Lab starts it as a child process on
a free localhost port and shows it in a frame, like the pin configurator. The process stops with the Lab.

Where it comes from: ``$OPENHDL_DESIGNER_HOME``, else a built copy at ``~/.local/share/embeddyn/openhdl-designer``
(a folder or a link to one: a build outside the checkout, where its thousands of files do no harm), else the
``externals/openhdl-designer`` submodule of this checkout. It has to be built once (``corepack pnpm install &&
corepack pnpm build`` in that folder). Node: ``$OPENHDL_NODE``,
else ``node`` on the path. Projects: ``$OPENHDL_DATA``, else ``~/.local/share/embeddyn/openhdl``. Tools:
``$OSS_CAD_SUITE_ROOT`` when set, else what is on the path.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import provision
from .pins import _free_port

SERVER = Path("apps") / "server" / "dist" / "index.js"
PAGE = Path("apps") / "web" / "dist" / "index.html"
BUILD = "corepack pnpm install && corepack pnpm build"


def home() -> Path | None:
    """The OpenHDL Designer source tree: the first built one of $OPENHDL_DESIGNER_HOME, a built copy in the data
    folder (``~/.local/share/embeddyn/openhdl-designer``, a folder or a link to one) and the submodule; else the first
    one found, built or not, so the Lab can say what it lacks."""
    configured = os.environ.get("OPENHDL_DESIGNER_HOME")
    candidates = [Path(configured).expanduser()] if configured else []
    candidates.append(Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "embeddyn" / "openhdl-designer")
    candidates.append(provision.built("hdl"))             # the Lab's own build of the submodule (provision.py)
    candidates.append(Path(__file__).resolve().parents[3] / "externals" / "openhdl-designer")
    found = [path.resolve() for path in candidates
             if (path / "apps" / "server" / "package.json").is_file() and (path / "pnpm-workspace.yaml").is_file()]
    if configured and found and found[0] == Path(configured).expanduser().resolve():
        return found[0]                                  # asked for by name: that one, built or not
    return next((path for path in found if (path / SERVER).is_file() and (path / PAGE).is_file()), found[0] if found else None)


def node() -> str | None:
    configured = os.environ.get("OPENHDL_NODE")
    return configured or shutil.which("node")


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
    configured = os.environ.get("OPENHDL_DATA")
    if configured:
        return Path(configured).expanduser()
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "embeddyn" / "openhdl"


def missing(path: Path | None = None) -> list[str]:
    """What stands between the checkout and a start: Node, the built server, the built page."""
    path = path or home()
    problems = []
    version = node_version()
    if not version:
        problems.append("node")
    elif int(version.lstrip("v").split(".")[0] or 0) < 20:
        problems.append(f"node 20 or newer (found {version})")
    if path is not None:
        if not (path / SERVER).is_file():
            problems.append("server build")
        if not (path / PAGE).is_file():
            problems.append("page build")
    return problems


class HdlDesigner:
    """One OpenHDL Designer process, started on demand."""

    def __init__(self, host: str = "127.0.0.1") -> None:
        self.host = host
        self.process: subprocess.Popen | None = None
        self.port: int | None = None
        self.log: list[str] = []
        self.lock = threading.Lock()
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
        return {"available": path is not None, "path": str(path) if path else None, "version": version,
                "node": self._node, "missing": self._missing, "running": self.running(),
                "url": self.url if self.running() else None, "data": str(data_dir()),
                "suite": os.environ.get("OSS_CAD_SUITE_ROOT") or "", "log": self.log[-40:], "build": BUILD,
                "setup": provision.state("hdl"), "auto_setup": provision.enabled(), "auto_start": provision.autostart()}

    def start(self, timeout: float = 45.0) -> dict[str, Any]:
        with self.lock:
            if self.running():
                return self.status()
            path = home()
            if path is None and provision.enabled() and not os.environ.get("OPENHDL_DESIGNER_HOME"):
                provision.run("hdl", "OpenHDL Designer", provision.fetch_submodule("externals/openhdl-designer"), self.log)
                path = home()
            if path is None:
                raise FileNotFoundError(provision.not_there("OpenHDL Designer", "externals/openhdl-designer", "OPENHDL_DESIGNER_HOME"))
            problems = missing(path)
            source = Path(__file__).resolve().parents[3] / "externals" / "openhdl-designer"
            ours = not os.environ.get("OPENHDL_DESIGNER_HOME") and (source / "pnpm-workspace.yaml").is_file()
            outdated = ours and path == provision.built("hdl").resolve() and provision.stale("hdl", source)
            unbuilt = any("build" in p for p in problems)
            if (ours and provision.enabled() and not any(p.startswith("node") for p in problems) and (unbuilt or outdated)
                    and not provision.failed_before("hdl", source)):
                # not built yet, or built from an older source: the Lab builds it in a folder of its own
                self._missing = problems or ["a build of the present source"]
                try:
                    provision.run("hdl", "OpenHDL Designer", provision.build_copy("hdl", source, "pnpm", node())[1], self.log)
                except provision.SetupFailed as error:
                    provision.note_failure("hdl", source)
                    if unbuilt:
                        raise
                    self.log.append(f"[setup] OpenHDL Designer: could not be brought up to date ({error}); started as it was built before")
                path = home() or path
                problems = missing(path)
            self._missing = problems
            self._node = node_version()
            if problems:
                raise RuntimeError(f"OpenHDL Designer needs {', '.join(problems)}: in {path} run `{BUILD}`")
            self.port = _free_port(self.host)
            data = data_dir()
            data.mkdir(parents=True, exist_ok=True)
            pilot = Path(__file__).resolve().parents[3] / "externals" / "renode" / "tools" / "fpga_emulator" / "FPGA-Emulation-Pilot"
            emulator = {"FPGA_EMULATOR_HOME": str(pilot)} if (pilot / "lattice").is_dir() else {}   # ECP5 image reader
            emulator.setdefault("OPENHDL_PYTHON", sys.executable)      # the image readers need Python 3.12
            from .pins import home as pin_configurator
            if (folder := pin_configurator()) is not None:             # the designer's Pins page is its FPGA pins page
                emulator.setdefault("OPENHDL_PIN_CONFIGURATOR", str(folder))
            from ..fpga import tool_environment                        # the suite's own libraries before those of any other compiler
            env = {**emulator, **tool_environment(), "OPENHDL_HOST": self.host, "OPENHDL_PORT": str(self.port), "OPENHDL_DATA": str(data),
                   "OPENHDL_WEB": str(path / PAGE.parent), "OPENHDL_LOG": "0"}
            self.log = [line for line in self.log if line.startswith("[setup]")]      # what was set up stays readable
            self.process = subprocess.Popen(
                [node() or "node", str(SERVER)], cwd=path, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, start_new_session=True)
            threading.Thread(target=self._pump, args=(self.process,), daemon=True).start()
            deadline = time.time() + timeout
            while time.time() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError("OpenHDL Designer exited: " + " | ".join(self.log[-6:]))
                try:
                    with urllib.request.urlopen(f"{self.url}api/health", timeout=2) as response:
                        if response.status == 200:
                            return self.status()
                except (urllib.error.URLError, OSError):
                    time.sleep(0.3)
            self.stop()
            raise TimeoutError(f"OpenHDL Designer did not answer within {timeout:.0f} s")

    def _call(self, path: str, body: dict[str, Any] | None = None, timeout: float = 60.0) -> Any:
        if not self.running():
            raise RuntimeError("OpenHDL Designer is not running: press Start in the HDL workspace")
        request = urllib.request.Request(f"{self.url}api/{path}", method="POST" if body is not None else "GET",
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"content-type": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def projects(self) -> list[dict[str, Any]]:
        """The projects saved in the designer."""
        return list(self._call("projects").get("projects") or [])

    def emulation(self, project_path: str) -> dict[str, Any]:
        """Write a saved project's generated HDL and its model description next to it, for a board in the Lab."""
        from .. import fpga
        if not project_path or ".." in Path(project_path).parts or Path(project_path).is_absolute():
            raise ValueError(f"not a project of the designer: {project_path!r}")
        project = self._call("project/" + urllib.parse.quote(project_path))
        files = self._call("hdl/generate-project", {"project": project}).get("files") or {}
        folder = data_dir() / Path(project_path).parent / "emulation"
        design = fpga.load(fpga.from_designer(project, files, folder))
        return {"design": str(design.path), "name": design.name, "part": design.part, "top": design.top,
                "model": design.model, "clock_hz": design.clock_hz, "spi": design.spi,
                "inputs": [pin.name for pin in design.inputs], "outputs": [pin.name for pin in design.outputs]}

    def _pump(self, process: subprocess.Popen) -> None:
        for line in process.stdout or []:
            self.log.append(line.rstrip())
            del self.log[:-400]

    def stop(self) -> bool:
        provision.cancel("hdl")                    # a set-up that runs is called off: Stop means stop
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
