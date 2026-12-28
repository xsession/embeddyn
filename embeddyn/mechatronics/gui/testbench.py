"""The test bench (externals/pyontrust) inside the Lab: the Bench workspace.

pyontrust measures real boards: power meters and supplies, Analog Discovery, CAN, cameras, thermal cameras, test profiles
with limits, and FlowLab's block diagrams. It is a Flask application with absolute addresses in its pages, so the Lab runs
it as a child process on a free localhost port and shows it in a frame, like the other tools.

Where it comes from: ``$PYONTRUST_HOME``, else the ``externals/pyontrust`` submodule of this checkout. The Python that runs
it: ``$PYONTRUST_PYTHON``, else the Lab's own (the ``bench`` extra). It keeps its profiles, benches, diagrams and results in
``$EMBEDDYN_BENCH_DIR``, else ``bench`` in embeddyn's data folder, never in the checkout.

What it measured goes into the Lab's run history (:func:`measurement`, runs.py), where a run on the bench is compared with
an emulated one, signal by signal.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

from .pins import _free_port

REQUIRED_MODULES = ("flask", "numpy")                       # without these it does not start
OPTIONAL_MODULES = {"pandas": "CSV plotter", "matplotlib": "plots as pictures", "serial": "serial supplies and meters",
                    "cv2": "cameras: microscopy, 3D scan, spectroscopy, light and LED checks", "can": "CAN adapters"}
LARGEST = 256 * 1024 ** 2                                    # of a measurement that is read
UNITS = {"_a": "A", "_v": "V", "_w": "W", "_c": "°C", "_hz": "Hz", "_s": "s", "_ma": "mA", "_ua": "µA", "_mv": "mV"}


def home() -> Path | None:
    configured = os.environ.get("PYONTRUST_HOME")
    candidates = [Path(configured).expanduser()] if configured else []
    candidates.append(Path(__file__).resolve().parents[3] / "externals" / "pyontrust")
    for path in candidates:
        if (path / "src" / "pyontrust" / "gateway" / "app.py").is_file():
            return path.resolve()
    return None


def data_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_BENCH_DIR")
    if configured:
        return Path(configured).expanduser()
    from ...services import data_dir as embeddyn_data
    return embeddyn_data() / "bench"


def python() -> str:
    configured = os.environ.get("PYONTRUST_PYTHON")
    if configured:
        return configured
    if getattr(sys, "frozen", False):                        # the desktop app's bundled backend is no Python to run with
        return shutil.which("python3") or shutil.which("python") or "python3"
    return sys.executable


def modules() -> tuple[list[str], list[str]]:
    """The modules it cannot do without that are missing, and the optional ones."""
    code = ("import importlib.util, sys; print(','.join(m for m in sys.argv[1:] "
            "if importlib.util.find_spec(m) is None))")
    try:
        out = subprocess.run([python(), "-c", code, *REQUIRED_MODULES, *OPTIONAL_MODULES], capture_output=True, text=True,
                             stdin=subprocess.DEVNULL, timeout=30, check=True).stdout.strip().split(",")
    except (OSError, subprocess.SubprocessError) as error:
        return [f"python ({error})"], []
    return [m for m in out if m in REQUIRED_MODULES], [m for m in out if m in OPTIONAL_MODULES]


def guarded(path: Path) -> bool:
    """Whether this pyontrust refuses other sites' pages. One that does not would run any web page's commands."""
    try:
        return "PYONTRUST_EMBED_ORIGINS" in (path / "src/pyontrust/gateway/middleware.py").read_text(encoding="utf-8")
    except OSError:
        return False


def _bench_installs(path: Path) -> bool:
    """Whether the bench will install packages when it starts (python -m pyontrust.deps knows; the Lab's own list of
    optional modules is shorter). Then the wait for its first answer is minutes, not a minute."""
    if os.environ.get("PYONTRUST_AUTO_INSTALL", "1").strip().lower() in {"0", "no", "false", "off"}:
        return False
    try:
        done = subprocess.run([python(), "-m", "pyontrust.deps", "--json"], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              timeout=30, env={**os.environ, "PYTHONPATH": str(path / "src"), "PYTHONDONTWRITEBYTECODE": "1"})
        return any(p["kind"] == "standard" and p["pip"] and not p["installed"] for p in json.loads(done.stdout)["packages"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return False


def _setup_state() -> Any:
    from . import provision
    return provision.state("bench")


def _setup_enabled() -> bool:
    from . import provision
    return provision.enabled()


def _autostart() -> bool:
    from . import provision
    return provision.autostart()


def _chosen_place() -> str:
    from ..stations import client
    try:
        return client.bench_place()
    except client.StationError:
        return ""


def _places() -> list[str]:
    from ..stations import client
    try:
        return [s["name"] for s in client.known()]
    except client.StationError:
        return []


class TestBench:
    """One pyontrust gateway process, started on demand."""
    __test__ = False                                         # not a test case, whatever pytest thinks of the name

    def __init__(self, host: str = "127.0.0.1") -> None:
        self.host = host
        self.process: subprocess.Popen | None = None
        self.port: int | None = None
        self.log: list[str] = []
        self.ready = False                                   # it answers: a page loaded before that stays white
        self.lock = threading.Lock()
        self.embedders: list[str] = []                       # the Lab's own origins: only they may show it in a frame
        self._modules: tuple[list[str], list[str]] | None = None
        self.place = _chosen_place()                         # a station (stations/) whose bench is used; "" for this computer
        self._far: Any = None                                # the way there while it runs

    @property
    def url(self) -> str | None:
        return f"http://{self.host}:{self.port}/" if self.port else None

    def running(self) -> bool:
        if self.place:
            return self._far is not None and not self._far.closed
        return self.ready and self._alive()

    def _alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def move(self, place: str) -> None:
        """From now on the bench of that station, or of this computer."""
        from ..stations import client
        with self.lock:
            client.bench_place(place)
            self.stop()
            self.place, self.port, self.log = place, None, []

    def _status_there(self) -> dict[str, Any]:
        up = self.running()
        if self._far is not None and not up:
            self.log.append(self._far.error or "the connection ended")
            self._far = None
        return {"available": True, "path": f"embeddyn on {self.place}", "version": self._version if up else "", "python": f"on {self.place}", "missing": [], "optional": {},
                "running": up, "starting": self.lock.locked() and not up, "url": f"http://127.0.0.1:{self._far.port}/" if up else None, "data": f"on {self.place}",
                "log": self.log[-40:], "install": "", "setup": None, "auto_setup": False, "auto_start": False}

    def _start_there(self) -> dict[str, Any]:
        from ..stations import client
        self.log.append(f"starting the test bench of {self.place}")
        try:
            sock, _, said = client.open_stream(self.place, {"do": "bench", "origins": self.embedders}, timeout=900.0)
        except client.StationError as error:
            self.log.append(str(error))
            raise RuntimeError(str(error)) from error
        sock.settimeout(None)
        self._version = said.get("version", "")
        self._far = client.Forward(self.place, "bench", f"Test bench of {self.place}", {"do": "join", "session": said["session"], "port": "http"}, sock)
        return self.status()

    def status(self, refresh: bool = False) -> dict[str, Any]:
        return {**(self._status_there() if self.place else self._status_here(refresh)), "place": self.place, "places": _places()}

    def _status_here(self, refresh: bool = False) -> dict[str, Any]:
        path = home()
        if refresh or self._modules is None:
            self._modules = modules() if path else ([], [])
        missing, optional = self._modules
        if path and not guarded(path):
            missing = [*missing, "a pyontrust that refuses other sites' pages"]
        version = ""
        if path:
            found = re.search(r'__version__\s*=\s*"([^"]+)"', (path / "src/pyontrust/__init__.py").read_text(encoding="utf-8"))
            version = found[1] if found else ""
        return {"available": path is not None, "path": str(path) if path else None, "version": version, "python": python(),
                "missing": missing, "optional": {m: OPTIONAL_MODULES[m] for m in optional}, "running": self.running(),
                "starting": self._alive() and not self.ready,
                "url": self.url if self.running() else None, "data": str(data_dir()), "log": self.log[-40:],
                "install": "pip install -e '.[bench]'", "setup": _setup_state(), "auto_setup": _setup_enabled(), "auto_start": _autostart()}

    def start(self, timeout: float = 60.0) -> dict[str, Any]:
        with self.lock:
            if self.running():
                return self.status()
            if self.place:
                return self._start_there()
            from . import provision
            path = home()
            if path is None and provision.enabled() and not os.environ.get("PYONTRUST_HOME"):
                provision.run("bench", "Test bench", provision.fetch_submodule("externals/pyontrust"), self.log)
                path = home()
            if path is None:
                raise FileNotFoundError("pyontrust not found: run `git submodule update --init externals/pyontrust` or set "
                                        "PYONTRUST_HOME")
            missing = self.status(refresh=True)["missing"]
            lacking = [m for m in missing if m in REQUIRED_MODULES]
            if lacking and lacking == missing and provision.enabled() and not getattr(sys, "frozen", False):
                # without Flask and NumPy it cannot even start to install the rest itself: the Lab installs these two
                provision.run("bench", "Test bench", provision.pip_install(python(), [{"flask": "flask>=3.1", "numpy": "numpy>=1.24"}[m] for m in lacking]), self.log)
                missing = self.status(refresh=True)["missing"]
            if missing:
                raise RuntimeError(f"the test bench needs {', '.join(missing)}: pip install -e '.[bench]'")
            place = data_dir()
            place.mkdir(parents=True, exist_ok=True)
            if (path / "data").is_dir() and not (place / "data").exists():
                shutil.copytree(path / "data", place / "data")          # its examples; from here on they are the user's
            if (self._modules and self._modules[1]) or _bench_installs(path):
                timeout = max(timeout, 900.0)                # it installs what is missing first: that takes its time
            self.port = _free_port(self.host)
            env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1", "MPLBACKEND": "Agg",
                   "PYTHONPATH": os.pathsep.join(filter(None, [str(path / "src"), str(path / "tools"), os.environ.get("PYTHONPATH")])),
                   "PYONTRUST_EMBED_ORIGINS": " ".join(self.embedders)}
            self.log = [line for line in self.log if line.startswith("[setup]")]      # what was set up stays readable
            self.ready = False
            self.process = subprocess.Popen(
                [python(), "-m", "pyontrust.gateway.app", "--host", self.host, "--port", str(self.port), "--artifacts",
                 str(place / "artifacts")], cwd=place, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", start_new_session=True)
            threading.Thread(target=self._pump, args=(self.process,), daemon=True).start()
            deadline = time.time() + timeout
            while time.time() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError("the test bench exited: " + " | ".join(self.log[-6:]))
                try:
                    with urllib.request.urlopen(f"{self.url}api/health", timeout=2) as response:
                        if response.status == 200:
                            self.ready = True
                            return self.status()
                except (urllib.error.URLError, OSError):
                    time.sleep(0.3)
            self.stop()
            raise TimeoutError(f"the test bench did not answer within {timeout:.0f} s")

    def _pump(self, process: subprocess.Popen) -> None:
        for line in process.stdout or []:
            self.log.append(line.rstrip())
            del self.log[:-400]

    def stop(self) -> bool:
        from . import provision
        if self._far is not None:
            self._far.close()
            self._far = None
            return True
        provision.cancel("bench")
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


# -- what it measured ---------------------------------------------------------------------------------------------------
def _json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def measurements(place: str = "") -> list[dict[str, Any]]:
    """The results of the bench here, or of the one at a station."""
    if not place:
        return measured_here()
    from ..stations import client
    try:
        return client.ask(place, "measured")["measurements"]
    except client.StationError:
        return []


def measurement(name: str, place: str = "") -> dict[str, Any]:
    if not place:
        return measurement_here(name)
    from ..stations import client
    try:
        table = client.ask(place, "measured", id=name, timeout=120.0)["table"]
    except client.StationError as error:
        raise LookupError(str(error)) from error
    return {**table, "rows": np.array(table["rows"], dtype=float), "source": f"{table['source']} on {place}"}


def measured_here(limit: int = 100) -> list[dict[str, Any]]:
    """The bench's results with a trace, the newest first. Read from its folder, so it need not run."""
    place = data_dir() / "artifacts"
    found = [p for p in place.iterdir() if (p / "power_trace.csv").is_file()] if place.is_dir() else []
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for path in found[:limit]:
        meta, summary = _json(path / "meta.json"), _json(path / "summary.json")
        out.append({"id": path.name, "name": str((meta.get("test") or {}).get("name") or path.name), "time": path.stat().st_mtime,
                    "seconds": summary.get("duration_s"), "samples": summary.get("samples"), "error": meta.get("error") or "",
                    "verdict": _json(path / "verdict.json").get("verdict") or "", "simulated": bool(meta.get("simulated"))})
    return out


def _number(text: str, comma: bool) -> float:
    text = text.strip().strip('"')
    if comma:
        text = text.replace(",", ".")
    try:
        return float(text) if text else math.nan
    except ValueError:
        return math.nan


def read_table(text: str) -> dict[str, Any]:
    """A CSV with a time column first, as pyontrust, oscilloscopes and loggers write them: any lines before the heading,
    ``,`` ``;`` or tab between the values, and decimal commas."""
    lines = [line for line in text.lstrip("\ufeff").splitlines() if line.strip()]
    best: tuple[int, int, str, bool] | None = None
    for mark in (";", "\t", ","):
        for start, line in enumerate(lines[:200]):
            cells = line.split(mark)
            comma = mark != "," and "." not in line and "," in line
            if len(cells) > 1 and math.isfinite(_number(cells[0], comma)) and any(math.isfinite(_number(c, comma)) for c in cells[1:]):
                if best is None or len(cells) > best[0]:
                    best = (len(cells), start, mark, comma)
                break
    if best is None:
        raise ValueError("no table with a time and at least one value was found in this file")
    width, start, mark, comma = best
    if not comma and mark != ",":                             # the first line may have whole numbers only
        comma = any("," in line for line in lines[start:start + 200])
    heading = next(csv.reader([lines[start - 1]], delimiter=mark), []) if start else []
    names = [c.strip() for c in heading] if len(heading) == width else []
    names = [n or f"column {i + 1}" for i, n in enumerate(names)] if names else [f"column {i + 1}" for i in range(width)]
    rows = np.array([[_number(c, comma) for c in (*cells, *[""] * width)][:width]
                     for cells in csv.reader(io.StringIO("\n".join(lines[start:])), delimiter=mark)], dtype=float)
    rows = rows[np.isfinite(rows[:, 0])]
    if len(rows) > 1 and np.any(np.diff(rows[:, 0]) < 0):
        raise ValueError(f"the first column ({names[0]}) goes backwards, so it is not a time")
    used = [i for i in range(1, width) if np.isfinite(rows[:, i]).any()]
    units = {}
    for i in used:
        inside = re.search(r"[\[(]([^\])]{1,8})[\])]\s*$", names[i])
        suffix = next((u for k, u in sorted(UNITS.items(), key=lambda x: -len(x[0])) if names[i].lower().endswith(k)), "")
        units[names[i]] = inside[1].strip() if inside else suffix
    if len({names[i] for i in used}) != len(used):
        raise ValueError("two columns have the same name")
    return {"names": [names[i] for i in used], "units": units, "rows": rows[:, [0, *used]]}


def measurement_here(name: str) -> dict[str, Any]:
    """One result of the bench: its trace, its summary and its verdict."""
    if not re.fullmatch(r"[\w-][\w.-]*", name or ""):
        raise LookupError("no such measurement")
    path = data_dir() / "artifacts" / name
    trace = path / "power_trace.csv"
    if not trace.is_file():
        raise LookupError("this measurement is not there any more")
    if trace.stat().st_size > LARGEST:
        raise ValueError(f"this measurement is larger than {LARGEST // 1024 ** 2} MiB")
    meta, verdict = _json(path / "meta.json"), _json(path / "verdict.json")
    table = read_table(trace.read_text(encoding="utf-8"))
    note = [f"Verdict: {verdict['verdict']}"] if verdict.get("verdict") else []
    if meta.get("simulated"):
        note.append("Made with pyontrust's simulated meter, not measured")
    return {**table, "title": str((meta.get("test") or {}).get("name") or name), "source": f"bench: {name}",
            "metrics": {k: v for k, v in _json(path / "summary.json").items() if isinstance(v, (int, float))},
            "note": ". ".join(note), "error": str(meta.get("error") or "")}


def arrange(table: dict[str, Any], signals: dict[str, Any], start: float = 0.0) -> dict[str, Any]:
    """The columns under the names they have in the project: ``{column: {"as": signal, "factor": 1000}}``; a column with an
    empty name is left out. ``start`` is the time in the measurement that the run calls 0."""
    names, picked, units = [], [0], {}
    rows = np.array(table["rows"], dtype=float)
    for number, column in enumerate(table["names"], 1):
        how = signals.get(column) or {"as": column}
        name, factor = str(how.get("as", column) or "").strip(), float(how.get("factor") or 1)
        if not name:
            continue
        if name in names:
            raise ValueError(f"two columns would be the signal {name}")
        if not math.isfinite(factor):
            raise ValueError(f"{column}: the factor is no number")
        rows[:, number] *= factor
        names.append(name)
        picked.append(number)
        units[name] = str(how.get("unit") if how.get("unit") is not None else table["units"].get(column, "") if factor == 1 else "")
    if not names:
        raise ValueError("choose at least one column")
    rows = rows[:, picked]
    rows[:, 0] -= float(start)
    return {**table, "names": names, "units": units, "rows": rows[rows[:, 0] >= 0]}
