"""OrcaSlicer on this computer: where it is, how to fetch it, and how to start it without a window.

Two things are fetched from its makers, both of one release (:data:`VERSION`): the program, whose checksum is compared with the one
written here, and from its source the profiles and the definitions of the settings (options.py, profiles.py), which the program itself
keeps in a form of its own. ``$EMBEDDYN_ORCA`` names another OrcaSlicer; then only the profiles are fetched."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from ..gui import provision

VERSION = "2.5.5"
SOURCE = "https://github.com/OrcaSlicer/OrcaSlicer"
KEY = "orcaslicer"
# (system, processor) -> file of the release, its SHA-256
FILES = {
    ("linux", "x86_64"): ("OrcaSlicer_Linux_AppImage_Ubuntu2404_V2.5.5.AppImage", "9b54233d2d9bea7f670a5a80db4b4c27c8368e9f07950832caf476ea811586d6"),
    ("linux", "aarch64"): ("OrcaSlicer_Linux_AppImage_Ubuntu2404_aarch64_V2.5.5.AppImage", "7ab490c9a528a418dfbc894c34e933bf6d0678f3277bfc2f313d81507b1c1367"),
    ("win32", "x86_64"): ("OrcaSlicer_Windows_V2.5.5_x64_portable.zip", "19c4abb7d29fc779bdd40c5cd3c2e2ec4b9f02dec4ca3f14325f6677e58a4a3e"),
    ("win32", "aarch64"): ("OrcaSlicer_Windows_V2.5.5_arm64_portable.zip", "fcf36640f41709a49d80fb9aefc2e14ea97966c0cd4008f0b6a52cae4958deba"),
}
# what is needed of the source: 9 MB of its 1.7 GB
WANTED = ("/resources/profiles/*.json", "/resources/profiles/**/*.json", "/src/libslic3r/PrintConfig.cpp", "/src/slic3r/GUI/Tab.cpp")


class NoEngine(RuntimeError):
    """OrcaSlicer is not here, or does not start."""


def home() -> Path:
    return provision.built(KEY)


def _machine() -> tuple[str, str]:
    cpu = platform.machine().lower()
    return sys.platform, {"amd64": "x86_64", "arm64": "aarch64"}.get(cpu, cpu)


def program() -> Path | None:
    """The OrcaSlicer to start: the one named, the one fetched, else one that is installed."""
    named = os.environ.get("EMBEDDYN_ORCA")
    if named:
        return Path(named).expanduser() if Path(named).expanduser().is_file() else None
    fetched = home() / "program"
    for name in ("squashfs-root/AppRun", "orca-slicer.exe", "OrcaSlicer.exe"):
        for found in (fetched / name, *fetched.glob(f"*/{name}")):
            if found.is_file() and (fetched / "complete").is_file():
                return found
    for name in ("orca-slicer", "OrcaSlicer"):
        if at := shutil.which(name):
            return Path(at)
    mac = Path("/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer")
    return mac if mac.is_file() else None


def source() -> Path | None:
    at = home() / "source"
    return at if (at / "complete").is_file() else None


def status() -> dict[str, Any]:
    here = program()
    return {"ready": bool(here and source()), "program": str(here) if here else None, "version": VERSION, "setup": provision.state(KEY),
            "can": bool(here) or _machine() in FILES, "why": "" if here or _machine() in FILES else
            "OrcaSlicer's makers have no download for this computer that the Lab can unpack. Install OrcaSlicer, or name it in EMBEDDYN_ORCA"}


def steps() -> list[provision.Step]:
    made, me = [], (sys.executable, "-m", "embeddyn.mechatronics.slicing.engine")
    env = {"PYTHONPATH": os.pathsep.join(filter(None, [str(provision.ROOT), os.environ.get("PYTHONPATH", "")]))}
    home().mkdir(parents=True, exist_ok=True)
    if program() is None:
        made.append(provision.Step("fetch OrcaSlicer (about 200 MB)", (*me, "program"), provision.ROOT, env))
    if source() is None:
        made.append(provision.Step("fetch its printer profiles (about 9 MB)", (*me, "source"), provision.ROOT, env))
    return made


def set_up(log: list[str]) -> None:
    provision.run(KEY, "OrcaSlicer", steps(), log)


def fetch_program() -> None:
    at = FILES.get(_machine())
    if at is None:
        raise SystemExit(f"no OrcaSlicer download for {' '.join(_machine())}")
    name, wanted = at
    folder = home() / "program"
    if folder.exists():                                          # what an earlier try left: it has no "complete"
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    file, seen, told, digest = folder / name, 0, time.time(), hashlib.sha256()
    with urllib.request.urlopen(f"{SOURCE}/releases/download/v{VERSION}/{name}", timeout=60) as reply, file.open("wb") as out:   # noqa: S310
        whole = int(reply.headers.get("Content-Length") or 0)
        while block := reply.read(1 << 20):
            out.write(block)
            digest.update(block)
            seen += len(block)
            if time.time() - told > 2:
                told = time.time()
                print(f"{seen >> 20} of {whole >> 20} MB", flush=True)
    if digest.hexdigest() != wanted:
        file.unlink()
        raise SystemExit(f"{name} is not the file its makers published (its SHA-256 differs). It was deleted")
    print("unpacking", flush=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(file) as held:
            held.extractall(folder)
    else:
        file.chmod(0o755)
        subprocess.run([str(file), "--appimage-extract"], cwd=folder, check=True, stdout=subprocess.DEVNULL)
    file.unlink()
    (folder / "complete").write_text(VERSION, encoding="utf-8")


def fetch_source() -> None:
    from . import options, profiles
    git = shutil.which("git")
    if not git:
        raise SystemExit("Git is not installed: it fetches OrcaSlicer's profiles")
    folder = home() / "source"
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    tree = folder / "tree"
    subprocess.run([git, "clone", "-q", "--depth", "1", "--branch", f"v{VERSION}", "--filter=blob:none", "--no-checkout", SOURCE, str(tree)], check=True)
    subprocess.run([git, "sparse-checkout", "set", "--no-cone", *WANTED], cwd=tree, check=True)
    subprocess.run([git, "-c", "advice.detachedHead=false", "checkout", "-q"], cwd=tree, check=True)
    print("reading the settings and profiles", flush=True)
    (folder / "options.json").write_text(json.dumps(options.read(tree)), encoding="utf-8")
    profiles.pack(tree / "resources" / "profiles", folder)
    shutil.rmtree(tree, onerror=_writable)
    (folder / "complete").write_text(VERSION, encoding="utf-8")


def _writable(work: Any, path: str, _: Any) -> None:                # Git's packs are read-only, which Windows does not delete
    os.chmod(path, 0o700)
    work(path)


_WARM: set[Path] = set()


def _warm(file: Path) -> None:
    """Reads the program once from end to end: from a slow disk that is much faster than the many small pieces its start asks for."""
    if file not in _WARM:
        _WARM.add(file)
        with file.open("rb") as held:
            while held.read(1 << 22):
                pass


def start(args: list[str], folder: Path, **more: Any) -> subprocess.Popen:
    """OrcaSlicer without a window, with its own settings in ``folder``: the user's OrcaSlicer and its settings are not touched."""
    here = program()
    if here is None:
        raise NoEngine("OrcaSlicer is not here yet")
    data = folder / "data"
    data.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "PYTHONPATH")}
    if sys.platform != "win32":
        env["HOME"] = env["TMPDIR"] = str(folder)
    command = [str(here)]
    if here.name == "AppRun" and (own := here.parent / "bin" / "orca-slicer").is_file():
        # AppRun looks through all libraries before each start and prepares the web view, which is not used without a window
        command = [str(own)]
        env.update(LC_ALL="C", APPDIR=str(here.parent), LD_LIBRARY_PATH=os.pathsep.join(str(here.parent / q) for q in ("lib/orca-runtime", "bin", "lib")))
        _warm(own)
    return subprocess.Popen([*command, "--datadir", str(data), *args], cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **more)


if __name__ == "__main__":
    {"program": fetch_program, "source": fetch_source}[sys.argv[1]]()
