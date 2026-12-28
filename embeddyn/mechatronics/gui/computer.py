"""System Monitor (externals/system_monitor) inside the Lab: the Computer workspace.

System Monitor is one Rust program with a dashboard of its own: temperatures, clocks, power and load of this computer,
its drivers, its health, stability tests and benchmarks. The Lab builds it, starts it on localhost and stops it again.
One that runs already (started by hand, with the computer, or by another Lab) is joined instead: a computer
needs one monitor, and only one at a time can record its history. A joined one goes on when the Lab stops.

System Monitor lets no other page show it in a frame. The Lab leaves that as it is and hands the dashboard on under its
own address, ``/computer/`` (:meth:`Computer.pass_on`), so the Lab's access token and origin check guard it too. What
is served there acts with the Lab's rights, so only a monitor that runs as the same user is joined.

Where the program comes from: ``$SYSTEM_MONITOR_BIN``, else the Lab's own build of the ``externals/system_monitor``
submodule (``$SYSTEM_MONITOR_HOME`` names another copy of the source), else ``system-monitor`` on the path. Its settings
and history are its own (``~/.config/system-monitor``, ``~/.local/share/system-monitor``).
"""
from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Mapping

import psutil

from .pins import _free_port

KEY = "computer"
NAME = "system-monitor"
EXE = NAME + (".exe" if os.name == "nt" else "")
PORT = 8642                                              # its usual one, so that its own tools find it
ANSWER_S = 900.0                                         # looking for driver updates takes it minutes
LARGEST = 200 * 1024 * 1024                              # a recording of frame times, as large as it takes itself
GIVEN = ("Content-Type", "X-System-Monitor")             # what a request hands on; never the Lab's cookie or token
OVERVIEW = ("temperature", "load", "power", "fan", "level")
_ONE_OF_MANY = re.compile(r"(Thread|Core) \d+ load$")     # the total says it
KEPT = ("Content-Type", "Content-Disposition", "Cache-Control")
_KEEP = """
import os, shutil, sys
built, kept, note, state, target = sys.argv[1:]
shutil.copy2(built, kept + ".new"); os.replace(kept + ".new", kept)
open(note, "w", encoding="utf-8").write(state)
shutil.rmtree(target, ignore_errors=True)
"""


# -- the program ---------------------------------------------------------------------------------------------------------
def home() -> Path | None:
    """The source, if it is here."""
    configured = os.environ.get("SYSTEM_MONITOR_HOME")
    path = Path(configured).expanduser() if configured else Path(__file__).resolve().parents[3] / "externals" / "system_monitor"
    return path.resolve() if (path / "Cargo.toml").is_file() else None


def _built() -> Path:
    from . import provision
    return provision.built(KEY) / EXE


def _note() -> Path:
    return _built().with_name("source.txt")


def program() -> str | None:
    configured = os.environ.get("SYSTEM_MONITOR_BIN")
    if configured:
        path = Path(configured).expanduser()
        return str(path) if path.is_file() else None
    return str(_built()) if _built().is_file() else shutil.which(NAME)


def outdated() -> bool:
    """Whether the Lab has a build to make: there is source, and no program, or one the Lab built from other source."""
    from . import provision
    source, now = home(), program()
    if os.environ.get("SYSTEM_MONITOR_BIN") or source is None:
        return False
    if now != str(_built()):
        return now is None
    try:
        return _note().read_text(encoding="utf-8") != provision.fingerprint(source)
    except OSError:
        return True


def steps(source: Path) -> list[Any]:
    """Build it, keep the program, and delete what the compiler left (more than a gigabyte)."""
    from . import provision
    cargo, target = provision.cargo_build(source, [NAME]), _built().with_name("target")
    if not cargo:
        return []
    build = provision.Step(cargo[0].title, (*cargo[0].command, "--locked", "--target-dir", str(target)), source)
    return [build, provision.Step("keep the program", (sys.executable, "-c", _KEEP, str(target / "release" / EXE), str(_built()), str(_note()),
                                                       provision.fingerprint(source), str(target)), provision.ROOT)]


def missing() -> list[str]:
    from . import provision
    return [] if program() or provision.cargo_build(Path("."), [NAME]) else ["cargo"]


# -- one that runs -------------------------------------------------------------------------------------------------------
def ask(port: int, method: str, path: str, body: bytes | None = None, headers: Mapping[str, str] | None = None,
        timeout: float = 5.0) -> tuple[int, dict[str, str], bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request(method, path, body, dict(headers or {}))
        answer = connection.getresponse()
        return answer.status, dict(answer.getheaders()), answer.read()
    finally:
        connection.close()


def _answers(port: int) -> dict[str, Any] | None:
    """Its latest readings; None when no monitor answers there, or only to who has its token."""
    try:
        status, _, body = ask(port, "GET", "/api/snapshot")
        found = json.loads(body) if status == 200 else None
    except (OSError, http.client.HTTPException, ValueError):
        return None
    return found if isinstance(found, dict) and "sensors" in found else None


def running_here() -> int | None:
    """The port of a System Monitor that this user runs already."""
    try:
        me = psutil.Process().username()
    except psutil.Error:
        return None
    for process in psutil.process_iter(["name"]):
        if process.info["name"] not in (NAME, EXE):
            continue
        try:
            if process.username() != me:
                continue
            look = getattr(process, "net_connections", None) or process.connections
            ports = [c.laddr.port for c in look(kind="tcp") if c.status == psutil.CONN_LISTEN]
        except psutil.Error:
            continue
        for port in ports:
            if _answers(port) is not None:
                return port
    return None


def _port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as trial:
        try:
            trial.bind(("127.0.0.1", PORT))
            return PORT
        except OSError:
            return _free_port("127.0.0.1")


class Computer:
    """The computer's monitor: the Lab's own process, or one it joined."""

    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None
        self.port: int | None = None
        self.log: list[str] = []
        self.lock = threading.Lock()

    def mine(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def running(self) -> bool:
        return self.port is not None and (self.mine() or _answers(self.port) is not None)

    def status(self, refresh: bool = False) -> dict[str, Any]:
        from . import provision
        running, now, source = self.running(), program(), home()
        found = _answers(self.port) if running and self.port else None
        return {"available": bool(now or source), "path": now or (str(source) if source else None), "missing": missing(), "running": running,
                "mine": self.mine(), "version": (found or {}).get("version", ""), "outdated": outdated(), "log": self.log[-40:],
                "url": "/computer/" if running else None, "address": f"http://127.0.0.1:{self.port}" if running else None,
                "setup": provision.state(KEY), "auto_setup": provision.enabled(), "auto_start": provision.autostart()}

    def prepare(self) -> str:
        """The program, built first when that is needed and can be done."""
        from . import provision
        if home() is None and program() is None and provision.enabled():
            provision.run(KEY, "System Monitor", provision.fetch_submodule("externals/system_monitor"), self.log)
        source = home()
        if source is not None and outdated() and provision.enabled() and not provision.failed_before(KEY, source):
            try:
                provision.run(KEY, "System Monitor", steps(source), self.log)
            except provision.SetupFailed:
                if program() is None:
                    raise
                provision.note_failure(KEY, source)          # the build there is still does
        now = program()
        if now is None:
            raise FileNotFoundError("System Monitor is not here: it needs Rust (https://rustup.rs) to be built from externals/system_monitor, "
                                    "or set SYSTEM_MONITOR_BIN to its program")
        return now

    def start(self, timeout: float = 20.0) -> dict[str, Any]:
        with self.lock:
            if self.running():
                return self.status()
            self.port = running_here()
            if self.port is None:
                self._launch(self.prepare(), timeout)
            else:
                self.log.append(f"joined the System Monitor that runs at http://127.0.0.1:{self.port}")
        return self.status()

    def _launch(self, executable: str, timeout: float) -> None:
        self.log = [line for line in self.log if line.startswith("[setup]")]
        port = _port()
        process = self.process = subprocess.Popen([executable, "serve", "--no-open", "--port", str(port)], stdin=subprocess.DEVNULL,
                                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                                  start_new_session=True)
        threading.Thread(target=self._pump, args=(process,), daemon=True).start()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if process.poll() is not None:
                self.port = running_here()                   # another Lab was quicker
                if self.port is None:
                    raise RuntimeError("System Monitor exited: " + " | ".join(self.log[-6:]))
                return
            if _answers(port) is not None:
                self.port = port
                return
            time.sleep(0.2)
        self._end()
        raise TimeoutError(f"System Monitor did not answer within {timeout:.0f} s")

    def _pump(self, process: subprocess.Popen) -> None:
        for line in process.stdout or []:
            self.log.append(line.rstrip())
            del self.log[:-400]

    def _end(self) -> bool:
        process, self.process, self.port = self.process, None, None
        if process is None or process.poll() is not None:
            return False
        process.terminate()                                  # it saves its history and ends a test that runs
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        return True

    def stop(self) -> bool:
        """End the Lab's own monitor; one that was joined is only let go."""
        from . import provision
        provision.cancel(KEY)
        return self._end()

    # -- its page, under the Lab's address -----------------------------------------------------------------------------
    def pass_on(self, method: str, target: str, headers: Mapping[str, str], body: bytes | None) -> tuple[int, dict[str, str], bytes]:
        """Hand a request for ``/computer/<target>`` to the monitor. Raises OSError when none runs."""
        if self.port is None:
            raise ConnectionError("System Monitor is not running")
        given = {k: headers[k] for k in GIVEN if headers.get(k)}
        try:
            status, said, answer = ask(self.port, method, "/" + target, body, given, ANSWER_S)
        except http.client.HTTPException as error:
            raise ConnectionError(f"System Monitor broke off: {error}") from error
        names = {k.lower(): v for k, v in said.items()}
        policy = names.get("content-security-policy") or "default-src 'self'"
        return status, {**{k: names[k.lower()] for k in KEPT if k.lower() in names}, "X-Content-Type-Options": "nosniff",
                        "Content-Security-Policy": f"{policy}; frame-ancestors 'self'"}, answer


# -- in words (the CLI, the AI assistant) --------------------------------------------------------------------------------
def readings(monitor: Computer | None = None) -> dict[str, Any]:
    """What the monitor that runs reads now; without one the program is asked once. Nothing is started or built."""
    port = (monitor.port if monitor else None) or running_here()
    found = _answers(port) if port else None
    if found is not None:
        return found
    now = program()
    if now is None:
        raise ValueError("System Monitor is not built yet: open the Lab's Computer workspace once")
    try:
        said = subprocess.run([now, "sensors", "--json"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30, check=True).stdout
        given = json.loads(said)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise ValueError(f"System Monitor gave no readings: {error}") from error
    return given if isinstance(given, dict) else {"sensors": given}


def digest(found: Mapping[str, Any], about: str = "", most: int = 40) -> list[dict[str, Any]]:
    """The sensors whose id, device, name, category or kind holds ``about``; without it the ones that tell how the
    computer fares: temperature, load, power, fans."""
    words, rows = about.lower().split(), []
    for s in found.get("sensors") or []:
        if s.get("value") is None or s.get("hidden"):
            continue
        text = " ".join(str(s.get(k, "")) for k in ("id", "device", "name", "category", "kind")).lower()
        if all(w in text for w in words) if words else s.get("kind") in OVERVIEW and not _ONE_OF_MANY.match(str(s.get("name"))):
            rows.append({k: s.get(k) for k in ("device", "name", "kind", "value", "unit", "min", "max", "limit") if s.get(k) is not None})
    return rows[:most]


def lines(found: Mapping[str, Any], about: str = "", most: int = 200) -> list[str]:
    out, device = [], None
    for s in digest(found, about, most):
        if s["device"] != device:
            device = s["device"]
            out.append(str(device))
        limit = f"   (limit {s['limit']:g})" if s.get("limit") else ""
        out.append(f"  {s['name']:<34} {s['value']:>10.1f} {s.get('unit', '')}{limit}")
    return out
