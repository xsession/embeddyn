"""What a workspace tool lacks before it can start, done by the Lab itself.

The tools the Lab frames come as source: a Node GUI has to be installed and built once, a Python tool needs its
packages, a submodule may not be fetched yet. The Lab used to say which command to run and wait for the user. Now a
tool's ``start()`` hands the steps to :func:`run`, which carries them out and writes their output into the tool's own
log (the workspace's *Process output*); the workspace says *setting up…* with the step that runs.

* One at a time (:data:`_ONE`): the Lab starts every tool when it opens, and seven builds at once would freeze the
  machine. The others wait and say so.
* Output goes line by line into the log, so a long ``npm ci`` is seen to move.
* A step that fails ends the set-up with its last lines in the error; the workspace shows it, and the next start
  tries again.
* ``EMBEDDYN_AUTO_SETUP=0`` (Settings › Running › "Set up workspace tools by itself") turns it off: the Lab then
  only names what is missing, as before.

What it does not do: install the toolchains themselves (Node, Rust, Git). Those are named when they are missing.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[3]
STEP_TIMEOUT_S = 45 * 60                                  # a cold Rust build of SolidCraft is the longest step
_ONE = threading.Lock()                                   # one set-up at a time
_STATE: dict[str, dict[str, Any]] = {}                    # tool key -> what its set-up does now
_STATE_LOCK = threading.Lock()


@dataclass(frozen=True)
class Step:
    title: str                                            # "install the packages", shown in the workspace
    command: tuple[str, ...]
    cwd: Path
    env: dict[str, str] = field(default_factory=dict)
    optional: bool = False                                # a failure is noted and the set-up goes on


class SetupFailed(RuntimeError):
    """A step did not succeed: the message says which, and how it ended."""


def enabled() -> bool:
    return os.environ.get("EMBEDDYN_AUTO_SETUP", "1").strip().lower() not in {"0", "false", "no", "off"}


def state(key: str) -> dict[str, Any] | None:
    """What the set-up of this tool does now: {"step", "since", "waiting"}; None when none runs."""
    with _STATE_LOCK:
        found = _STATE.get(key)
        return dict(found) if found else None


def _set(key: str, **values: Any) -> None:
    with _STATE_LOCK:
        if values:
            _STATE[key] = {**_STATE.get(key, {}), **values}
        else:
            _STATE.pop(key, None)


def run(key: str, title: str, steps: list[Step], log: list[str], note: Callable[[str], None] | None = None) -> None:
    """Carry out the steps, in order, with their output in ``log``. Raises :class:`SetupFailed`."""
    if not steps:
        return
    say = note or (lambda text: None)
    _set(key, step="waiting for another tool's set-up", since=time.time(), waiting=True)
    log.append(f"[setup] {title}: {len(steps)} step(s): {', '.join(step.title for step in steps)}")
    try:
        with _ONE:
            for number, step in enumerate(steps, 1):
                _set(key, step=step.title, since=time.time(), waiting=False, number=number, of=len(steps))
                log.append(f"[setup] {number}/{len(steps)} {step.title}: $ {' '.join(step.command)}   (in {step.cwd})")
                say(f"{title}: {step.title}")
                began = time.time()
                code, tail = _execute(step, log)
                if code != 0:
                    message = f"{title}: could not {step.title} (exit {code}): " + " | ".join(tail[-4:])
                    log.append(f"[setup] {message}")
                    if step.optional:
                        continue
                    raise SetupFailed(message)
                log.append(f"[setup] {step.title}: done in {time.time() - began:.0f} s")
        say(f"{title}: set up")
    finally:
        _set(key)
        del log[:-600]


def _execute(step: Step, log: list[str]) -> tuple[int, list[str]]:
    tail: list[str] = []
    try:
        process = subprocess.Popen(list(step.command), cwd=step.cwd, env={**os.environ, "CI": "1", **step.env},
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   encoding="utf-8", errors="replace", start_new_session=True)
    except OSError as error:
        return 127, [f"{step.command[0]}: {error}"]
    watchdog = threading.Timer(STEP_TIMEOUT_S, process.kill)
    watchdog.daemon = True
    watchdog.start()
    try:
        for line in process.stdout or []:
            line = line.rstrip()
            if line:
                log.append(line)
                tail.append(line)
                del tail[:-12]
                del log[:-600]
        return process.wait(), tail
    finally:
        watchdog.cancel()


# -- the steps of the usual cases ----------------------------------------------------------------------------------------
def program(name: str, variable: str = "") -> str | None:
    """A toolchain program: the one an environment variable names, else the one on the path."""
    return (os.environ.get(variable) if variable else None) or shutil.which(name)


def beside(executable: str | None, name: str) -> str | None:
    """A program that ships with another one (npm and corepack with node), else the one on the path."""
    if executable:
        for candidate in (Path(executable).with_name(name), Path(executable).with_name(name + ".cmd")):
            if candidate.is_file():
                return str(candidate)
    return shutil.which(name)


def fetch_submodule(path: str | Path) -> list[Step]:
    """Fetch a submodule of this checkout that is not there yet. Nothing when this is no Git checkout."""
    git = shutil.which("git")
    if not git or not (ROOT / ".git").exists() or not (ROOT / ".gitmodules").is_file():
        return []
    return [Step(f"fetch {Path(path).name}", (git, "submodule", "update", "--init", "--depth", "1", str(path)), ROOT)]


def npm_build(folder: Path, node: str | None, installed: bool | None = None, script: str = "build", locked: bool | None = None) -> list[Step]:
    """Install a Node project's packages (as its lock file says) and build it."""
    npm = beside(node, "npm")
    if not npm:
        return []
    env = {"PATH": os.pathsep.join(filter(None, [str(Path(node).parent) if node else "", os.environ.get("PATH", "")]))}
    have = (folder / "node_modules").is_dir() if installed is None else installed
    # exactly what the lock file says, where there is one (it may only arrive with the copy of the source)
    install = "ci" if ((folder / "package-lock.json").is_file() if locked is None else locked) else "install"
    steps = [] if have else [Step("install the packages", (npm, install, "--no-audit", "--no-fund"), folder, env)]
    return [*steps, Step("build it", (npm, "run", script), folder, env)]


def pnpm_build(folder: Path, node: str | None) -> list[Step]:
    """The same for a pnpm workspace, with the pnpm its package.json names (corepack)."""
    corepack = beside(node, "corepack")
    if not corepack:
        return []
    env = {"PATH": os.pathsep.join(filter(None, [str(Path(node).parent) if node else "", os.environ.get("PATH", "")])),
           "COREPACK_ENABLE_DOWNLOAD_PROMPT": "0"}
    return [Step("install the packages", (corepack, "pnpm", "install", "--frozen-lockfile"), folder, env),
            Step("build it", (corepack, "pnpm", "build"), folder, env)]


def pip_install(interpreter: str, requirements: list[str]) -> list[Step]:
    """Add Python packages to an interpreter. What it already has keeps its version: the packages that are there go to
    pip as constraints, so a tool's package cannot move numpy under the Lab."""
    if not requirements:
        return []
    keep = Path(os.environ.get("TMPDIR") or "/tmp") / f"embeddyn-keep-{os.getpid()}.txt"
    code = ("import sys; from importlib import metadata as m; seen = {}\n"
            "for d in m.distributions():\n"
            "    n, v = (d.metadata['Name'] if d.metadata else None), d.version\n"
            "    if n and v: seen.setdefault(n.lower().replace('_', '-').replace('.', '-'), f'{n}=={v}')\n"
            "open(sys.argv[1], 'w', encoding='utf-8').write('\\n'.join(sorted(seen.values())) + '\\n')\n")
    return [Step("note what is installed", (interpreter, "-c", code, str(keep)), ROOT),
            Step("install the Python packages", (interpreter, "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
                                                 "--constraint", str(keep), *requirements), ROOT)]


def cargo_build(folder: Path, packages: list[str]) -> list[Step]:
    cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / ("cargo.exe" if sys.platform == "win32" else "cargo"))
    if not Path(cargo).is_file() or not packages:
        return []
    return [Step("build it (Rust: the first time takes minutes)",
                 (cargo, "build", "--release", *[part for name in packages for part in ("-p", name)]), folder)]


# -- a build of a tool, outside its source ------------------------------------------------------------------------------
# A GUI's build output (node_modules, dist) is not ignored in every submodule, so building in place would leave the
# checkout dirty; and a checkout may be read-only. The Lab therefore copies the tool's source into a folder of its own,
# builds it there and runs it from there. The copy is brought up to date and built again when the source has changed.
SKIPPED = ("node_modules", ".git", "dist", "dist-electron", "uploads", ".vite", "__pycache__", "target")
STAMP = ".embeddyn-build.json"


def builds_dir() -> Path:
    """Where the Lab builds its tools: ``$EMBEDDYN_TOOL_BUILDS`` (Settings › Saving locations), else ``build/tools``
    in a checkout that can be written, else the user's cache folder."""
    configured = os.environ.get("EMBEDDYN_TOOL_BUILDS")
    if configured:
        return Path(configured).expanduser()
    if (ROOT / ".git").exists() and os.access(ROOT, os.W_OK):
        return ROOT / "build" / "tools"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "embeddyn" / "tool-builds"


def built(key: str) -> Path:
    return builds_dir() / key


def fingerprint(source: Path) -> str:
    """Changes when a source file is added, removed or written: the count, the bytes and the newest time of its files."""
    count = size = 0
    newest = 0.0
    for folder, names, files in os.walk(source):
        names[:] = [name for name in names if name not in SKIPPED]
        for name in files:
            try:
                info = os.stat(os.path.join(folder, name))
            except OSError:
                continue
            count, size, newest = count + 1, size + info.st_size, max(newest, info.st_mtime)
    return f"{count}:{size}:{newest:.0f}"


def stale(key: str, source: Path | None) -> bool:
    """Whether the Lab's build of this tool is of another state of the source than the one that is there now."""
    if source is None or not source.is_dir():
        return False
    try:
        import json
        return json.loads((built(key) / STAMP).read_text(encoding="utf-8")).get("source") != fingerprint(source)
    except (OSError, ValueError):
        return True


_COPY = r"""
import json, os, shutil, sys
source, dest, skipped = sys.argv[1], sys.argv[2], set(sys.argv[3].split(","))
copied = 0
for folder, names, files in os.walk(source):
    names[:] = [n for n in names if n not in skipped]
    inside = os.path.relpath(folder, source)
    target = os.path.normpath(os.path.join(dest, inside))
    os.makedirs(target, exist_ok=True)
    for name in files:
        a, b = os.path.join(folder, name), os.path.join(target, name)
        sa = os.stat(a)
        try:
            sb = os.stat(b)
            same = sb.st_size == sa.st_size and int(sb.st_mtime) >= int(sa.st_mtime)
        except OSError:
            same = False
        if not same:
            shutil.copy2(a, b); copied += 1
print(f"copied {copied} file(s) from {source}")
"""


def build_copy(key: str, source: Path, kind: str, node: str | None) -> tuple[Path, list[Step]]:
    """The steps that make (or bring up to date) the Lab's own build of a Node tool: copy its source, install its
    packages when its lock file is new, build it, note which source it was built from."""
    dest = built(key)
    lock = "pnpm-lock.yaml" if kind == "pnpm" else "package-lock.json"

    def text(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            return ""

    installed = (dest / "node_modules").is_dir() and text(dest / lock) == text(source / lock) != ""
    building = pnpm_build(dest, node) if kind == "pnpm" else npm_build(dest, node, installed=installed, locked=(source / lock).is_file())
    if not building:
        return dest, []
    if kind == "pnpm" and installed:
        building = building[1:]
    import json
    stamp = json.dumps({"source": fingerprint(source), "from": str(source)})
    note = "import sys; open(sys.argv[1], 'w', encoding='utf-8').write(sys.argv[2])"
    dest.mkdir(parents=True, exist_ok=True)
    return dest, [Step("copy its source", (sys.executable, "-c", _COPY, str(source), str(dest), ",".join(SKIPPED)), ROOT),
                  *building,
                  Step("note the build", (sys.executable, "-c", note, str(dest / STAMP), stamp), ROOT)]
