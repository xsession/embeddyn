"""SolidCraft (externals/solidcraft) beside the Lab: the Mechanical workspace.

SolidCraft is a parametric 3-D CAD application in Rust: sketches, features, assemblies with joints and motion
studies, sheet metal, STEP/STL/glTF/URDF exchange. This fork adds a **Multiphysics** workspace whose studies (flow
and heat today, through the ``cfd-solve`` companion) are saved in the design file. It is a native program with its
own window; compiled for the browser (solidcraft_web.py) the same program runs whole inside the Mechanical tab, where
its Open and Save work on the Lab's designs (:meth:`Mechanical.read`, :meth:`Mechanical.write`). The Lab keeps the
designs of the mechanical side in one folder and

* opens a design in the SolidCraft window (``solidcraft --control PORT design.sc``), with the companion solver
  named in ``SOLIDCRAFT_CFD_SOLVE`` so Multiphysics studies run, and talks to the open window over its control
  channel (JSON lines on localhost, a token per launch): :meth:`Mechanical.request`;
* reads a design without the window, through ``solidcraft-cli``: a preview picture, bodies with volume, area and
  mass, the Multiphysics studies and their runs;
* exports it for the other engines: STEP, STL, OBJ, 3MF and GLB (3-D view, printing), URDF, SDF and MJCF (robot
  simulators: the MuJoCo and Webots plants), and the exchange snapshot (a welded mesh per body with named faces
  and materials: what an FEM, EM or RF solver meshes from).

Where it comes from: ``$SOLIDCRAFT_HOME``, else the ``externals/solidcraft`` submodule of this checkout, built
with ``cargo build --release -p solidcraft -p solidcraft-cli`` (and ``BUILD_SOLVER`` for the solver).
Single files can be named instead: ``$SOLIDCRAFT_APP``, ``$SOLIDCRAFT_CLI``, ``$SOLIDCRAFT_CFD_SOLVE``. The designs:
``$EMBEDDYN_MECHANICAL_HOME``, else ``~/.local/share/embeddyn/mechanical``.
"""
from __future__ import annotations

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
from typing import Any

from .pins import _free_port

BUILD = "cargo build --release -p solidcraft -p solidcraft-cli"
PACKAGES = {"app": "solidcraft", "cli": "solidcraft-cli"}
# The solver with its flow on the graphics card, on all processor cores. It has a folder of its own, because SolidCraft's own start
# script builds one without the card into target; the manifest is named from outside, so that cargo takes its own copy of the crates.
BUILD_SOLVER = "cargo build --release --locked --features gpu,parallel --manifest-path companion/cfd-solvers-rs/Cargo.toml --target-dir target-gpu"
DESIGN_SUFFIXES = (".sc", ".solidcraft", ".step", ".stp")
MESH_FORMATS = ("step", "stl", "obj", "3mf", "glb", "urdf")            # what `run --out` writes, by extension
COMMAND_FORMATS = {"sdf": "file.export_sdf", "mjcf": "file.export_mjcf"}  # what an engine command writes
EXTENSIONS = {"mjcf": "xml"}
EXE = ".exe" if os.name == "nt" else ""


def home() -> Path | None:
    """The SolidCraft source tree (with its build in ``target/release``)."""
    configured = os.environ.get("SOLIDCRAFT_HOME")
    candidates = [Path(configured).expanduser()] if configured else []
    candidates.append(Path(__file__).resolve().parents[3] / "externals" / "solidcraft")
    for path in candidates:
        if (path / "Cargo.toml").is_file() and (path / "apps" / "solidcraft-cli").is_dir():
            return path.resolve()
    return None


def _program(variable: str, name: str, relative: Path) -> str | None:
    configured = os.environ.get(variable)
    if configured:
        return configured if Path(configured).expanduser().is_file() else None
    path = home()
    if path is not None and (path / relative).is_file():
        return str(path / relative)
    return shutil.which(name)


def app() -> str | None:
    return _program("SOLIDCRAFT_APP", "solidcraft", Path("target") / "release" / f"solidcraft{EXE}")


def cli() -> str | None:
    return _program("SOLIDCRAFT_CLI", "solidcraft-cli", Path("target") / "release" / f"solidcraft-cli{EXE}")


def solver() -> str | None:
    path = home()
    own = Path("target-gpu") / "release" / f"cfd-solve{EXE}"
    if path is None or not (path / own).is_file():
        own = Path("companion") / "cfd-solvers-rs" / "target" / "release" / f"cfd-solve{EXE}"
    return _program("SOLIDCRAFT_CFD_SOLVE", "cfd-solve", own)


def data_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_MECHANICAL_HOME")
    if configured:
        return Path(configured).expanduser()
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "embeddyn" / "mechanical"


def control_dir() -> Path:
    """Where the SolidCraft window writes its control token (docs/control-protocol.md of SolidCraft)."""
    configured = os.environ.get("SOLIDCRAFT_CONTROL_DIR")
    if configured:
        return Path(configured).expanduser()
    if sys.platform == "win32":                            # its data_dir(), crates/engine/src/recovery.rs
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "SolidCraft" / "control"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "SolidCraft" / "control"
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "solidcraft" / "control"


def version(path: Path | None = None) -> str:
    path = path or home()
    if path is None:
        return ""
    try:
        text = (path / "Cargo.toml").read_text(encoding="utf-8")
    except OSError:
        return ""
    found = re.search(r'^\s*version\s*=\s*"([^"]+)"', text, re.M)
    return found.group(1) if found else ""


def _safe_name(name: str) -> str:
    """A file name inside the designs folder: no folders, no hidden files."""
    name = Path(str(name)).name
    if not name or name.startswith(".") or not re.fullmatch(r"[\w .+\-()\[\]]+", name):
        raise ValueError(f"not a design name: {name!r}")
    return name


class Changed(ValueError):
    """The design's file is not the one this save was made from."""


class Mechanical:
    """The designs folder, the headless CLI and at most one SolidCraft window."""

    def __init__(self, host: str = "127.0.0.1") -> None:
        self._preparing = threading.Lock()               # one build of SolidCraft at a time
        self._writing = threading.Lock()
        self.web_error = ""                              # why the browser edition could not be built
        self.host = host
        self.process: subprocess.Popen | None = None
        self.port: int | None = None
        self.design: str = ""                   # the design the window was opened with
        self.log: list[str] = []
        self.lock = threading.Lock()

    # ---- what is there -------------------------------------------------------------------------------------
    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def designs(self) -> list[dict[str, Any]]:
        folder = data_dir()
        if not folder.is_dir():
            return []
        found = []
        for path in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if path.is_file() and path.suffix.lower() in DESIGN_SUFFIXES:
                stat = path.stat()
                found.append({"name": path.name, "bytes": stat.st_size, "modified": stat.st_mtime, "version": self._version(path)})
        return found

    def status(self) -> dict[str, Any]:
        from . import solidcraft_web
        path = home()
        programs = {"app": app(), "cli": cli(), "solver": solver()}
        missing = [name for name, program in programs.items() if not program and name != "solver"]
        return {"available": path is not None or bool(programs["cli"] or programs["app"]),
                "path": str(path) if path else None, "version": version(path), **programs, "missing": missing,
                "display": bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or os.name == "nt"
                                or os.uname().sysname == "Darwin"),
                "web": solidcraft_web.site() is not None, "web_error": self.web_error,
                "running": self.running(), "port": self.port if self.running() else None,
                "design": self.design if self.running() else "", "data": str(data_dir()),
                "designs": self.designs(), "formats": [*MESH_FORMATS, *COMMAND_FORMATS, "snapshot"],
                "log": self.log[-40:],
                # only what is missing: an open window locks its program on Windows, and building that again fails
                "build": "cargo build --release " + " ".join(f"-p {PACKAGES[name]}" for name in missing or PACKAGES), "build_solver": BUILD_SOLVER,
                "setup": self._provision().state("mechanical"), "auto_setup": self._provision().enabled()}

    @staticmethod
    def _provision() -> Any:
        from . import provision
        return provision

    def prepare(self) -> bool:
        """Build what is missing of SolidCraft (its window, its command line) so that nobody has to: fetch the
        submodule if it is not there, then ``cargo build`` only the missing programs. True when all is there."""
        provision = self._provision()
        if not provision.enabled():
            return bool(app() and cli())
        with self._preparing:                                # the Lab's start and the Open button may both ask
            return self._prepare(provision)

    def _prepare(self, provision: Any) -> bool:
        path = home()
        if path is None and not os.environ.get("SOLIDCRAFT_HOME") and not (app() or cli()):
            provision.run("mechanical", "SolidCraft", provision.fetch_submodule("externals/solidcraft"), self.log)
            path = home()
        missing = [name for name, found in (("app", app()), ("cli", cli())) if not found]
        if path is not None and missing and not self.running():
            provision.run("mechanical", "SolidCraft", provision.cargo_build(path, [PACKAGES[name] for name in missing]), self.log)
        return bool(app() and cli())

    def prepare_web(self) -> bool:
        """Build the browser edition, when there is none or it is of another state of the source. A page that is
        there stays in use until the new one is finished, and when the build fails."""
        from . import solidcraft_web
        provision = self._provision()
        with self._preparing:
            source = home()
            if solidcraft_web.current(source) or source is None or not provision.enabled():
                return solidcraft_web.site() is not None
            steps = solidcraft_web.steps(source)
            self.web_error = "" if steps else "it needs Rust (cargo) on this computer"
            try:
                provision.run("mechanical", "SolidCraft in the tab", steps, self.log)
            except provision.SetupFailed as error:
                self.web_error = str(error)
        return solidcraft_web.site() is not None

    # ---- the files, for the program in the tab ---------------------------------------------------------------
    @staticmethod
    def _version(path: Path) -> str:
        info = path.stat()
        return f'"{info.st_mtime_ns:x}-{info.st_size:x}"'

    def read(self, name: str) -> tuple[bytes, str]:
        """A design's file and its version."""
        path = self._path(name)
        with self._writing:
            return path.read_bytes(), self._version(path)

    def write(self, name: str, data: bytes, version: str) -> str:
        """Keep a design saved in the tab; its new version. ``version`` is the one it was read with, empty for a new
        design: a file that has changed since, or that is there already, is not written over (:class:`Changed`)."""
        name = _safe_name(name)
        if Path(name).suffix.lower() not in (".sc", ".solidcraft"):
            raise ValueError("a design is saved as a .sc file; use Export for other formats")
        if not data:
            raise ValueError("an empty file is not a design")
        path = data_dir() / name
        with self._writing:
            if path.is_file():
                if not version:
                    raise Changed(f"there is already a design named {name}: choose another name")
                if version != self._version(path):
                    raise Changed("the design was changed outside this tab since it was opened here: keep yours with Save As under another name")
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(f".{name}.part")
            try:
                with part.open("wb") as out:
                    out.write(data)
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(part, path)
            finally:
                part.unlink(missing_ok=True)
            return self._version(path)

    def _path(self, name: str) -> Path:
        path = data_dir() / _safe_name(name)
        if not path.is_file():
            raise FileNotFoundError(f"no design {path.name} in {data_dir()}")
        return path

    # ---- the headless CLI ----------------------------------------------------------------------------------
    def _cli(self, arguments: list[str], timeout: float = 300.0) -> subprocess.CompletedProcess:
        program = cli()
        if not program:
            raise FileNotFoundError("solidcraft-cli not found: build SolidCraft (`" + BUILD + "`) or set SOLIDCRAFT_CLI")
        folder = data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        done = subprocess.run([program, *arguments], cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              stdin=subprocess.DEVNULL, timeout=timeout)
        if done.returncode != 0:
            raise RuntimeError("SolidCraft: " + (done.stderr or done.stdout).strip()[-600:])
        return done

    def execute(self, name: str | None, command: str, params: dict[str, Any] | None = None) -> Any:
        """One engine command on a design (or on an empty one), headless; nothing is saved."""
        arguments = ["exec"]
        if name:
            arguments += ["--in", str(self._path(name))]
        arguments += [command, json.dumps(params or {})]
        return json.loads(self._cli(arguments).stdout or "null")

    def session(self, name: str | None = None) -> "Session":
        """A headless session that stays open, on a design or on an empty one: for studies, which run in the background."""
        return Session(self._path(name) if name else None)

    def create(self, name: str, script: str | Path | None = None) -> dict[str, Any]:
        """A new design in the folder: empty, or built by a command script (SolidCraft's docs/scripts.md)."""
        target = data_dir() / _safe_name(name if Path(name).suffix else f"{name}.sc")
        if target.suffix.lower() != ".sc":
            raise ValueError("a new design is a .sc file")
        if target.exists():
            raise FileExistsError(f"{target.name} exists")
        if script is None:
            source = target.with_suffix(".empty.json")
            target.parent.mkdir(parents=True, exist_ok=True)
            source.write_text("[]\n", encoding="utf-8")
            try:
                self._cli(["run", str(source), "--save", str(target), "--quiet", "--allow-errors"])
            finally:
                source.unlink(missing_ok=True)
        else:
            self._cli(["run", str(Path(script).resolve()), "--save", str(target), "--quiet"])
        return {"name": target.name, "file": str(target)}

    def add(self, source: str | Path) -> dict[str, Any]:
        """Copy a design or STEP file into the folder."""
        source = Path(source).expanduser()
        if not source.is_file() or source.suffix.lower() not in DESIGN_SUFFIXES:
            raise ValueError(f"not a design or STEP file: {source}")
        target = data_dir() / _safe_name(source.name)
        if target.exists():
            raise FileExistsError(f"{target.name} exists")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        return {"name": target.name, "file": str(target)}

    def inspect(self, name: str) -> dict[str, Any]:
        """Bodies with their measures, the parameters, and the Multiphysics studies with their runs."""
        path = self._path(name)
        report = path.with_name(f".{path.stem}.eval.json")
        try:
            self._cli(["eval", str(path), "--json-out", str(report), "--quiet", "--allow-errors"])
            measured = json.loads(report.read_text(encoding="utf-8"))
        finally:
            report.unlink(missing_ok=True)
        studies: list[dict[str, Any]] = []
        if path.suffix.lower() in (".sc", ".solidcraft"):
            try:
                listed = self.execute(name, "multiphysics.study.list")
                studies = list((listed or {}).get("project", {}).get("studies") or [])
            except (RuntimeError, ValueError):
                pass                              # a SolidCraft without the Multiphysics workspace
        bodies = [{"name": b.get("name"), "volume_mm3": b.get("volume_mm3"), "area_mm2": b.get("area_mm2"),
                   "mass_g": b.get("mass_g"), "material": b.get("material")} for b in measured.get("bodies") or []]
        return {"name": path.name, "bodies": bodies, "total": measured.get("total") or {},
                "parameters": measured.get("params") or [], "features": len(measured.get("timeline") or []),
                "studies": [{"id": s.get("id"), "name": s.get("name"), "profile": s.get("profile"),
                             "solver": s.get("solver"),
                             "runs": [{"id": r.get("id"), "completed": r.get("execution_completed"),
                                       "converged": r.get("linear_solver_converged"), "stale": r.get("stale"),
                                       "artifacts": r.get("artifact_count")} for r in s.get("runs") or []]}
                            for s in studies]}

    def preview(self, name: str, width: int = 960, height: int = 600) -> Path:
        """A picture of the design, cached beside it until the design changes."""
        path = self._path(name)
        picture = path.with_name(f".{path.stem}.preview.png")
        if not picture.is_file() or picture.stat().st_mtime < path.stat().st_mtime:
            self._cli(["snapshot", "--in", str(path), "--out", str(picture), "--width", str(int(width)),
                       "--height", str(int(height))])
        return picture

    def export(self, name: str, fmt: str) -> dict[str, Any]:
        """Write the design in another format into ``exports/`` of the folder.

        STEP/STL/OBJ/3MF/GLB for the 3-D view and printing; URDF/SDF/MJCF for robot simulators; ``snapshot`` is
        SolidCraft's exchange snapshot for analysis tools (meshes with named faces, materials, parameters).
        """
        path = self._path(name)
        fmt = str(fmt).lower()
        folder = data_dir() / "exports" / path.stem
        folder.mkdir(parents=True, exist_ok=True)
        if fmt == "snapshot":
            target = folder / f"{path.stem}.snapshot.json"
            self._cli(["export-snapshot", str(path), "--out", str(target)])
            report: Any = {}
        elif fmt in COMMAND_FORMATS:
            target = folder / f"{path.stem}.{EXTENSIONS.get(fmt, fmt)}"
            report = self.execute(name, COMMAND_FORMATS[fmt], {"path": str(target)})
        elif fmt in MESH_FORMATS:
            target = folder / f"{path.stem}.{fmt}"
            self._cli(["run", "--in", str(path), "--out", str(target), "--quiet"])
            report = {}
        else:
            raise ValueError(f"unknown format {fmt!r}: one of {', '.join([*MESH_FORMATS, *COMMAND_FORMATS, 'snapshot'])}")
        return {"name": path.name, "format": fmt, "file": str(target),
                "bytes": target.stat().st_size if target.is_file() else 0,
                "warnings": list((report or {}).get("warnings") or []) if isinstance(report, dict) else []}

    # ---- the window ----------------------------------------------------------------------------------------
    def open(self, name: str | None = None, timeout: float = 60.0) -> dict[str, Any]:
        """Start the SolidCraft window on a design (or empty), with the Multiphysics solver named."""
        with self.lock:
            if self.running():
                raise RuntimeError(f"SolidCraft is already open{' with ' + self.design if self.design else ''}: "
                                   "close its window first")
            program = app()
            if not program:                                   # not built yet: the Lab builds it
                self.prepare()
                program = app()
            if not program:
                raise FileNotFoundError("SolidCraft not found: build it (`" + BUILD + "`) or set SOLIDCRAFT_APP")
            design = self._path(name) if name else None
            self.port = _free_port(self.host)
            env = dict(os.environ)
            companion = solver()
            if companion:
                env["SOLIDCRAFT_CFD_SOLVE"] = companion
            command = [program, "--control", str(self.port), "--new-instance"]
            if design:
                command.append(str(design))
            folder = data_dir()
            folder.mkdir(parents=True, exist_ok=True)
            self.log = []
            self.design = design.name if design else ""
            self.process = subprocess.Popen(command, cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                            start_new_session=True)
            threading.Thread(target=self._pump, args=(self.process,), daemon=True).start()
            deadline = time.time() + timeout
            token = control_dir() / f"{self.port}.token"
            while time.time() < deadline:
                code = self.process.poll()
                if code == 0:                         # its window was closed again, no failure
                    return self.status()
                if code is not None:
                    raise RuntimeError(f"SolidCraft ended with an error (exit code {code}): " + " | ".join(self.log[-6:]))
                if token.is_file():
                    return self.status()
                time.sleep(0.3)
            return self.status()                  # the window may still be coming up; the channel follows

    def request(self, method: str, params: dict[str, Any] | None = None, timeout: float = 60.0) -> Any:
        """One request to the open window over its control channel (SolidCraft's docs/control-protocol.md)."""
        if not self.running() or not self.port:
            raise RuntimeError("SolidCraft is not open: open a design from the Mechanical workspace")
        try:
            token = (control_dir() / f"{self.port}.token").read_text(encoding="utf-8").strip()
        except OSError as error:
            raise RuntimeError("SolidCraft's control channel is not ready yet") from error
        message = {"id": 1, "method": method, "params": params or {}, "token": token}
        with socket.create_connection((self.host, self.port), timeout=timeout) as connection:
            connection.sendall((json.dumps(message) + "\n").encode("utf-8"))
            buffer = b""
            while not buffer.endswith(b"\n"):
                chunk = connection.recv(65536)
                if not chunk:
                    break
                buffer += chunk
        reply = json.loads(buffer.decode("utf-8") or "{}")
        if not reply.get("ok", True) or "error" in reply:
            raise RuntimeError(f"SolidCraft: {reply.get('error')}")
        return reply.get("result", reply)

    def _pump(self, process: subprocess.Popen) -> None:
        for line in process.stdout or []:
            self.log.append(line.rstrip())
            del self.log[:-400]

    def stop(self) -> bool:
        process = self.process
        self.process = None
        self.design = ""
        if process is None or process.poll() is not None:
            return False
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
        return True


class Session:
    """One headless SolidCraft that keeps its design open between commands (``solidcraft-cli mcp --headless``: JSON-RPC
    lines on its standard input and output). A context manager; nothing is saved but by :meth:`save`."""

    def __init__(self, path: Path | None = None) -> None:
        program = cli()
        if not program:
            raise FileNotFoundError("solidcraft-cli not found: build SolidCraft (`" + BUILD + "`) or set SOLIDCRAFT_CLI")
        self.path = path
        folder = data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        companion = solver()
        if companion:
            env["SOLIDCRAFT_CFD_SOLVE"] = companion
        self.process = subprocess.Popen([program, "mcp", "--headless", "--allow-path", str(folder)], cwd=folder, env=env,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                        encoding="utf-8", errors="replace")
        self.last = 0
        try:
            self._ask("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "embeddyn", "version": "1"}})
            self._write({"jsonrpc": "2.0", "method": "notifications/initialized"})
            if path:                              # not "--in": SolidCraft 0.60 opens that one without its solver
                self.call("doc.open", {"path": str(path)})
        except BaseException:
            self.close()
            raise

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def _write(self, message: dict[str, Any]) -> None:
        assert self.process.stdin is not None
        try:
            self.process.stdin.write(json.dumps(message) + "\n")
            self.process.stdin.flush()
        except OSError as error:
            raise RuntimeError("SolidCraft ended before it answered") from error

    def _ask(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        assert self.process.stdout is not None
        self.last += 1
        self._write({"jsonrpc": "2.0", "id": self.last, "method": method, "params": params})
        for line in self.process.stdout:
            try:
                reply = json.loads(line)
            except ValueError:
                continue
            if isinstance(reply, dict) and reply.get("id") == self.last:
                if reply.get("error"):
                    raise RuntimeError(f"SolidCraft: {reply['error'].get('message', reply['error'])}")
                return reply.get("result") or {}
        raise RuntimeError("SolidCraft ended before it answered")

    def call(self, command: str, params: dict[str, Any] | None = None) -> Any:
        """One engine command; its result."""
        result = self._ask("tools/call", {"name": "call_command", "arguments": {"id": command, "params": params or {}}})
        text = "\n".join(part.get("text", "") for part in result.get("content") or [] if part.get("type") == "text")
        if result.get("isError"):
            raise RuntimeError(f"SolidCraft, {command}: {text[:600]}")
        try:
            return json.loads(text)
        except ValueError:
            return text

    def save(self, path: Path) -> None:
        self.call("file.save_as", {"path": str(path)})
        self.path = path

    def close(self) -> None:
        for stream in (self.process.stdin, self.process.stdout):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
