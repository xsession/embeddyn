"""OpenOCD Studio and the openFPGALoader Control Center inside the Lab: the Debug probe and FPGA loader workspaces.

Both submodules carry a browser GUI of their own (``externals/openocd/gui``, ``externals/openFPGALoader/gui``): a
React page and a small Node server that starts the tool, streams its output and reads its device lists. Their builds
bundle that server into one file, so nothing has to be installed to run it. The Lab starts each server as a child
process on a free localhost port and shows the page in a frame, like RouteCore and the HDL designer; the process stops
with the Lab.

Where each one comes from:

* OpenOCD Studio: ``$OPENOCD_GUI_HOME`` (a built ``gui`` folder), else ``externals/openocd/gui`` of this checkout.
  It needs ``dist/index.html`` and ``dist-electron/server.mjs`` (``npm ci && npm run build``). The Tcl scripts it
  lists come from ``$OPENOCD_SCRIPTS``, else the submodule's ``tcl`` folder; ``openocd`` itself from
  ``$OPENOCD_BIN``, else the path, else the prebuilt binary the submodule carries in ``artifacts`` (the server is
  told about it through ``OPENOCD_BIN``).
* openFPGALoader Control Center: ``$OPENFPGALOADER_GUI_HOME``, else ``externals/openFPGALoader/gui``. It needs
  ``dist/public/index.html`` and ``dist/electron-backend/server.mjs``. The tool: ``$OPENFPGALOADER_EXECUTABLE``,
  else the GUI's ``runtime`` folder (``npm run sync:runtime`` copies or builds one there), a build in the
  submodule, the OSS CAD Suite (``$OSS_CAD_SUITE_ROOT``) or the path. Uploaded images and its
  settings go to ``~/.local/share/embeddyn/openfpgaloader``.

A link may carry a choice into a page: :meth:`Tool.link` adds ``target=``, ``interface=``, ``board=`` (OpenOCD) or
``part=``, ``board=``, ``cable=`` (openFPGALoader), which the component catalogue uses for "Open in …".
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

ROOT = Path(__file__).resolve().parents[3]
BUILD = "npm ci && npm run build"
NODE_MINIMUM = 20
EXE_SUFFIX = ".exe" if sys.platform == "win32" else ""


def _exe(candidates: list[Path]) -> Path | None:
    """The first existing executable: each candidate is tried as written and with the platform suffix."""
    for candidate in candidates:
        for variant in (candidate, Path(str(candidate) + EXE_SUFFIX)):
            if variant.is_file():
                return variant
    return None


def node() -> str | None:
    return os.environ.get("EMBEDDYN_NODE") or shutil.which("node")


def node_version() -> str:
    executable = node()
    if not executable:
        return ""
    try:
        return subprocess.run([executable, "--version"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=15,
                              check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def data_dir(name: str) -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "embeddyn" / name


class Tool:
    """One GUI server process, started on demand."""

    key = ""                    # name in the Lab's API: /api/<key>
    title = ""
    home_variable = ""
    submodule = Path()
    server = Path()             # the bundled Node server, relative to the GUI folder
    page = Path()               # the built page
    presets: tuple[str, ...] = ()

    def __init__(self, host: str = "127.0.0.1") -> None:
        self.host = host
        self.process: subprocess.Popen | None = None
        self.port: int | None = None
        self.log: list[str] = []
        self.lock = threading.Lock()
        self.embedders: list[str] = []          # the Lab's own origins: only they may show the page in a frame
        self._missing: list[str] | None = None
        self._node = ""
        self._tool: dict[str, str] | None = None
        self._tried_tool = False                # whether the Lab has tried to build the program the GUI drives

    def tool_setup(self) -> list[provision.Step]:
        """How the Lab gets the program the GUI drives when it is nowhere on this computer; nothing by default."""
        return []

    # --- where things are ----------------------------------------------------------
    def source(self) -> Path | None:
        """The GUI's source in this checkout (the submodule), which the Lab builds in a folder of its own."""
        path = ROOT / self.submodule / "gui"
        return path.resolve() if (path / "package.json").is_file() else None

    def _built(self, path: Path) -> bool:
        return (path / self.server).is_file() and (path / self.page).is_file()

    def home(self) -> Path | None:
        """The GUI that is run: the one the environment names; else the Lab's own build of the submodule
        (provision.built), else the submodule itself when it was built in place; else the source, built or not."""
        configured = os.environ.get(self.home_variable)
        if configured:
            path = Path(configured).expanduser()
            if (path / "package.json").is_file():
                return path.resolve()
        own, source = provision.built(self.key), self.source()
        if source is not None and (own / "package.json").is_file() and self._built(own):
            return own.resolve()
        return source

    def missing(self, path: Path | None) -> list[str]:
        problems = []
        version = node_version()
        digits = "".join(ch for ch in version.split(".")[0] if ch.isdigit())
        if not version:
            problems.append("node")
        elif digits and int(digits) < NODE_MINIMUM:
            problems.append(f"node {NODE_MINIMUM} or newer (found {version})")
        if path is not None:
            if not (path / self.server).is_file():
                problems.append("server build")
            if not (path / self.page).is_file():
                problems.append("page build")
        return problems

    def setup(self, path: Path, problems: list[str]) -> list[provision.Step]:
        """What the Lab does itself so that it can start: install the GUI's packages and build it."""
        source = self.source()
        if source is None or any(problem.startswith("node") for problem in problems):
            return []                                       # nothing to build from, or no Node to build with
        return provision.build_copy(self.key, source, "npm", node())[1]

    def executable(self) -> dict[str, str]:
        """The tool the GUI drives: {"path": …, "version": …}; empty strings when it is not found."""
        raise NotImplementedError

    def environment(self, path: Path) -> dict[str, str]:
        raise NotImplementedError

    def query(self) -> dict[str, str]:
        return {}

    # --- state -----------------------------------------------------------------------
    @property
    def url(self) -> str | None:
        if not self.port:
            return None
        query = urllib.parse.urlencode(self.query())
        return f"http://{self.host}:{self.port}/" + (f"?{query}" if query else "")

    def link(self, **choice: str) -> str | None:
        """The page's address with a choice made for the user (only the names in ``presets`` are passed on)."""
        if not self.port:
            return None
        query = {**self.query(), **{name: value for name, value in choice.items() if name in self.presets and value}}
        return f"http://{self.host}:{self.port}/?{urllib.parse.urlencode(query)}"

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def status(self, refresh: bool = False) -> dict[str, Any]:
        path = self.home()
        if refresh:
            provision.forget_failure(self.key)              # "Check again": what failed may be tried anew
        if refresh or self._missing is None:
            self._missing = self.missing(path)
            self._node = node_version()
            self._tool = self.executable()
        version = ""
        if path:
            try:
                version = json.loads((path / "package.json").read_text(encoding="utf-8")).get("version", "")
            except (OSError, ValueError):
                pass
        return {"key": self.key, "title": self.title, "available": path is not None, "path": str(path) if path else None,
                "version": version, "node": self._node, "missing": self._missing, "running": self.running(),
                "url": self.url if self.running() else None, "tool": self._tool or {"path": "", "version": ""},
                "presets": list(self.presets), "log": self.log[-60:], "build": BUILD,
                "setup": provision.state(self.key), "auto_setup": provision.enabled(), "auto_start": provision.autostart(),
                "home_variable": self.home_variable, "submodule": str(self.submodule)}

    def start(self, timeout: float = 30.0) -> dict[str, Any]:
        with self.lock:
            if self.running():
                return self.status()
            path = self.home()
            if path is None and provision.enabled() and not os.environ.get(self.home_variable):
                provision.run(self.key, self.title, provision.fetch_submodule(self.submodule), self.log)
                path = self.home()
            if path is None:
                raise FileNotFoundError(f"{self.title} not found: run `git submodule update --init {self.submodule}` "
                                        f"or set {self.home_variable}")
            problems = self.missing(path)
            ours = not os.environ.get(self.home_variable)   # a GUI the environment names is the user's to build
            source = self.source()
            outdated = ours and path == provision.built(self.key).resolve() and provision.stale(self.key, source)
            unbuilt = any("build" in p for p in problems)
            if ours and provision.enabled() and (unbuilt or outdated) and not provision.failed_before(self.key, source):
                # not built yet, or built from an older source: the Lab builds it, the user does not have to
                self._missing, self._node, self._tool = problems or ["a build of the present source"], node_version(), self.executable()
                try:
                    provision.run(self.key, self.title, self.setup(path, problems), self.log)
                except provision.SetupFailed as error:
                    provision.note_failure(self.key, source)    # the same source would fail the same way: not again at once
                    if unbuilt:
                        raise
                    # A build was there and worked; only bringing it up to date failed (no network, a source that
                    # does not compile just now). The tool is started as it was, and the log says so.
                    self.log.append(f"[setup] {self.title}: could not be brought up to date ({error}); started as it was built before")
                path = self.home() or path
                problems = self.missing(path)
            if provision.enabled() and not self._tried_tool and not self.executable()["path"]:
                # the program the GUI drives is not on this computer: the Lab builds it where it can (once a session)
                self._tried_tool = True
                steps = self.tool_setup()
                if steps:
                    self._missing, self._node = problems, node_version()
                    provision.run(self.key, self.title, steps, self.log)
            self._missing, self._node, self._tool = problems, node_version(), self.executable()
            if problems:
                raise RuntimeError(f"{self.title} needs {', '.join(problems)}: in {path} run `{BUILD}`")
            self.port = _free_port(self.host)
            self.log = [line for line in self.log if line.startswith("[setup]")]      # what was set up stays readable
            self.process = subprocess.Popen([node() or "node", str(path / self.server)], cwd=path,
                                            env={**os.environ, **self.environment(path)}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, text=True, start_new_session=True)
            threading.Thread(target=self._pump, args=(self.process,), daemon=True).start()
            deadline = time.time() + timeout
            while time.time() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError(f"{self.title} exited: " + " | ".join(self.log[-6:]))
                try:
                    with urllib.request.urlopen(f"http://{self.host}:{self.port}/api/health", timeout=2) as response:
                        if response.status == 200:
                            return self.status()
                except (urllib.error.URLError, OSError):
                    time.sleep(0.3)
            self.stop()
            raise TimeoutError(f"{self.title} did not answer within {timeout:.0f} s")

    def _pump(self, process: subprocess.Popen) -> None:
        for line in process.stdout or []:
            self.log.append(line.rstrip())
            del self.log[:-400]

    def stop(self) -> bool:
        provision.cancel(self.key)                 # a set-up that runs is called off: Stop means stop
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


def _version(command: list[str]) -> str:
    try:
        done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return ""
    lines = (done.stdout + done.stderr).strip().splitlines()
    return lines[0].strip() if lines else ""


class OpenOcdStudio(Tool):
    key = "probe"
    title = "OpenOCD Studio"
    home_variable = "OPENOCD_GUI_HOME"
    submodule = Path("externals") / "openocd"
    server = Path("dist-electron") / "server.mjs"
    page = Path("dist") / "index.html"
    presets = ("target", "interface", "board", "page")

    def scripts(self) -> Path:
        configured = os.environ.get("OPENOCD_SCRIPTS")
        return Path(configured).expanduser() if configured else ROOT / self.submodule / "tcl"

    def _artifact_openocd(self) -> Path | None:
        """The prebuilt openocd this checkout ships: artifacts/<platform>/<pkg>/bin/openocd[.exe]."""
        artifacts = ROOT / self.submodule / "artifacts"
        family = {"win32": "windows", "darwin": "darwin"}.get(sys.platform, "linux")
        bins = sorted(artifacts.glob(f"{family}/*/bin")) or sorted(artifacts.glob("*/*/bin"))
        return _exe([directory / "openocd" for directory in bins])

    def executable(self) -> dict[str, str]:
        path = os.environ.get("OPENOCD_BIN") or shutil.which("openocd") or ""
        if not path:
            artifact = self._artifact_openocd()
            path = str(artifact) if artifact else ""
        return {"path": path, "version": _version([path, "--version"]) if path else ""}

    def environment(self, path: Path) -> dict[str, str]:
        scripts = self.scripts()
        env = {"OPENOCD_GUI_PORT": str(self.port), "OPENOCD_GUI_PUBLIC": str(path / "dist"),
               "OPENOCD_GUI_REPO_ROOT": str(scripts.parent), "OPENOCD_GUI_TCL_ROOT": str(scripts),
               "OPENOCD_GUI_EMBED_ORIGINS": " ".join(self.embedders),
               # the GUI finds embeddyn's Renode profiles and builds here, also when it runs from a built copy
               "EMBEDDYN_ROOT": str(ROOT)}
        # pin_configurator as the Pins workspace runs it: its checkout and a Python with its modules (the data sheet
        # parser needs pdfplumber, which a bare system python3 lacks)
        from . import pins
        home = pins.home()
        if home and not os.environ.get("PIN_CONFIGURATOR_HOME"):
            env["PIN_CONFIGURATOR_HOME"] = str(home)
        if not os.environ.get("PIN_CONFIGURATOR_PYTHON"):
            env["PIN_CONFIGURATOR_PYTHON"] = pins.python()
        found = (self._tool or self.executable())["path"]
        if found and found != "openocd":
            env["OPENOCD_BIN"] = found
        return env

    def query(self) -> dict[str, str]:
        return {"ws": f"ws://{self.host}:{self.port}", "embed": "1"}


class FpgaLoaderCenter(Tool):
    key = "loader"
    title = "openFPGALoader Control Center"
    home_variable = "OPENFPGALOADER_GUI_HOME"
    submodule = Path("externals") / "openFPGALoader"
    server = Path("dist") / "electron-backend" / "server.mjs"
    page = Path("dist") / "public" / "index.html"
    presets = ("file", "part", "board", "cable", "mode", "tab")

    def _candidates(self) -> list[str]:
        repo = ROOT / self.submodule
        gui = repo / "gui"
        suite = os.environ.get("OSS_CAD_SUITE_ROOT")
        fixed = [os.environ.get("OPENFPGALOADER_EXECUTABLE"), str(gui / "runtime" / "openFPGALoader"),
                 str(repo / "build" / "openFPGALoader"), str(repo / "build" / "src" / "openFPGALoader"),
                 str(Path(suite) / "bin" / "openFPGALoader") if suite else None, shutil.which("openFPGALoader")]
        candidates = [value for value in fixed if value]
        own = str(provision.built("openFPGALoader-bin") / "openFPGALoader")    # the Lab's own build: the last resort
        # Nested cmake build trees (out/build/<preset>/…), like the server's own search.
        for tree in (repo / "build", repo / "out" / "build"):
            if tree.is_dir():
                candidates.extend(str(child / "openFPGALoader") for child in sorted(tree.iterdir()) if child.is_dir())
        return [*candidates, own]

    def tool_setup(self) -> list[provision.Step]:
        """openFPGALoader itself, built from the submodule with CMake into the Lab's build folder. It needs a C++
        compiler and the libftdi and libusb development files; where they are missing the step fails and says so,
        and the GUI still starts (without access to hardware)."""
        cmake, repo = shutil.which("cmake"), ROOT / self.submodule
        if not cmake or not (repo / "CMakeLists.txt").is_file():
            return []
        out = provision.built("openFPGALoader-bin")
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError:
            return []                                       # nowhere to build it: the GUI starts without the program
        jobs = str(max(1, (os.cpu_count() or 2) - 1))
        return [provision.Step("configure openFPGALoader", (cmake, "-S", str(repo), "-B", str(out), "-DCMAKE_BUILD_TYPE=Release"), repo, optional=True),
                provision.Step("build openFPGALoader", (cmake, "--build", str(out), "--parallel", jobs), repo, optional=True)]

    def executable(self) -> dict[str, str]:
        for candidate in self._candidates():
            found = _exe([Path(candidate)])
            if found:
                version = _version([str(found), "--version"])
                if version:
                    return {"path": str(found), "version": version}
        return {"path": "", "version": ""}

    def environment(self, path: Path) -> dict[str, str]:
        data = data_dir("openfpgaloader")
        data.mkdir(parents=True, exist_ok=True)
        found = (self._tool or self.executable())["path"]
        env = {"PORT": str(self.port), "OFL_GUI_ROOT": str(path), "OFL_DATA_DIR": str(data),
               "OFL_REPO_ROOT": str(ROOT / self.submodule), "OFL_EMBED_ORIGINS": " ".join(self.embedders)}
        if found:
            env["OPENFPGALOADER_EXECUTABLE"] = found
        return env

    def query(self) -> dict[str, str]:
        return {"embed": "1"}


TOOLS = {tool.key: tool for tool in (OpenOcdStudio, FpgaLoaderCenter)}
