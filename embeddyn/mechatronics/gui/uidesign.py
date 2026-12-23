"""Universal UI Designer (externals/astro_ui_designer) inside the Lab: the UI workspace.

The designer is a separate Node application: a visual editor for user interfaces that reads and writes real
sources (Astro, React, Vue, Svelte, HTML, Qt Quick, Python GUIs, LVGL C for embedded displays), with prototypes
and a simulation of the designed screens. The Lab starts its server as a child process on a free localhost port
and shows it in a frame, like the harness editor; the process stops with the Lab.

The designer guards its page and its file API with a token made for each launch. The Lab makes that token, hands
it to the designer in its environment and opens the frame with it; the designer lets only the Lab's own origins
frame it (``ASTRO_UI_DESIGNER_EMBED_ORIGINS``). A folder can be opened as the designer's workspace from the Lab:
the folder of the Lab project's operator panel or display firmware, for one.

Where it comes from: ``$ASTRO_UI_DESIGNER_HOME``, else the ``externals/astro_ui_designer`` submodule of this
checkout. Node 22 or newer: ``$ASTRO_UI_DESIGNER_NODE``, else ``node`` on the path. The default workspace folder:
``$EMBEDDYN_UI_HOME``, else ``~/.local/share/embeddyn/ui``.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .pins import _free_port

MAIN = Path("launch-designer.mjs")
PAGE = Path("standalone") / "index.html"
NODE_MINIMUM = (22, 0)
EMBED_MARK = "ASTRO_UI_DESIGNER_EMBED_ORIGINS"      # a designer that knows this can be framed by the Lab


def home() -> Path | None:
    configured = os.environ.get("ASTRO_UI_DESIGNER_HOME")
    candidates = [Path(configured).expanduser()] if configured else []
    candidates.append(Path(__file__).resolve().parents[3] / "externals" / "astro_ui_designer")
    for path in candidates:
        if (path / MAIN).is_file() and (path / PAGE).is_file():
            return path.resolve()
    return None


def node() -> str | None:
    return os.environ.get("ASTRO_UI_DESIGNER_NODE") or shutil.which("node")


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
    configured = os.environ.get("EMBEDDYN_UI_HOME")
    if configured:
        return Path(configured).expanduser()
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "embeddyn" / "ui"


def _setup_status() -> dict[str, Any]:
    from . import provision
    return {"setup": provision.state("uidesign"), "auto_setup": provision.enabled(), "auto_start": provision.autostart()}


def missing() -> list[str]:
    version = node_version()
    numbers = tuple(int(n) for n in re.findall(r"\d+", version)[:2])
    if not version:
        return ["node"]
    if numbers < NODE_MINIMUM:
        return [f"node {NODE_MINIMUM[0]} or newer (found {version})"]
    return []


def frameable(path: Path | None = None) -> bool:
    """Whether this designer lets a named local origin frame it (older ones refuse every frame)."""
    path = path or home()
    try:
        return path is not None and EMBED_MARK in (path / MAIN).read_text(encoding="utf-8")
    except OSError:
        return False


class UiDesigner:
    """One designer process, started on demand."""

    def __init__(self, host: str = "127.0.0.1") -> None:
        self.host = host
        self.process: subprocess.Popen | None = None
        self.port: int | None = None
        self.token = ""
        self.workspace = ""
        self.log: list[str] = []
        self.lock = threading.Lock()
        self.embedders: list[str] = []          # the Lab's own origins
        self._missing: list[str] | None = None
        self._node = ""

    @property
    def base(self) -> str | None:
        return f"http://{self.host}:{self.port}" if self.port else None

    @property
    def url(self) -> str | None:
        """The address that opens the page: it carries this launch's token, which the designer trades for a cookie."""
        return f"{self.base}/?token={self.token}" if self.port else None

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def status(self, refresh: bool = False) -> dict[str, Any]:
        path = home()
        if refresh or self._missing is None:
            self._missing = missing()
            self._node = node_version()
        version = ""
        if path:
            try:
                version = (path / "VERSION").read_text(encoding="utf-8").strip()
            except OSError:
                pass
        running = self.running()
        return {"available": path is not None, "path": str(path) if path else None, "version": version,
                "node": self._node, "missing": self._missing, "frameable": frameable(path), "running": running,
                "url": self.url if running else None, "address": self.base if running else None,
                "workspace": self.workspace if running else "", "data": str(data_dir()), "log": self.log[-40:], **_setup_status()}

    def start(self, workspace: str | Path | None = None, timeout: float = 30.0) -> dict[str, Any]:
        with self.lock:
            if self.running():
                if workspace:
                    self.open(workspace)
                return self.status()
            path = home()
            if path is None and not os.environ.get("ASTRO_UI_DESIGNER_HOME"):
                from . import provision
                if provision.enabled():
                    provision.run("uidesign", "UI designer", provision.fetch_submodule("externals/astro_ui_designer"), self.log)
                    path = home()
            if path is None:
                raise FileNotFoundError("the UI designer was not found: run `git submodule update --init "
                                        "externals/astro_ui_designer` or set ASTRO_UI_DESIGNER_HOME")
            problems = missing()
            self._missing = problems
            self._node = node_version()
            if problems:
                raise RuntimeError(f"the UI designer needs {', '.join(problems)}")
            self.port = _free_port(self.host)
            self.token = secrets.token_hex(24)
            self.workspace = ""
            env = {**os.environ, "ASTRO_UI_DESIGNER_PORT": str(self.port), "ASTRO_UI_DESIGNER_HOST": self.host,
                   "ASTRO_UI_DESIGNER_TOKEN": self.token, EMBED_MARK: " ".join(self.embedders)}
            for name in ("ASTRO_UI_DESIGNER_TRUST_LOCAL_CLIENTS", "ASTRO_UI_DESIGNER_ALLOW_REMOTE", "ASTRO_UI_DESIGNER_E2E"):
                env.pop(name, None)
            self.log = [line for line in self.log if line.startswith("[setup]")]      # what was set up stays readable
            self.process = subprocess.Popen([node() or "node", str(MAIN), "--no-browser"], cwd=path, env=env,
                                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                            start_new_session=True)
            threading.Thread(target=self._pump, args=(self.process,), daemon=True).start()
            deadline = time.time() + timeout
            while time.time() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError("the UI designer exited: " + " | ".join(self.log[-6:]))
                try:
                    self._call("workspace/info")
                    break
                except (urllib.error.URLError, OSError, RuntimeError):
                    time.sleep(0.3)
            else:
                self.stop()
                raise TimeoutError(f"the UI designer did not answer within {timeout:.0f} s")
        self.open(workspace or data_dir())
        return self.status()

    def _call(self, path: str, body: dict[str, Any] | None = None, timeout: float = 30.0) -> Any:
        if not self.running():
            raise RuntimeError("the UI designer is not running: press Start in the UI workspace")
        request = urllib.request.Request(f"{self.base}/api/{path}", method="POST",
                                         data=json.dumps(body or {}).encode(),
                                         headers={"content-type": "application/json", "x-aud-token": self.token})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8") or "null")
        except urllib.error.HTTPError as error:
            try:
                message = json.loads(error.read().decode("utf-8")).get("error") or str(error)
            except ValueError:
                message = str(error)
            raise RuntimeError(f"UI designer: {message}") from error

    def open(self, folder: str | Path) -> dict[str, Any]:
        """Make a folder the designer's workspace (created when it is the default one)."""
        folder = Path(folder).expanduser()
        if folder == data_dir():
            folder.mkdir(parents=True, exist_ok=True)
        if not folder.is_dir():
            raise FileNotFoundError(f"no folder {folder}")
        scan = self._call("workspace/open", {"rootPath": str(folder.resolve())})
        self.workspace = str(folder.resolve())
        return {**self.status(), "files": len((scan or {}).get("files") or []) if isinstance(scan, dict) else 0}

    def _pump(self, process: subprocess.Popen) -> None:
        for line in process.stdout or []:
            if self.token and self.token in line:
                line = line.replace(self.token, "…")      # the launch link stays out of the Lab's log panel
            self.log.append(line.rstrip())
            del self.log[:-400]

    def stop(self) -> bool:
        from . import provision
        provision.cancel("uidesign")
        process = self.process
        self.process = None
        self.workspace = ""
        if process is None or process.poll() is not None:
            return False
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
        return True
