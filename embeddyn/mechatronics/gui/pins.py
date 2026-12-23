"""The pin configurator (externals/pin_configurator) inside the Lab: the Pins workspace.

The pin configurator is a separate Flask application (pin assignment, devicetree and prj.conf generation, clock
trees, peripherals, CANopen, FPGA bring-up...). Its front end calls absolute ``/api/...`` paths, so the Lab does not
proxy it: it starts it as a child process on a free localhost port and shows it in a frame. The process stops with
the Lab.

Where it comes from: ``$PIN_CONFIGURATOR_HOME``, else the ``externals/pin_configurator`` submodule of this checkout.
The Python that runs it: ``$PIN_CONFIGURATOR_PYTHON``, else the Lab's own (it needs the ``pins`` extra: Flask,
pdfplumber, requests, PyYAML).
"""
from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

REQUIRED_MODULES = ("flask", "werkzeug", "pdfplumber", "requests", "yaml")
PACKAGES = {"flask": "flask>=3.0", "werkzeug": "werkzeug>=3.0", "pdfplumber": "pdfplumber>=0.10", "requests": "requests>=2.31",
            "yaml": "pyyaml>=6"}                              # what pip is asked for, by the module that is missing


def _setup_state(key: str) -> Any:
    from . import provision                               # late: provision knows nothing of the tools, the tools know it
    return provision.state(key)


def _setup_enabled() -> bool:
    from . import provision
    return provision.enabled()


def _autostart() -> bool:
    from . import provision
    return provision.autostart()


def home() -> Path | None:
    configured = os.environ.get("PIN_CONFIGURATOR_HOME")
    candidates = [Path(configured).expanduser()] if configured else []
    candidates.append(Path(__file__).resolve().parents[3] / "externals" / "pin_configurator")
    for path in candidates:
        if (path / "server.py").is_file() and (path / "run.py").is_file():
            return path.resolve()
    return None


def tool_path(path: str) -> str:
    """The pin configurator's FPGA bring-up page runs openFPGALoader from the path. Hand it the one the FPGA loader
    workspace finds (``$OPENFPGALOADER_EXECUTABLE``, a build in the submodule, the OSS CAD Suite), appended so the
    computer's own tools keep coming first."""
    import shutil
    if shutil.which("openFPGALoader", path=path or None):
        return path
    try:
        from .programmers import FpgaLoaderCenter
        found = FpgaLoaderCenter().executable()["path"]
    except Exception:                       # no loader anywhere: the page says so and explains the tool path
        found = ""
    return os.pathsep.join(filter(None, [path, str(Path(found).parent) if found else ""]))


def python() -> str:
    configured = os.environ.get("PIN_CONFIGURATOR_PYTHON")
    if configured:
        return configured
    if getattr(sys, "frozen", False):                  # the desktop app's bundled backend is no Python to run with
        import shutil
        return shutil.which("python3") or shutil.which("python") or "python3"
    return sys.executable


def missing_modules(interpreter: str | None = None) -> list[str]:
    """The pin configurator's modules the interpreter cannot import."""
    code = ("import importlib.util, sys; print(','.join(m for m in sys.argv[1:] "
            "if importlib.util.find_spec(m) is None))")
    try:
        out = subprocess.run([interpreter or python(), "-c", code, *REQUIRED_MODULES], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                             timeout=30, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError) as error:
        return [f"python ({error})"]
    return [m for m in out.split(",") if m]


def studio_boards_dir() -> Path | None:
    """The boards OpenOCD Studio made from data sheets (it re-exports pin_configurator's own boards too).

    Same rule as the Studio's server/pinconfig.ts: OPENOCD_GUI_PIN_BOARDS, else pin-boards beside its state
    file (OPENOCD_GUI_STATE, else <config>/openocd-studio/state.json). Used only once the Studio made one,
    so a pin project written there (pin_config.zpinproj) opens here with its board.
    """
    if os.environ.get("OPENOCD_GUI_PIN_BOARDS"):
        folder = Path(os.environ["OPENOCD_GUI_PIN_BOARDS"]).expanduser()
    else:
        if os.environ.get("OPENOCD_GUI_STATE"):
            state = Path(os.environ["OPENOCD_GUI_STATE"]).expanduser()
        elif os.name == "nt":
            state = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "openocd-studio" / "state.json"
        else:
            state = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "openocd-studio" / "state.json"
        folder = state.parent / "pin-boards"
    return folder.resolve() if (folder / "__init__.py").is_file() else None


def _free_port(host: str) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


class PinConfigurator:
    """One pin configurator process, started on demand."""

    def __init__(self, host: str = "127.0.0.1") -> None:
        self.host = host
        self.process: subprocess.Popen | None = None
        self.port: int | None = None
        self.log: list[str] = []
        self.lock = threading.Lock()
        self._missing: list[str] | None = None

    @property
    def url(self) -> str | None:
        return f"http://{self.host}:{self.port}/" if self.port else None

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def status(self, refresh: bool = False) -> dict[str, Any]:
        path = home()
        if refresh or self._missing is None:
            self._missing = missing_modules() if path else []
        version = (path / "VERSION").read_text(encoding="utf-8").strip() if path and (path / "VERSION").is_file() else ""
        return {"available": path is not None, "path": str(path) if path else None, "version": version,
                "python": python(), "missing": self._missing, "running": self.running(),
                "url": self.url if self.running() else None, "log": self.log[-40:],
                "install": "pip install -e '.[pins]'  (or: python bootstrap.py bootstrap --profile studio)",
                "setup": _setup_state("pins"), "auto_setup": _setup_enabled(), "auto_start": _autostart()}

    def start(self, timeout: float = 120.0) -> dict[str, Any]:
        # 120 s: on a busy NTFS drive (model_store) importing Flask and pdfplumber alone took 40-60 s
        with self.lock:
            if self.running():
                return self.status()
            from . import provision
            path = home()
            if path is None and provision.enabled() and not os.environ.get("PIN_CONFIGURATOR_HOME"):
                provision.run("pins", "Pin configurator", provision.fetch_submodule("externals/pin_configurator"), self.log)
                path = home()
            if path is None:
                raise FileNotFoundError("pin_configurator not found: run `git submodule update --init "
                                        "externals/pin_configurator` or set PIN_CONFIGURATOR_HOME")
            missing = missing_modules()
            if missing and all(m in PACKAGES for m in missing) and provision.enabled() and not getattr(sys, "frozen", False):
                self._missing = missing                      # its packages are not there: the Lab installs them
                provision.run("pins", "Pin configurator", provision.pip_install(python(), [PACKAGES[m] for m in missing]), self.log)
                missing = missing_modules()
            self._missing = missing
            if missing:
                raise RuntimeError(f"the pin configurator needs {', '.join(missing)}: pip install -e '.[pins]'")
            self.port = _free_port(self.host)
            env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(path), os.environ.get("PYTHONPATH")])),
                   "PYTHONUNBUFFERED": "1"}
            env["PATH"] = tool_path(env.get("PATH", ""))
            studio_boards = studio_boards_dir()
            if studio_boards and not env.get("PIN_CONFIGURATOR_BOARDS_DIR"):
                env["PIN_CONFIGURATOR_BOARDS_DIR"] = str(studio_boards)
            self.log = [line for line in self.log if line.startswith("[setup]")]      # what was set up stays readable
            self.process = subprocess.Popen(
                [python(), "run.py", "--host", self.host, "--port", str(self.port)], cwd=path, env=env,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
            threading.Thread(target=self._pump, args=(self.process,), daemon=True).start()
            deadline = time.time() + timeout
            while time.time() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError("the pin configurator exited: " + " | ".join(self.log[-6:]))
                try:
                    with urllib.request.urlopen(f"{self.url}api/boards", timeout=2) as response:
                        if response.status == 200:
                            return self.status()
                except (urllib.error.URLError, OSError):
                    time.sleep(0.3)
            self.stop()
            raise TimeoutError(f"the pin configurator did not answer within {timeout:.0f} s")

    def _pump(self, process: subprocess.Popen) -> None:
        for line in process.stdout or []:
            self.log.append(line.rstrip())
            del self.log[:-400]

    def stop(self) -> bool:
        from . import provision
        provision.cancel("pins")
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

    def boards(self) -> list[dict[str, Any]]:
        """The pin configurator's board packages (its ``/api/boards``: id, soc name, board, package, pin count)."""
        if not self.running():
            return []
        import json
        with urllib.request.urlopen(f"{self.url}api/boards", timeout=10) as response:
            data = json.loads(response.read())
        items = data if isinstance(data, list) else data.get("boards", [])
        return [item if isinstance(item, dict) else {"name": str(item)} for item in items]

    def pinout(self, package: str) -> list[dict[str, Any]]:
        """The pins of one board package with every function each can carry (its ``/api/board/<id>``)."""
        import json
        if not self.running():
            raise RuntimeError("the pin configurator is not running: press Start in the Pins workspace")
        try:
            with urllib.request.urlopen(f"{self.url}api/board/{urllib.parse.quote(package, safe='')}", timeout=20) as response:
                return list(json.loads(response.read()).get("pins") or [])
        except urllib.error.HTTPError as error:
            raise LookupError(f"the pin configurator has no package {package!r}") from error


def board_matches(mcus: list[str], packages: list[str]) -> dict[str, list[str]]:
    """Pin configurator board packages for each MCU name (or dev board id), best first: STM32L476RG ->
    stm32l476_lqfp64 (the R of the part number is its 64-pin package), nRF52840 -> nrf52840_qfn48, RP2040 ->
    rpi_pico. The names and aliases come from the part registry (embeddyn.mechatronics.identity)."""
    from ..identity import rank
    return {mcu: rank(mcu, packages) for mcu in mcus}
